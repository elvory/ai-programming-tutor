"""Transport and grading for server-selected Python exercises."""
import copy
import json
import math
from pathlib import Path

from backend.execution.comparison import mismatch
from backend.execution.suites import SUITES

RESULT_PREFIX = "\x1eAI_TUTOR_RESULT_V1:"
# Read as data only. The sole interpreter for this file is inside Docker.
BOOTSTRAP = Path(__file__).with_name("python_driver.txt").read_text(encoding="utf-8")


def _invalid_constant(_value):
    raise ValueError("non-finite JSON")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _bounded_value(value):
    pending = [(value, 0)]
    count = 0
    while pending:
        current, depth = pending.pop()
        count += 1
        if depth > 16 or count > 8192:
            return False
        if isinstance(current, float) and not math.isfinite(current):
            return False
        if type(current) is int and current.bit_length() > 1024:
            return False
        if isinstance(current, str):
            try:
                current.encode("utf-8")
            except UnicodeEncodeError:
                return False
        if isinstance(current, list):
            pending.extend((child, depth + 1) for child in current)
        elif isinstance(current, dict):
            pending.extend((child, depth + 1) for child in current.values())
            pending.extend((key, depth + 1) for key in current)
    return True


def parse_result(stdout, stderr, exit_code):
    """Validate a bounded, untrusted transport, never trust a reported verdict."""
    lines = stdout.split("\n")
    envelopes = [line for line in lines if line.startswith(RESULT_PREFIX)]
    visible = "\n".join(line for line in lines if not line.startswith(RESULT_PREFIX))
    result = {"status": "RUNTIME_ERROR", "stdout": visible, "stderr": stderr,
              "candidate": None, "error_message": "程序未返回有效的函数执行结果。",
              "error_code": "INVALID_RESULT_PROTOCOL"}
    if len(envelopes) != 1:
        return result
    try:
        envelope = json.loads(envelopes[0][len(RESULT_PREFIX):], parse_constant=_invalid_constant,
                              object_pairs_hook=_unique_object)
    except (ValueError, TypeError, RecursionError):
        return result
    if not isinstance(envelope, dict) or not _bounded_value(envelope):
        return result
    kind = envelope.get("kind")
    if kind == "return" and exit_code == 0 and set(envelope) == {"kind", "value"}:
        result.update(status="SUCCESS", candidate=envelope["value"],
                      error_message=None, error_code=None)
    elif kind in ("compile_error", "runtime_error") and exit_code != 0:
        result.update(status="COMPILE_ERROR" if kind == "compile_error" else "RUNTIME_ERROR",
                      error_message="Python 语法检查失败。" if kind == "compile_error" else "Python 程序运行失败。",
                      error_code="PYTHON_SYNTAX_ERROR" if kind == "compile_error" else "PYTHON_RUNTIME_ERROR")
        # This text is student-controlled and already stream-size bounded.
        if kind == "runtime_error":
            if type(envelope.get("case_index")) is int:
                result["case_index"] = envelope["case_index"]
            exception = envelope.get("exception")
            if exception in ("IndexError", "TypeError", "KeyError", "AttributeError", "ValueError",
                             "ZeroDivisionError", "NameError", "RecursionError", "OverflowError"):
                result["exception"] = exception
        message = envelope.get("message")
        if isinstance(message, str):
            result["stderr"] = (stderr + "\n" + message).strip()[:65536]
    return result


class PythonAdapter:
    """Dispatch by catalog ID and slug. One container, one wall-clock budget per batch."""

    def __init__(self, problem_id, scope):
        self.problem_id = problem_id
        self.suite = SUITES[problem_id]
        self.slug = self.suite.slug
        self.scope = scope
        self.multiple = scope == "local_tests"
        self.suite_version = self.slug + ("-local-v1" if self.multiple else "-public-example-v1")
        self.rows = copy.deepcopy(self.suite.rows[1:] if self.multiple else self.suite.rows[:1])

    def _inputs(self, row):
        return copy.deepcopy(dict(zip(self.suite.parameters.split(), row[2:], strict=True)))

    @property
    def case_input(self):
        inputs = [self._inputs(row) for row in self.rows]
        if self.problem_id == 1 and not self.multiple:
            return inputs[0]
        return {"method": self.suite.method, "cases": inputs, "multiple": self.multiple}

    def not_run(self, failed_index=None, exception=None):
        return self._report(None, failed_index, exception)

    def judge(self, candidate):
        values = candidate if self.multiple else [candidate]
        if not isinstance(values, list) or len(values) != len(self.rows):
            return self._report(None, protocol_error=True)
        return self._report(values)

    def _report(self, values, failed_index=None, exception=None, protocol_error=False):
        cases = []
        for index, row in enumerate(self.rows):
            inputs = self._inputs(row)
            actual = None if values is None else values[index]
            error = "not_run"
            if values is not None:
                error = mismatch(self.suite.comparison, inputs, row[1], actual)
            elif failed_index == index:
                error = exception or "runtime_error"
            passed = error is None
            cases.append({
                "case_id": ("local-" if self.multiple else "example-") + str(index + 1),
                "focus": row[0], "input": inputs, "expected": copy.deepcopy(row[1]), "actual": actual,
                "passed": passed, "status": "not_run" if values is None else "passed" if passed else "failed",
                "error_type": error,
            })
        passed = sum(item["passed"] for item in cases)
        return {"scope": self.scope, "suite_version": self.suite_version, "passed": passed,
                "total": len(cases), "executed": len(cases) if values is not None else 0,
                "all_passed": bool(cases) and passed == len(cases), "official_accepted": False,
                "invalid_batch": protocol_error, "cases": cases}


def supports(problem_id, slug):
    return type(problem_id) is int and problem_id in SUITES and SUITES[problem_id].slug == slug


def get_adapter(problem_id, slug="two-sum", scope="public_examples"):
    if not supports(problem_id, slug) or scope not in ("public_examples", "local_tests"):
        raise ValueError("题目或测试范围尚未适配。")
    return PythonAdapter(problem_id, scope)
