"""Local API perimeter. Check provenance and count bytes before FastAPI parses JSON."""
import asyncio
import ipaddress
import json
import re
import secrets
from time import monotonic
from uuid import uuid4

from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders

API_BODY_LIMIT = 512 * 1024
SMALL_BODY_LIMIT = 8 * 1024
BODY_TIMEOUT = 10.0
_SOURCE_PATHS = {"/api/workspace/sync", "/api/diagnoses", "/api/submissions", "/api/reviews"}
_EXECUTION_HOSTS = {"127.0.0.1:8000", "localhost:8000", "127.0.0.1:5173", "localhost:5173", "[::1]:8000"}
_EXECUTION_ORIGINS = {f"http://{host}" for host in _EXECUTION_HOSTS}
_LOCAL_HOST = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::([1-9]\d{0,4}))?", re.ASCII)
_SINGULAR = {b"host", b"origin", b"sec-fetch-site", b"content-length", b"content-type",
             b"content-encoding", b"x-execution-token"}


def _flat_object(pairs):
    # Every current POST contract is flat. Ambiguous repeated fields must not
    # silently change the chosen provider, language or run reference.
    data = {}
    for name, value in pairs:
        if name in data or isinstance(value, (dict, list)):
            raise ValueError("Unsupported request structure")
        data[name] = value
    return data


def _invalid_number(_value):
    raise ValueError("Non-finite number")


def _headers(scope):
    result = {}
    for key, value in scope.get("headers", []):
        key = key.lower()
        if key in _SINGULAR and key in result:
            return None
        result[key] = value
    return result


def _local_request(scope, headers, execution):
    client = scope.get("client")
    try:
        if not client or not ipaddress.ip_address(client[0]).is_loopback:
            return False
    except ValueError:
        return False
    host = headers.get(b"host", b"").decode("latin-1").lower()
    match = _LOCAL_HOST.fullmatch(host)
    if not match or int(match[1] or 80) > 65535:
        return False
    if execution and host not in _EXECUTION_HOSTS:
        return False
    origin = headers.get(b"origin")
    if origin is not None:
        allowed = _EXECUTION_ORIGINS if execution else {f"http://{host}"}
        if origin.decode("latin-1").lower() not in allowed:
            return False
    return headers.get(b"sec-fetch-site", b"").lower() != b"cross-site"


class LocalAPIBoundary:
    def __init__(self, app, service, token):
        self.app = app
        self.service = service
        self.token = token.encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"].rstrip("/")
        api = path.startswith("/api/")
        request_id = uuid4().hex

        async def respond(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                headers["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
                if api:
                    headers["Cache-Control"] = "no-store"
                    headers["X-Request-ID"] = request_id
            await send(message)

        if not api:
            await self.app(scope, receive, respond)
            return

        async def reject(status, code, detail):
            response = JSONResponse(status_code=status, content={"detail": detail, "error_code": code})
            await response(scope, receive, respond)

        execution = path.startswith("/api/execution/")
        headers = _headers(scope)
        if headers is None or not _local_request(scope, headers, execution):
            await reject(403, "LOCAL_ACCESS_REQUIRED", "仅允许本机可信页面访问。请使用本机地址和受支持的端口。")
            return
        if len(scope.get("query_string", b"")) > 4096:
            await reject(414, "QUERY_TOO_LONG", "查询条件过长，请精简后重试。")
            return
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        state["execution_origin"] = _local_request(scope, headers, True)
        if scope["method"] != "POST":
            await self.app(scope, receive, respond)
            return

        if execution and not secrets.compare_digest(headers.get(b"x-execution-token", b""), self.token):
            await reject(403, "EXECUTION_PERMISSION_REQUIRED", "请先获取本机执行会话，再发起代码运行。")
            return
        if (headers.get(b"content-type", b"").split(b";", 1)[0].strip().lower() != b"application/json"
                or headers.get(b"content-encoding", b"identity").lower() != b"identity"):
            await reject(415, "JSON_REQUIRED", "请使用未压缩的 JSON。")
            return
        limit = self.service.config.body_limit if execution else (
            API_BODY_LIMIT if path in _SOURCE_PATHS else SMALL_BODY_LIMIT)
        declared = headers.get(b"content-length")
        if declared is not None:
            if not declared.isdigit() or len(declared) > 12:
                await reject(400, "INVALID_CONTENT_LENGTH", "请求长度不正确。")
                return
            if int(declared) > limit:
                await reject(413, "REQUEST_TOO_LARGE", "请求超过服务端大小限制。")
                return

        body = bytearray()
        deadline = monotonic() + BODY_TIMEOUT
        while True:
            try:
                message = await asyncio.wait_for(receive(), timeout=deadline - monotonic())
            except asyncio.TimeoutError:
                await reject(408, "REQUEST_TIMEOUT", "请求接收超时。")
                return
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await reject(413, "REQUEST_TOO_LARGE", "请求超过服务端大小限制。")
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        if declared is not None and len(body) != int(declared):
            await reject(400, "INVALID_CONTENT_LENGTH", "请求长度与声明不符。")
            return

        try:
            payload = json.loads(body.decode("utf-8"), object_pairs_hook=_flat_object,
                                 parse_constant=_invalid_number)
            if not isinstance(payload, dict):
                raise ValueError("Expected a request object")
        except (ValueError, RecursionError, OverflowError):
            await reject(422, "INVALID_REQUEST", "请提供字段唯一、结构正确的 UTF-8 JSON 对象。")
            return

        consumed = False

        async def bounded_receive():
            nonlocal consumed
            if consumed:
                return await receive()
            consumed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, bounded_receive, respond)
