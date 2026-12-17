"""Additional input variations, not replacements for the frozen eval dataset."""
import contextlib
import io
import json
import os
from textwrap import indent
import unittest
from unittest.mock import patch

from services.local_coach import inspect_python
from services.llm_service import analyze_code, DiagnosisError
from services.problem_service import get_problem


def source(name, argument, body):
    return f"class Solution:\n    def {name}(self, {argument}):\n" + indent(body, "        ")


class BoundaryCoaching(unittest.TestCase):
    def test_nonnegative_floor_in_nonempty_maximum_subarray(self):
        for algorithm in (
            "record = 0\nfor x in a:\n    record = max(x, record)\nreturn record",
            "s = ans = 0\nfor x in a:\n    s += x\n    ans = max(0, s, ans)\nreturn ans",
            "answer: int = 0\nfor number in a:\n    answer = max(answer, number)\nreturn answer",
        ):
            result = inspect_python(source("maxSubArray", "a", algorithm), get_problem(53))
            self.assertIn("边界", result["error_type"])
            self.assertIn("负", result["hints"][1])
            self.assertEqual(len(set(result["hints"])), 3)

    def test_no_floor_accusation_for_negative_handling_or_unknown_reassignments(self):
        for algorithm in (
            "best = a[0]\nfor x in a:\n    best = max(best, x)\nreturn best",
            "if max(a) < 0:\n    return max(a)\nbest = 0\nfor x in a:\n    best = max(best, x)\nreturn best",
            "ans = 0\nans = a[0]\nfor x in a:\n    ans = max(ans, x)\nreturn ans",
            "ans = 0\nfor x in a:\n    ans = max(x, -2)\nreturn ans",
            "ans = 0\nfor x in a:\n    ans = max(ans, x)\nreturn ans if ans else max(a)",
        ):
            result = inspect_python(source("maxSubArray", "a", algorithm), get_problem(53))
            self.assertNotIn("边界", result["error_type"])

    def test_empty_tree_is_a_risk_only_for_immediate_unconditional_child_reads(self):
        for algorithm in ("return 1 + self.maxDepth(node.right)", "child = node.left\nreturn 1"):
            result = inspect_python(source("maxDepth", "node", algorithm), get_problem(104))
            self.assertIn("空", result["error_type"])
        for algorithm in (
            "if node is None:\n    return 0\nreturn 1 + self.maxDepth(node.left)",
            "return 1 + self.maxDepth(node.left) if node else 0",
            "return node and self.maxDepth(node.left) or 0",
            "helper = lambda: node.left\nreturn 0",
        ):
            result = inspect_python(source("maxDepth", "node", algorithm), get_problem(104))
            self.assertNotIn("空节点", result["error_type"])

    def test_external_syntax_claim_checks_local_evidence_without_running_code(self):
        correct = source("containsDuplicate", "a", "print('not executed')\nreturn False")
        broken = source("containsDuplicate", "a", "if a\n    return False")
        diagnosis = dict(error_type="Python 语法错误", knowledge="缩进", analysis="请观察分支。",
                         hints=["你写了几条语句？", "对比两行的开头。", "检查条件和缩进。"])
        response = dict(status="completed", output=[dict(type="message", content=[
            dict(type="output_text", text=json.dumps(diagnosis))])])
        def fake(*_, **__):
            return io.BytesIO(json.dumps(response).encode())
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "fixture", "DEEPSEEK_MODEL": "deepseek-flash"}), \
                patch("services.llm_service.load_dotenv"), patch("services.llm_service.urlopen", side_effect=fake), \
                patch("builtins.print", side_effect=AssertionError("source must not run")):
            with self.assertRaisesRegex(DiagnosisError, "语法"):
                analyze_code(correct, get_problem(217))
            self.assertEqual(analyze_code(broken, get_problem(217))["error_type"], diagnosis["error_type"])
            confirmed = analyze_code(correct, get_problem(217), coaching={"execution": {"status": "COMPILE_ERROR"}})
            self.assertEqual(confirmed["error_type"], diagnosis["error_type"])

    def test_offline_cli_fails_on_nested_errors(self):
        from evaluation.__main__ import main
        with patch("sys.argv", ["evaluation"]), patch("evaluation.__main__.run", return_value={"summary": {"errors": 1}}), \
                patch("evaluation.__main__.mock_probes", return_value={"summary": {}}), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as exit_code:
            main()
        self.assertEqual(exit_code.exception.code, 1)
