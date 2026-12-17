"""Offline catalog cross-checks, candidate semantics and API contract regressions."""
import ast
import copy
import json
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.execution.adapters.python_adapter import RESULT_PREFIX, get_adapter, parse_result, supports
from backend.execution.comparison import mismatch
from backend.execution.config import ExecutionConfig
from backend.execution.docker_runner import SandboxResult
from backend.execution.service import ExecutionService
from backend.execution.suites import SUITES
from services.problem_service import load_problems


class JudgingTests(unittest.TestCase):
    def test_manifest_covers_exact_catalog_and_template_signatures(self):
        problems = load_problems()
        self.assertEqual({p["id"] for p in problems}, set(SUITES))
        for p in problems:
            with self.subTest(pid=p["id"]):
                spec = SUITES[p["id"]]
                self.assertTrue(supports(p["id"], p["slug"]))
                self.assertFalse(supports(p["id"], p["slug"] + "-other"))
                method = ast.parse(p["python_template"]).body[-1].body[0]
                self.assertEqual(method.name, spec.method)
                self.assertEqual([arg.arg for arg in method.args.args[1:]],
                                 [name for name in spec.parameters.split() if name != "pos"])
                # Only the tracked catalog's constant examples are read here.
                example = p["examples"][0]
                code = example["input"].replace("null", "None").replace("tail connects to index ", "pos = ")
                inputs = ast.parse("f(" + code + ")").body[0].value.keywords
                self.assertEqual([kw.arg for kw in inputs], spec.parameters.split())
                self.assertEqual([ast.literal_eval(kw.value) for kw in inputs], list(spec.rows[0][2:]))
                self.assertEqual(ast.literal_eval(example["output"].replace("null", "None")), spec.rows[0][1])
                self.assertEqual(len(spec.rows), 5)
                self.assertEqual(len({repr(row[2:]) for row in spec.rows}), len(spec.rows))

    def test_all_160_expectations_and_invalid_candidates(self):
        for pid, spec in SUITES.items():
            with self.subTest(pid=pid):
                public = get_adapter(pid, spec.slug)
                local = get_adapter(pid, spec.slug, "local_tests")
                self.assertNotEqual(public.suite_version, local.suite_version)
                self.assertTrue(public.judge(spec.rows[0][1])["all_passed"])
                values = [row[1] for row in spec.rows[1:]]
                report = local.judge(values)
                self.assertEqual((report["passed"], report["total"], report["executed"]), (4, 4, 4))
                self.assertFalse(report["official_accepted"])
                self.assertEqual(report["scope"], "local_tests")
                self.assertTrue(local.judge(values[:3])["invalid_batch"])
                self.assertFalse(local.judge([None]*4)["all_passed"])
                payload = local.case_input
                self.assertNotIn("expected", payload)
                self.assertNotIn("expected", json.dumps(payload["cases"]))
                payload["cases"][0].clear()
                report["cases"][0]["input"].clear()
                self.assertTrue(local.case_input["cases"][0])
                self.assertEqual(local.not_run()["executed"], 0)

    def test_nested_order_and_multiplicity_are_domain_specific(self):
        examples = [
            ("groups", [["ab", "ba", "ab"], [""]], [[""], ["ab", "ab", "ba"]], [[""], ["ab", "ba"]]),
            ("subsets", [[], [1, 2]], [[2, 1], []], [[2, 1], [1, 2]]),
            ("permutations", [[1, 2], [2, 1]], [[2, 1], [1, 2]], [[1, 2], [1, 2]]),
            ("intervals", [[1, 2], [4, 5]], [[4, 5], [1, 2]], [[2, 1], [4, 5]]),
            ("levels", [[1], [2, 3]], [[1], [2, 3]], [[1], [3, 2]]),
            ("tree", [2, None, 3], [2, None, 3], [2, 3, None]),
            ("linked", [3, 5], [3, 5], [5, 3]),
            ("integers", [1], [1], [True]),
            ("int", 0, 0, False),
            ("bool", True, True, 1)]
        for rule, expected, good, bad in examples:
            with self.subTest(rule=rule):
                self.assertIsNone(mismatch(rule, {}, expected, good))
                self.assertIsNotNone(mismatch(rule, {}, expected, bad))
                for malformed in (None, {}, "1", 1.0, [[False]]):
                    self.assertIsNotNone(mismatch(rule, {}, expected, malformed))

    def test_reject_unserializable_candidate_and_untrusted_case_labels(self):
        for value in (chr(0xD800), {chr(0xD800): None}, 2**1200):
            raw = RESULT_PREFIX + json.dumps({"kind": "return", "value": value})
            self.assertEqual(parse_result(raw, "", 0)["status"], "RUNTIME_ERROR")
        raw = RESULT_PREFIX + json.dumps({"kind": "runtime_error", "exception": "secret", "case_index": True})
        parsed = parse_result(raw, "", 1)
        self.assertNotIn("exception", parsed)
        self.assertNotIn("case_index", parsed)

    def test_new_problem_and_scope_allowed_but_not_client_tests_or_contradictory_batches(self):
        runner = Mock()
        service = ExecutionService(ExecutionConfig(enabled=True), runner)
        with TestClient(create_app(execution_service=service), base_url="http://127.0.0.1:8000",
                        client=("127.0.0.1", 50000)) as client:
            session = client.get("/api/execution/session").json()
            headers = {"X-Execution-Token": session["token"]}
            self.assertEqual(set(session["capabilities"]["problem_ids"]), set(SUITES))
            payload = {"problem_id": 217, "code": "pass", "language": "python", "scope": "local_tests"}
            for change in [{"cases": []}, {"expected": []}, {"scope": "official"}, {"language": "c"}]:
                self.assertEqual(client.post("/api/execution/run", headers=headers, json=dict(payload, **change)).status_code, 422)
            runner.run.assert_not_called()
            values = [False, False, True, True]
            for value, passed in ((values, 4), ([True]*4, 2), (values[:-1], 0)):
                runner.run.return_value = SandboxResult("SUCCESS", stdout=RESULT_PREFIX + json.dumps(
                    dict(kind="return", value=copy.deepcopy(value))), exit_code=0)
                response = client.post("/api/execution/run", headers=headers, json=payload)
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["judge"]["scope"], "local_tests")
                self.assertEqual(body["judge"]["passed"], passed)
                self.assertEqual(body["status"], "SUCCESS" if len(value) == 4 else "RUNTIME_ERROR")
                self.assertFalse(body["judge"]["official_accepted"])
