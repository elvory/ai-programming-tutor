"""Server-side DeepSeek diagnosis; explicit offline rules remain available.

Student source is sent as UTF-8 data, never executed. Transport errors are
sanitized here so neither credentials nor upstream error bodies reach the UI.
"""

import json
import os
from pathlib import Path
import socket
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import load_dotenv

from services.local_coach import inspect_python, parses_solution
from services.language_service import LANGUAGES, validate_language
from services.teaching_policy import UPSTREAM_LIMIT, contains_secret, policy_violation, valid_source


ROOT = Path(__file__).resolve().parents[1]
RESPONSES_URL = "https://api.deepseek.com/responses"
DEFAULT_MODEL = "deepseek-flash"
RESPONSES_MODELS = ("deepseek-flash", "deepseek-v4-pro")
REQUEST_TIMEOUT = 30
SCHEMA_NAME = "code_diagnosis"
# Arrays cannot be length-constrained by every strict schema implementation;
# _strict_diagnosis still requires exactly three non-empty hints.
DIAGNOSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "error_type": {"type": "string"},
        "knowledge": {"type": "string"},
        "analysis": {"type": "string"},
        "hints": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["error_type", "knowledge", "analysis", "hints"],
    "additionalProperties": False,
}

LANGUAGE_REVIEW = {
    "python": "检查 Python 3 语法、缩进、列表/字典/集合、类型使用和边界条件。",
    "java": "检查 Java 的类/方法/访问修饰符、数组、集合、泛型、类型转换和返回值。",
    "c": "检查 C 的函数参数/返回值、指针、数组、内存分配与释放、越界和悬空指针风险。",
    "cpp": "检查 C++ 的 STL 容器、引用、指针、迭代器、对象类型、内存管理和算法使用。",
}


class DiagnosisError(Exception):
    """A safe, actionable message; never include request/response secrets."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward a bearer credential or student source to another URL.


def urlopen(request, *, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重复的 JSON 字段")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("非法数值")


def _strict_diagnosis(result):
    if not isinstance(result, dict):
        return None
    fields = ("error_type", "knowledge", "analysis")
    if any(not isinstance(result.get(field), str) or not result[field].strip() for field in fields):
        return None
    hints = result.get("hints")
    if (not isinstance(hints, list) or len(hints) != 3
            or any(not isinstance(hint, str) or not hint.strip() for hint in hints)):
        return None
    if set(result) - {*fields, "hints", "source", "model", "is_mock"}:
        return None
    clean = {**{field: result[field].strip() for field in fields},
             "hints": [hint.strip() for hint in hints]}
    return None if policy_violation(clean) else clean


def normalize_diagnosis(result):
    """为部分缺失的诊断补齐展示字段，拒绝空结果和错误响应。"""
    if not isinstance(result, dict):
        return None

    # AI results must never be repaired into an apparently successful diagnosis.
    if result.get("source") == "deepseek" or result.get("is_mock") is False:
        diagnosis = _strict_diagnosis(result)
        if diagnosis is None:
            return None
        diagnosis.update({"is_mock": False, "source": result.get("source", "unknown")})
        if isinstance(result.get("model"), str):
            diagnosis["model"] = result["model"]
        return diagnosis

    hints = result.get("hints")
    hints = [hint.strip() for hint in hints
             if isinstance(hint, str) and hint.strip()] if isinstance(hints, list) else []
    fields = ("error_type", "knowledge", "analysis")
    if not hints and not any(
        isinstance(result.get(field), str) and result[field].strip()
        for field in fields
    ):
        return None

    defaults = {
        "error_type": "未知",
        "knowledge": "未知",
        "analysis": "暂未提供问题分析。",
    }
    diagnosis = {
        field: result[field].strip()
        if isinstance(result.get(field), str) and result[field].strip() else default
        for field, default in defaults.items()
    }
    diagnosis["hints"] = hints or ["暂未提供提示，请结合问题分析检查代码。"]
    diagnosis["is_mock"] = result.get("is_mock") is not False
    diagnosis["source"] = "rules"
    return diagnosis


def _with_context(result, problem, execution=None):
    """Display explicit limits and use the selected catalog problem as context."""
    result["is_mock"] = True
    result["source"] = "rules"
    context = ""
    if isinstance(problem, dict):
        title = problem.get("title_zh") or problem.get("title_en") or "当前题目"
        tags = "、".join(tag for tag in problem.get("tags", []) if isinstance(tag, str))
        context = f"当前题目：{title}。练习目标：{problem.get('summary', '')}"
        if tags:
            context += f"相关算法：{tags}。"
        result["hints"][0] = f"结合《{title}》的输入输出要求：" + result["hints"][0]
    result["analysis"] = (
        context + result["analysis"]
        + (" 本地规则模拟参考本次运行摘要，不代表 LeetCode 已通过。" if execution else
           " 本地规则模拟仅进行静态检查，未执行代码，不代表 LeetCode 已通过。")
    )
    return result

def _read_bounded(response, deadline):
    """Read at most one extra byte. Check elapsed time between body reads.

    HTTPResponse.read1 yields after at most one underlying read. The socket
    timeout still applies to individual blocking operations.
    """
    if not hasattr(type(response), "read1"):
        # Some file-like implementations only expose read(size).
        raw = response.read(UPSTREAM_LIMIT + 1)
    else:
        raw = bytearray()
        while len(raw) <= UPSTREAM_LIMIT:
            if monotonic() >= deadline:
                raise TimeoutError()
            chunk = response.read1(min(16384, UPSTREAM_LIMIT + 1 - len(raw)))
            if not chunk:
                break
            raw.extend(chunk)
    if monotonic() >= deadline:
        raise TimeoutError()
    if len(raw) > UPSTREAM_LIMIT:
        raise DiagnosisError("DeepSeek 响应超过大小限制，未生成诊断。")
    return bytes(raw)


def _response_text(body):
    """Extract output_text from Responses API message items without other data."""
    output = body.get("output") if isinstance(body, dict) else None
    if not isinstance(output, list):
        return ""
    parts = []
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if (isinstance(part, dict) and part.get("type") == "output_text"
                    and isinstance(part.get("text"), str)):
                parts.append(part["text"])
    return "".join(parts)


def analyze_code_rules(code, problem=None, language="python", *, execution=None):
    """Conservative static checks or an explicitly attached local run."""
    language = validate_language(language)
    if language != "python":
        raise DiagnosisError("本地规则仅支持 Python 静态检查；其他语言请使用 DeepSeek 诊断。")
    if not isinstance(code, str):
        raise TypeError("代码必须为字符串。")
    if not code.strip():
        return _with_context({
            "error_type": "未提供代码", "knowledge": "Python 基础",
            "analysis": "请先在编辑区编写代码，再请求诊断。",
            "hints": ["先确认函数签名与题目一致。", "用自己的话描述输入与输出。", "尝试写出最简单的边界情况。"],
        }, problem)
    if not valid_source(code):
        raise DiagnosisError("代码须为不含空字符且不超过 64 KiB 的 UTF-8 文本。")
    return _with_context(inspect_python(code, problem, execution), problem, execution)


def analyze_code(code, problem=None, language="python", *, coaching=None, usage=None):
    """Diagnose with DeepSeek; retain the optional problem/single-argument API.

    No retries or implicit rules fallback: a failed request raises DiagnosisError
    and must not create a successful diagnosis record.
    """
    try:
        language = validate_language(language)
    except ValueError:
        raise DiagnosisError("不支持的编程语言，请选择 Python 3、Java、C 或 C++。") from None
    if not isinstance(code, str):
        raise TypeError("代码必须为字符串。")
    if not code.strip():
        raise DiagnosisError("请先填写代码，再开始诊断。")
    if not valid_source(code):
        raise DiagnosisError("代码须为不含空字符且不超过 64 KiB 的 UTF-8 文本。")
    if contains_secret(code) or (coaching and contains_secret(coaching.get("question", ""))):
        raise DiagnosisError("代码可能包含私密凭证，请移除后再请求外部诊断。")
    try:
        load_dotenv(ROOT / ".env", override=False, encoding="utf-8")
    except (OSError, UnicodeError):
        raise DiagnosisError("无法加载服务端 .env，请检查文件权限与 UTF-8 编码。") from None
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise DiagnosisError("未配置 DEEPSEEK_API_KEY，请在服务端 .env 中设置后重启应用。")
    model = os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    if model not in RESPONSES_MODELS:
        raise DiagnosisError("当前 Responses 结构化输出仅支持 deepseek-flash 或 deepseek-v4-pro，请调整 DEEPSEEK_MODEL。")
    try:
        prompt = (ROOT / "prompts" / "diagnose_prompt.txt").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise DiagnosisError("诊断 Prompt 无法读取，请检查 prompts/diagnose_prompt.txt。") from None
    context_fields = ("id", "title_zh", "title_en", "difficulty", "tags", "summary", "examples", "constraints")
    context = {field: problem[field] for field in context_fields if field in problem} if isinstance(problem, dict) else {}
    user_data = {"problem": context, "language": language, "language_label": LANGUAGES[language]["label"],
                 "language_review": LANGUAGE_REVIEW[language], "code": code}
    if coaching:
        user_data["coaching"] = coaching
    serialized = json.dumps(user_data, ensure_ascii=False)
    if len(serialized.encode("utf-8")) > 128 * 1024:
        raise DiagnosisError("本题上下文过长，请精简代码或检查本地题库。")
    payload = {
        "model": model,
        "instructions": prompt,
        "input": serialized,
        "reasoning": {"effort": "none"},
        "max_output_tokens": 1800,
        "stream": False,
        "text": {"format": {"type": "json_schema", "name": SCHEMA_NAME, "schema": DIAGNOSIS_SCHEMA}},
    }
    try:
        request = Request(RESPONSES_URL, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json; charset=utf-8"},
                          method="POST")
        deadline = monotonic() + REQUEST_TIMEOUT
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            raw = _read_bounded(response, deadline)
    except HTTPError as error:
        status = error.code
        error.close()
        messages = {
            401: "认证失败，请检查服务端密钥是否有效。",
            402: "账户余额不足，请检查 DeepSeek 账户余额。",
            429: "请求过于频繁，请稍后手动重试。",
            400: "请求格式或模型不可用，请核对 DEEPSEEK_MODEL 与官方参数说明。",
            422: "请求参数不受支持，请核对模型与官方参数说明。",
        }
        raise DiagnosisError(f"DeepSeek 请求失败（HTTP {status}）：" + messages.get(status, "服务暂不可用，请稍后手动重试。")) from None
    except (TimeoutError, socket.timeout):
        raise DiagnosisError("DeepSeek 请求超时，请稍后手动重试。") from None
    except URLError as error:
        timed_out = isinstance(error.reason, (TimeoutError, socket.timeout))
        raise DiagnosisError("DeepSeek 请求超时，请稍后手动重试。" if timed_out else "无法连接 DeepSeek，请检查网络后手动重试。") from None
    except (OSError, ValueError):
        raise DiagnosisError("DeepSeek 请求未能完成，请检查服务端配置与网络。") from None
    try:
        body = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise DiagnosisError("DeepSeek 响应不是有效 JSON，未生成诊断，请手动重试。") from None
    if (not isinstance(body, dict) or "status" not in body
            or not isinstance(body.get("output"), list)):
        raise DiagnosisError("DeepSeek 响应缺少必要字段，未生成诊断。")
    if usage is not None and isinstance(body.get("usage"), dict):
        for field in ("input_tokens", "output_tokens", "total_tokens"):
            count = body["usage"].get(field)
            if type(count) is int and count >= 0:
                usage[field] = count
    if body["status"] != "completed":
        raise DiagnosisError("DeepSeek 响应未完整结束，未生成诊断，请手动重试。")
    content = _response_text(body)
    if not isinstance(content, str) or not content.strip():
        raise DiagnosisError("DeepSeek 返回空响应，未生成诊断，请手动重试。")
    try:
        result = _strict_diagnosis(json.loads(content, object_pairs_hook=_unique_object,
                                             parse_constant=_reject_constant))
    except (ValueError, RecursionError):
        raise DiagnosisError("DeepSeek 诊断不是有效 JSON，未生成诊断，请手动重试。") from None
    if result is None:
        raise DiagnosisError("DeepSeek 诊断缺字段、格式错误或未通过教学检查。需要简短分析和恰好三级不同的 Hint，不能提前给出答案。")
    # A categorical syntax diagnosis contradicted by the local parser needs
    # verification before it becomes part of the learner's history. A linked
    # compiler result is stronger evidence than local grammar/version checks.
    claim = result["error_type"].strip().lower().replace(" ", "")
    observed = (coaching or {}).get("execution") or {}
    if (language == "python" and claim in {"语法错误", "python语法错误", "syntaxerror", "pythonsyntaxerror"}
            and observed.get("status") != "COMPILE_ERROR" and parses_solution(code)):
        raise DiagnosisError("模型标注了语法错误，但本机语法解析未能复现。本次未记录，请核对 Python 版本和实际报错；解析成功不代表逻辑正确。")
    # Provenance is assigned by the service, never trusted from model content.
    result.update({"source": "deepseek", "is_mock": False, "model": model})
    return result
