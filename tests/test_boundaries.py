"""Loopback, budgeting and teaching checks. All data and responses are synthetic."""
import asyncio
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import Workspaces, create_app
from backend.contracts import DiagnosisGate
from backend.execution.config import ExecutionConfig
from backend.execution.service import ExecutionService
from backend.http_boundary import LocalAPIBoundary, API_BODY_LIMIT
from services.llm_service import DiagnosisError, _NoRedirect, analyze_code, normalize_diagnosis
from services.teaching_policy import UPSTREAM_LIMIT

BASE = "http://127.0.0.1:8000"
SAFE = {"error_type": "需核对", "knowledge": "区间边界", "analysis": "索引在最后一次迭代时发生变化。",
        "hints": ["先观察哪一步？", "只有一个元素时会发生什么？", "核对每轮结束后的索引范围。"],
        "source": "deepseek", "is_mock": False, "model": "deepseek-flash"}


def client_for(app):
    return TestClient(app, base_url=BASE, client=("127.0.0.1", 51231))


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {
            "AI_TUTOR_RECORDS_PATH": str(self.root / "records.json"),
            "AI_TUTOR_ACTIVITIES_PATH": str(self.root / "activities.json"),
            "DEEPSEEK_API_KEY": "synthetic-placeholder", "DEEPSEEK_MODEL": "deepseek-flash"})
        env.start()
        self.addCleanup(env.stop)
        for name in ("load_dotenv", "urlopen"):
            mock = patch("services.llm_service." + name, side_effect=AssertionError("no real transport"))
            mock.start()
            self.addCleanup(mock.stop)
        self.gate = DiagnosisGate(concurrent=2, per_minute=3)
        self.client = client_for(create_app(diagnosis_gate=self.gate))
        self.addCleanup(self.client.close)
        self.data = dict(workspace_id=str(uuid4()), problem_id=1, code="pass", revision=1)

    def test_foreign_duplicate_remote_and_same_site_port_are_denied(self):
        for headers in ({"Origin": "null"}, {"Origin": "https://example.invalid"},
                        {"Host": "example.invalid"}, {"Sec-Fetch-Site": "cross-site"},
                        {"Origin": "http://127.0.0.1:8080"}, [("Origin", BASE), ("Origin", BASE)]):
            self.assertEqual(self.client.get("/api/history", headers=headers).status_code, 403)
            self.assertEqual(self.client.post("/api/submissions", json=self.data, headers=headers).status_code, 403)
        with TestClient(create_app(), base_url=BASE, client=("192.0.2.1", 2000)) as remote:
            self.assertEqual(remote.get("/api/bootstrap").status_code, 403)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_local_response_has_safe_headers_and_opaque_request_identity(self):
        response = self.client.get("/api/history", headers={"Origin": BASE, "X-Request-ID": "untrusted"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(len(response.headers["X-Request-ID"]), 32)
        self.assertNotEqual(response.headers["X-Request-ID"], self.client.get("/api/history").headers["X-Request-ID"])

    def test_reject_source_bytes_nul_extra_fields_invalid_text_and_oversized_transport(self):
        with patch("backend.app.analyze_code") as model:
            for change in ({"code": "x"*65537}, {"code": "中"*21846}, {"code": "a\0"},
                           {"code": "\ud800"}, {"misc": 1}, {"revision": 2**53}, {"code": ["a"]}):
                response = self.client.post("/api/diagnoses", content=json.dumps(dict(self.data, **change)),
                                            headers={"Content-Type": "application/json"})
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("workspace_id", response.text)
            for path in ("/api/diagnoses", "/api/workspace/sync", "/api/submissions", "/api/hints"):
                self.assertEqual(self.client.post(path, content="x"*(API_BODY_LIMIT + 1),
                                                  headers={"Content-Type": "application/json"}).status_code, 413)
                self.assertEqual(self.client.post(path, content="{}", headers={"Content-Type": "text/plain"}).status_code, 415)
            self.assertEqual(self.client.post("/api/workspace/sync", json=dict(self.data, code="")).status_code, 200)
            self.assertEqual(self.client.get("/api/problems?query=" + "a"*129).status_code, 422)
            self.assertEqual(self.client.get("/api/problems?query=" + "a"*4100).status_code, 414)
            model.assert_not_called()

    def test_ambiguous_nested_or_non_utf8_payload_cannot_reach_provider(self):
        prefix = json.dumps(self.data)[:-1].encode()
        for extra in (b',"mode":"rules","mode":"deepseek"}', b',"question":NaN}',
                      b',"question":' + b'['*2000 + b']'*2000 + b'}', b',"question":"\\ud800"}',
                      b',"question":"\\xff"}', b',"question":{"bad":true}}'):
            with patch("backend.app.analyze_code") as model:
                response = self.client.post("/api/diagnoses", content=prefix + extra,
                                            headers={"Content-Type": "application/json"})
                self.assertEqual(response.status_code, 422)
                model.assert_not_called()

    def test_body_read_elapsed_budget_stops_a_slow_stream(self):
        from services.llm_service import _read_bounded
        stream = io.BytesIO(b"x" * 32000)
        with patch("services.llm_service.monotonic", side_effect=[1, 40]):
            with self.assertRaises(TimeoutError):
                _read_bounded(stream, 30)
        self.assertLess(stream.tell(), 32000)

    def test_actual_body_bounds_and_timeout_precede_application(self):
        async def call(override, declared, messages):
            called, sent = [], []

            async def receive():
                return next(messages)

            async def send(message):
                sent.append(message)

            async def app(*args):
                called.append(True)

            scope = {"type": "http", "path": "/api/diagnoses", "method": "POST",
                     "headers": [(b"host", b"localhost:8000"), (b"content-type", b"application/json"),
                                 (b"content-length", declared)], "client": ("127.0.0.1", 10000)}
            with patch("backend.http_boundary.BODY_TIMEOUT", override):
                await LocalAPIBoundary(app, None, "unused")(scope, receive, send)
            self.assertFalse(called)
            return sent[0]["status"] if sent else None

        chunk = {"type": "http.request", "body": b"a"*300000, "more_body": True}
        for time, size, messages, expected in (
                (1, b"1", [chunk, chunk], 413), (1, b"2", [{"type": "http.disconnect"}], None),
                (1, b"xy", [], 400), (1, b"2", [{"type": "http.request", "body": b"x"}], 400),
                (0, b"1", [chunk], 408)):
            self.assertEqual(asyncio.run(call(time, size, iter(messages))), expected)

    def test_saturation_does_not_replace_inflight_candidate_and_budget_recovers(self):
        entered = threading.Barrier(3)
        release = threading.Event()

        def delayed(*args, **kwargs):
            entered.wait(5)
            self.assertTrue(release.wait(5))
            return SAFE

        responses = []

        def submit(body):
            responses.append(self.client.post("/api/diagnoses", json=body))

        with patch("backend.app.analyze_code", side_effect=delayed) as model:
            workers = [threading.Thread(target=submit, args=(dict(self.data, workspace_id=str(uuid4())),))
                       for _ in range(2)]
            for worker in workers:
                worker.start()
            try:
                entered.wait(5)
                busy = self.client.post("/api/diagnoses", json=self.data)
                self.assertEqual(busy.status_code, 429)
                self.assertIn("Retry-After", busy.headers)
                self.assertEqual(model.call_count, 2)
            finally:
                release.set()
                for worker in workers:
                    worker.join(5)
            self.assertEqual([r.status_code for r in responses], [200, 200])
            model.side_effect = None
            model.return_value = SAFE
            ok = self.client.post("/api/diagnoses", json=self.data)
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(self.client.post("/api/diagnoses", json=self.data).status_code, 429)
            confirmed = self.client.post("/api/diagnoses/accept", json={
                "workspace_id": self.data["workspace_id"], "request_id": ok.json()["request_id"], "revision": 1})
            self.assertEqual(confirmed.status_code, 200)

    def test_unrevealed_text_never_leaves_session_or_enters_activity(self):
        with patch("backend.app.analyze_code", return_value=SAFE):
            candidate = self.client.post("/api/diagnoses", json=self.data).json()
        first = self.client.post("/api/diagnoses/accept", json={
            **candidate, "workspace_id": self.data["workspace_id"]})
        self.assertNotIn(SAFE["analysis"], first.text)
        self.assertNotIn(SAFE["hints"][2], first.text)
        self.assertEqual(self.client.post("/api/submissions", json=dict(self.data, submission_id=str(uuid4()))).status_code, 200)
        stored = (self.root / "activities.json").read_text(encoding="utf-8")
        self.assertNotIn(SAFE["hints"][2], stored)
        self.assertNotIn(SAFE["analysis"], stored)
        self.assertNotIn('"code"', stored)
        for level in (1, 2):
            response = self.client.post("/api/hints", json={"workspace_id": self.data["workspace_id"],
                "revision": 1, "diagnosis_id": first.json()["diagnosis_id"], "expected_hint_level": level})
            self.assertEqual(SAFE["analysis"] in response.text, level == 2)

    def test_workspace_expiry_obeys_leases(self):
        spaces = Workspaces(2)
        with spaces.lease("a") as active:
            active.touched -= 2000
            with spaces.lease("b"):
                self.assertIn("a", spaces.entries)
        active.touched -= 2000
        with spaces.lease("b"):
            self.assertNotIn("a", spaces.entries)

    def test_oversized_or_duplicate_json_is_rejected_without_echo_or_retry(self):
        for raw in (b"x"*(UPSTREAM_LIMIT + 8), b'{"status":"completed","status":"failed"}',
                    b'{"unknown":NaN}', b'['*2000 + b']'*2000):
            stream = io.BytesIO(raw)
            with patch("services.llm_service.load_dotenv"), patch("services.llm_service.urlopen", return_value=stream) as http:
                with self.assertRaises(DiagnosisError) as caught:
                    analyze_code("pass")
                self.assertNotIn("synthetic-placeholder", str(caught.exception))
                self.assertEqual(http.call_count, 1)

    def test_obvious_solution_in_any_field_premature_hint_and_fake_verdict(self):
        for field in ("analysis", "knowledge", "error_type"):
            for value in ("class Solution: pass", "def solve(x): return x", "我已经运行了所有样例",
                          "已通过 LeetCode", "完整答案如下", "\ud800", "长"*481, "https://example.invalid/"):
                self.assertIsNone(normalize_diagnosis(dict(SAFE, **{field: value})))
        for hints in (["a", "a", "c"], ["a", "b", "return [0,1]"],
                      ["如果只剩一个数需要做什么？", "只剩一个数需要做什么", "检查范围"]):
            self.assertIsNone(normalize_diagnosis(dict(SAFE, hints=hints)))
        self.assertIsNone(normalize_diagnosis(dict(SAFE, analysis=SAFE["hints"][2])))
        self.assertIsNone(normalize_diagnosis(dict(SAFE, extra="untrusted")))
        self.assertEqual(normalize_diagnosis(SAFE), SAFE)

    def test_secret_like_source_rejected_before_configuration_and_redirect_blocked(self):
        with self.assertRaises(DiagnosisError):
            analyze_code('api_key = "synthetic-value-for-tests"')
        self.assertIsNone(_NoRedirect().redirect_request(None, None, 302, "redirect", {}, "https://example.invalid/"))


class HealthTests(unittest.TestCase):
    def test_custom_origin_cannot_advertise_an_unreachable_runner(self):
        executor = ExecutionService(ExecutionConfig(enabled=True), Mock())
        with TestClient(create_app(execution_service=executor), base_url="http://127.0.0.1:8081",
                        client=("127.0.0.1", 30303)) as client:
            status = client.get("/api/health").json()
            self.assertFalse(status["execution_available"])
            self.assertEqual(status["execution"]["reason"], "UNSUPPORTED_ORIGIN")
            self.assertEqual(client.get("/api/execution/session").status_code, 403)
            executor.runner.availability.assert_not_called()

    def test_health_checks_availability_caches_and_exposes_no_internal_exception(self):
        for available, reason in ((True, None), (False, "IMAGE_UNAVAILABLE"), (False, "DOCKER_UNAVAILABLE")):
            runner = Mock()
            if reason == "DOCKER_UNAVAILABLE":
                runner.availability.side_effect = RuntimeError("internal-only")
            else:
                runner.availability.return_value = {"available": available, "reason": reason}
            service = ExecutionService(ExecutionConfig(enabled=True), runner)
            with client_for(create_app(execution_service=service)) as client:
                for _ in range(2):
                    data = client.get("/api/health").json()
                    self.assertTrue(data["ok"])
                    self.assertEqual(data["execution_available"], available)
                    self.assertEqual(data["execution"]["reason"], reason)
                    self.assertEqual(data["execution"]["engine_verified"], available)
                    self.assertNotIn("internal-only", str(data))
                runner.availability.assert_called_once()
                service._cleanup_failed = True
                self.assertEqual(client.get("/api/health").json()["execution"]["reason"], "CLEANUP_UNCONFIRMED")
                runner.run.assert_not_called()

    def test_disabled_invalid_and_simultaneous_probes_do_not_start_docker(self):
        runner = Mock()
        self.assertEqual(ExecutionService(ExecutionConfig(), runner).health()["reason"], "EXECUTION_DISABLED")
        with patch.dict(os.environ, {"AI_TUTOR_EXECUTION_ENABLED": "invalid"}):
            self.assertEqual(ExecutionService(runner=runner).health()["reason"], "EXECUTION_CONFIG_INVALID")
        service = ExecutionService(ExecutionConfig(enabled=True), runner)
        with service._health_lock:
            self.assertEqual(service.health()["reason"], "PROBE_IN_PROGRESS")
        runner.availability.assert_not_called()
