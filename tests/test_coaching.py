"""Execution -> tutoring -> active submission, with no network or real records."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.execution.adapters.python_adapter import RESULT_PREFIX
from backend.execution.config import ExecutionConfig
from backend.execution.docker_runner import SandboxResult
from backend.execution.evidence import ExecutionEvidence
from backend.execution.schemas import ExecutionRequest
from backend.execution.service import ExecutionService
from services.llm_service import analyze_code_rules
from services.problem_service import get_problem


def fake_response(error="语法错误"):
    result = {"error_type": error, "knowledge": "集合", "analysis": "需要继续确认输入是否重复。",
              "hints": ["记录的是什么？", "试着比较两组输入。", "推演每个元素加入后的集合大小。"]}
    output = {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": json.dumps(result)}]}]}
    return io.BytesIO(json.dumps(output).encode())


class TeachingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.events = self.base / "activities.json"
        self.records = self.base / "records.json"
        env = patch.dict(os.environ, {"AI_TUTOR_ACTIVITIES_PATH": str(self.events),
                         "AI_TUTOR_RECORDS_PATH": str(self.records), "DEEPSEEK_API_KEY": "synthetic-test",
                         "DEEPSEEK_MODEL": "deepseek-flash"})
        env.start()
        self.addCleanup(env.stop)
        http = patch("services.llm_service.urlopen", side_effect=lambda *a, **kw: fake_response())
        self.http = http.start()
        self.addCleanup(http.stop)
        dotenv = patch("services.llm_service.load_dotenv")
        self.dotenv = dotenv.start()
        self.addCleanup(dotenv.stop)
        self.runner = Mock()
        self.service = ExecutionService(ExecutionConfig(enabled=True), self.runner)
        self.client = TestClient(create_app(execution_service=self.service), base_url="http://127.0.0.1:8000",
                                 client=("127.0.0.1", 4000))
        self.addCleanup(self.client.close)
        self.snap = dict(workspace_id=str(uuid4()), code="# code for fixture only", problem_id=217, language="python")

    def run_code(self, answers=None):
        value = [False, False, True, True] if answers is None else answers
        raw = "stdout-sensitive\n" + RESULT_PREFIX + json.dumps({"kind": "return", "value": value})
        self.runner.run.return_value = SandboxResult("SUCCESS", raw, "stderr-sensitive", 0)
        token = self.client.get("/api/execution/session").json()["token"]
        reply = self.client.post("/api/execution/run", json=dict(self.snap, scope="local_tests"),
                                 headers={"X-Execution-Token": token})
        self.assertEqual(reply.status_code, 200)
        return reply.json()["execution_id"]

    def diagnose(self, **payload):
        candidate = self.client.post("/api/diagnoses", json={**self.snap, "revision": 1, **payload})
        self.assertEqual(candidate.status_code, 200, candidate.text)
        self.assertNotIn("hints", candidate.text)
        final = self.client.post("/api/diagnoses/accept", json={
            **candidate.json(), "workspace_id": self.snap["workspace_id"]})
        self.assertEqual(final.status_code, 200, final.text)
        return final.json()

    def test_offline_diagnosis_uses_observed_failure_without_credentials(self):
        key = self.run_code([True]*4)
        self.assertTrue(key)
        self.assertFalse(self.records.exists() or self.events.exists())
        response = self.diagnose(mode="rules", execution_id=key)
        d = response["diagnosis"]
        self.assertEqual(d["source"], "rules")
        self.assertTrue(d["is_mock"])
        self.assertEqual(d["execution"]["passed"], 2)
        self.assertEqual(d["execution"]["focus"], "单元素")
        self.assertEqual(len(d["hints"]), 1)
        self.assertFalse(self.events.exists())
        self.http.assert_not_called()
        self.dotenv.assert_not_called()
        self.runner.run.assert_called_once()
        receipt = self.client.post("/api/submissions", json=dict(
            self.snap, submission_id=str(uuid4()), revision=1, execution_id=key))
        self.assertEqual(receipt.status_code, 200, receipt.text)
        event = json.loads(self.events.read_text(encoding="utf-8"))[0]
        self.assertEqual(event["execution"], d["execution"])
        self.assertEqual(event["hints_used"], [1])
        for data in (self.records, self.events):
            text = data.read_text(encoding="utf-8")
            for sentinel in ("stdout-sensitive", "stderr-sensitive", self.snap["code"], key):
                self.assertNotIn(sentinel, text)
        self.assertEqual(self.client.get("/api/bootstrap").json()["summary"]["completed_problems"], 0)

    def test_receipt_bound_to_problem_code_language_workspace_and_ttl(self):
        key = self.run_code()
        for change in ({"code": "other"}, {"language": "c"}, {"workspace_id": str(uuid4())},
                       {"problem_id": 1}, {"execution_id": str(uuid4())}):
            data = {**self.snap, "revision": 1, "execution_id": key, **change}
            self.assertEqual(self.client.post("/api/diagnoses", json=data).status_code, 409)
            self.assertEqual(self.client.post("/api/submissions", json=dict(
                data, submission_id=str(uuid4()))).status_code, 409)
        self.assertEqual(self.client.post("/api/diagnoses", json=dict(
            self.snap, revision=1, execution={"all_passed": True})).status_code, 422)
        with patch("backend.execution.evidence.monotonic", return_value=10**12):
            self.assertEqual(self.client.post("/api/diagnoses", json=dict(
                self.snap, revision=1, execution_id=key)).status_code, 409)
        self.http.assert_not_called()
        self.assertFalse(self.events.exists() or self.records.exists())

    def test_infrastructure_failures_are_never_teaching_evidence(self):
        request = ExecutionRequest(**self.snap)
        book = ExecutionEvidence()
        for run in (SandboxResult("SYSTEM_ERROR"), SandboxResult("SUCCESS", cleanup_confirmed=False)):
            self.assertIsNone(book.issue(request, run))

    def test_protocol_mismatch_is_not_an_observed_student_failure(self):
        # Missing result frame or wrong number of local results. Neither should
        # count against the learner or become evidence for a model diagnosis.
        token = self.client.get("/api/execution/session").json()["token"]
        for raw in ("no frame", RESULT_PREFIX + json.dumps({"kind": "return", "value": [False]})):
            self.runner.run.return_value = SandboxResult("SUCCESS", raw, "", 0)
            reply = self.client.post("/api/execution/run", json=dict(self.snap, scope="local_tests"),
                                     headers={"X-Execution-Token": token})
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.json()["error_code"], "INVALID_RESULT_PROTOCOL")
            self.assertIsNone(reply.json()["execution_id"])
        self.assertFalse(self.events.exists() or self.records.exists())

    def test_failed_followup_preserves_seen_levels_for_same_draft_review_only(self):
        accepted = self.diagnose(mode="rules")
        self.client.post("/api/hints", json={"workspace_id": self.snap["workspace_id"], "revision": 1,
                         "diagnosis_id": accepted["diagnosis_id"], "expected_hint_level": 1}).raise_for_status()
        next_result = self.diagnose(revision=2, question="为什么？")
        self.assertEqual(next_result["hint_level"], 1)
        self.http.side_effect = TimeoutError()
        for revision in (3, 4):
            response = self.client.post("/api/diagnoses", json=dict(self.snap, revision=revision, question="再想一下"))
            self.assertEqual(response.status_code, 502)
        payload = dict(self.snap, revision=4, assessment="independent", event_id=str(uuid4()))
        self.client.post("/api/reviews", json=payload).raise_for_status()
        plan = self.client.get("/api/learning").json()["review_plan"][0]
        self.assertTrue(plan["conflict"])
        self.assertEqual(plan["interval"], 1)
        for offset, change in enumerate((dict(code="new draft"), dict(language="java"),
                                         dict(problem_id=1), dict(workspace_id=str(uuid4())))):
            revision = 5 + 2 * offset
            self.diagnose(revision=revision, mode="rules")
            self.client.post("/api/reviews", json={**payload, "revision": revision + 1,
                             "event_id": str(uuid4()), **change}).raise_for_status()
        events = json.loads(self.events.read_text(encoding="utf-8"))
        self.assertEqual([e["hints_used"] for e in events], [[1, 2], [], [], [], []])
        self.assertTrue(all("diagnosis" not in event and "code" not in event for event in events))

    def test_expired_receipt_rejection_preserves_help_until_edit_sync(self):
        self.diagnose(mode="rules")
        rejected = self.client.post("/api/diagnoses", json=dict(
            self.snap, mode="rules", revision=2, execution_id=str(uuid4())))
        self.assertEqual(rejected.status_code, 409)
        for revision in (2, 3):
            if revision == 3:
                # A new edit intent invalidates the old hint history for this
                # draft even when an intermediate edit was coalesced.
                self.client.post("/api/workspace/sync", json=dict(self.snap, revision=3)).raise_for_status()
            self.client.post("/api/reviews", json=dict(self.snap, revision=revision, assessment="independent",
                                                      event_id=str(uuid4()))).raise_for_status()
        events = json.loads(self.events.read_text(encoding="utf-8"))
        self.assertEqual([e["hints_used"] for e in events], [[1], []])

    def test_unaccepted_diagnosis_is_not_a_hint_observation(self):
        self.client.post("/api/diagnoses", json=dict(self.snap, revision=1, mode="rules")).raise_for_status()
        self.client.post("/api/reviews", json=dict(self.snap, revision=1, assessment="independent",
                                                  event_id=str(uuid4()))).raise_for_status()
        self.assertEqual(json.loads(self.events.read_text(encoding="utf-8"))[0]["hints_used"], [])

    def test_static_syntax_observation_identifies_the_local_parser(self):
        result = analyze_code_rules("def incomplete(:\n    pass")
        self.assertIn(f"Python {sys.version_info.major}.{sys.version_info.minor}", result["analysis"])
        self.assertIn("容器", result["analysis"])
        self.assertIn("语法", result["error_type"])

    def test_model_cannot_override_a_run_and_no_streams_are_sent(self):
        key = self.run_code()
        result = self.diagnose(execution_id=key)
        self.assertTrue(result["diagnosis"]["execution"]["all_passed"])
        self.assertIn("待验证", result["diagnosis"]["caution"])
        outgoing = json.loads(self.http.call_args.args[0].data)["input"]
        self.assertNotIn("sensitive", outgoing)
        self.assertNotIn(key, outgoing)
        self.assertEqual(json.loads(outgoing)["coaching"]["execution"]["passed"], 4)
        self.http.side_effect = lambda *a, **kw: fake_response("暂未发现明确错误")
        second = self.diagnose(execution_id=self.run_code([False]*4), revision=2)
        self.assertIn("运行未通过", second["diagnosis"]["caution"])

    def test_followup_sends_only_explicit_question_and_same_source_labels(self):
        first = self.diagnose()
        self.client.post("/api/hints", json={"workspace_id": self.snap["workspace_id"], "revision": 1,
                         "diagnosis_id": first["diagnosis_id"], "expected_hint_level": 1})
        question = "重复元素第一次出现时应该如何检查？"
        next_result = self.diagnose(revision=2, question=question)
        self.assertEqual(next_result["hint_level"], 1)
        outgoing = json.loads(json.loads(self.http.call_args.args[0].data)["input"])["coaching"]
        self.assertEqual(outgoing, {"question": question, "previous": {
            "hint_level": 2, "error_type": "语法错误", "knowledge": "集合"}})
        self.assertNotIn(question, self.records.read_text(encoding="utf-8"))
        self.diagnose(revision=3, question=question, code="different")
        outgoing = json.loads(json.loads(self.http.call_args.args[0].data)["input"])["coaching"]
        self.assertNotIn("previous", outgoing)

    def test_offline_foreign_language_questions_and_invalid_modes_rejected(self):
        for extra in ({"mode": "rules", "language": "java"}, {"mode": "rules", "question": "why?"},
                      {"mode": "unknown"}, {"question": "x"*241}):
            self.assertEqual(self.client.post("/api/diagnoses", json=dict(self.snap, revision=1, **extra)).status_code, 422)
        self.http.assert_not_called()
        self.dotenv.assert_not_called()

    def test_rule_handles_guard_comments_expressions_and_incomplete_templates(self):
        for source in ('# range(len(nums))\n# nums[i+1]', 'text = "nums[i+1] range(len(nums))"',
                       'for i in range(len(nums)):\n    if i+1<len(nums): print(nums[i+1])',
                       'for i in range(len(nums)):\n    if i+1==len(nums): break\n    print(nums[i+1])',
                       'for i in range(len(nums)):\n    x = nums[i+1] if i+1<len(nums) else None'):
            self.assertEqual(analyze_code_rules(source)["error_type"], "未匹配到已知问题")
        self.assertIn("边界", analyze_code_rules('for pos in range(len(items)):\n    print(items[pos + 1])')["error_type"])
        self.assertEqual(analyze_code_rules("x=1\n"*1000)["error_type"], "暂无法分析")
        self.assertEqual(analyze_code_rules(get_problem(49)["python_template"], get_problem(49))["error_type"], "实现不完整")
        self.assertIn("重复", analyze_code_rules(
            "class Solution:\n def twoSum(self, nums, target): return [0, 0]", get_problem(1))["error_type"])
        self.assertIn("复杂度", analyze_code_rules(
            "class Solution:\n def search(self, nums, target): return nums.index(target)", get_problem(704))["error_type"])

    def test_success_and_cost_are_separate_even_for_guarded_search(self):
        code = "class Solution:\n def search(self, nums, target): return nums.index(target) if target in nums else -1"
        run = dict(scope="local_tests", status="SUCCESS", all_passed=True, passed=4, total=4)
        result = analyze_code_rules(code, get_problem(704), execution=run)
        self.assertIn("4/4", result["analysis"])
        self.assertIn("对数", result["analysis"])
        self.assertNotIn("引发异常", result["analysis"])
        self.assertIn("未发现反例", result["error_type"])

    def test_bounded_summary_types_produce_three_coaching_steps(self):
        for state, issue, label in (("RUNTIME_ERROR", "IndexError", "运行时异常"),
                                    ("TIME_LIMIT_EXCEEDED", None, "资源"),
                                    ("OUTPUT_LIMIT_EXCEEDED", None, "资源"),
                                    ("MEMORY_LIMIT_EXCEEDED", None, "资源"),
                                    ("COMPILE_ERROR", None, "语法"),
                                    ("SUCCESS", None, "未发现反例")):
            run = dict(scope="public_examples", status=state, issue=issue,
                       passed=1, total=1, all_passed=state == "SUCCESS")
            result = analyze_code_rules("pass", get_problem(1), execution=run)
            self.assertIn(label, result["error_type"])
            self.assertEqual(len(set(result["hints"])), 3)
            self.assertIn("?", result["hints"][0].replace("？", "?"))
