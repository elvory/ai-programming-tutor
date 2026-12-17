"""Opt-in smoke checks for every case and signature. No code runs on the host."""
import os
from pathlib import Path
import tempfile
import textwrap
import unittest

from backend.execution.config import ExecutionConfig
from backend.execution.docker_runner import DockerRunner
from backend.execution.schemas import ExecutionRequest
from backend.execution.service import ExecutionService
from backend.execution.suites import SUITES
from services.problem_service import get_problem


def oracles():
    raw = (Path(__file__).parent / "fixtures" / "catalog_oracles.txt").read_text(encoding="utf-8")
    sections = (part.split("\n", 1) for part in raw.split("\n@@")[1:])
    return {int(pid): body for pid, body in sections}


def sample(pid, body):
    template = get_problem(pid)["python_template"]
    assert template.rstrip().endswith("        pass")
    return template.rstrip().removesuffix("        pass") + textwrap.indent(body, "        ") + "\n"


@unittest.skipUnless(os.environ.get("AI_TUTOR_DOCKER_INTEGRATION") == "1", "real Docker integration is opt-in")
class DockerCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = ExecutionConfig(enabled=True, image=os.environ.get("AI_TUTOR_EXECUTION_IMAGE", "python:3.12-slim"))
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        runner = DockerRunner(config, lock_directory=temp.name)
        check = runner.availability()
        if not check["available"]:
            raise unittest.SkipTest("Local engine unavailable: " + check["reason"])
        cls.service = ExecutionService(config, runner)
        cls.sources = oracles()

    def run_sample(self, pid, body, scope="local_tests"):
        result = self.service.run(ExecutionRequest(problem_id=pid, language="python", code=sample(pid, body), scope=scope))
        self.assertTrue(result.cleanup_confirmed, result.error_code)
        self.assertFalse(result.judge["official_accepted"])
        self.assertEqual(result.judge["scope"], scope)
        self.assertEqual(result.judge["total"], 4 if scope == "local_tests" else 1)
        return result

    def test_public_only_shortcut_fails_extended_suite(self):
        result = self.run_sample(1, "return [1, 2]")
        self.assertEqual(result.status, "SUCCESS")
        self.assertFalse(result.judge["all_passed"])
        self.assertEqual(result.judge["executed"], 4)

    def test_runtime_error_identifies_one_case_without_false_partial_pass(self):
        result = self.run_sample(217, "if len(nums) > 1: raise IndexError('fixture')\nreturn False")
        self.assertEqual(result.status, "RUNTIME_ERROR")
        self.assertEqual(result.judge["cases"][1]["error_type"], "IndexError")
        self.assertIn("solution.py:", result.stderr)
        self.assertEqual(result.judge["passed"], 0)

    def test_accidental_cycle_in_returned_list_is_bounded(self):
        result = self.run_sample(206, "if head: head.next = head\nreturn head")
        self.assertEqual(result.status, "RUNTIME_ERROR")
        self.assertIn("cycle", result.stderr)

    def test_new_globals_per_case(self):
        result = self.run_sample(217, "assert 'seen' not in globals()\nglobals()['seen'] = True\nreturn False")
        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.judge["passed"], 2)


def check_exercise(pid):
    def test(self):
        for scope in ("public_examples", "local_tests"):
            with self.subTest(scope=scope):
                result = self.run_sample(pid, self.sources[pid], scope)
                self.assertEqual(result.status, "SUCCESS", result.stderr or result.error_code)
                self.assertTrue(result.judge["all_passed"], result.judge["cases"])
    return test


for identity, suite in SUITES.items():
    setattr(DockerCatalogTests, f"test_{identity:04}_{suite.method}", check_exercise(identity))
