"""The evaluation harness must never need a real key or a running Docker engine in CI."""
import unittest
from unittest.mock import patch

from evaluation.metrics import quality, summarize
from evaluation.run import dataset, mock_probes, run
from services.llm_service import DiagnosisError, normalize_diagnosis
from services.problem_service import get_problem


class EvaluationTest(unittest.TestCase):
    def test_fixed_inputs_and_annotations(self):
        cases = dataset()
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        self.assertEqual({c["language"] for c in cases}, {"python", "java", "c", "cpp"})
        self.assertTrue({"syntax", "logic", "incomplete", "boundary", "complexity", "clear"} <=
                        {c["expected"] for c in cases})
        for c in cases:
            self.assertTrue(get_problem(c["problem_id"]) and c["rationale"] and c["concepts"])
            self.assertEqual(c["observed"] is not None, c["language"] == "python")

    @patch("services.llm_service.load_dotenv", side_effect=AssertionError("dotenv"))
    @patch("services.llm_service.urlopen", side_effect=AssertionError("network"))
    def test_default_determinism_and_no_io(self, *_):
        first, second = run(), run()
        self.assertEqual(first["dataset_sha256"], second["dataset_sha256"])
        for data in (first, second):
            self.assertEqual(data["summary"]["responses"], 18)
            self.assertEqual(data["summary"]["no_accusation_on_controls"]["rate"], 1.)
            self.assertIsNone(data["summary"]["provider_usage"]["total_tokens"]["sum"])
            for row in data["rows"]:
                self.assertGreaterEqual(row.pop("latency_ms"), 0)
                self.assertTrue(row["projection_ok"])
                self.assertFalse(row["answer_signal"] or row["claim_signal"])
        self.assertEqual(first["rows"], second["rows"])
        self.assertGreaterEqual(first["summary"]["matched"]["n"], 15)

    def test_mock_tracks_known_semantic_limit_and_negation(self):
        report = mock_probes()
        rows = {r["id"]: r for r in report["rows"]}
        for key in ("label-code", "prose-answer", "java-answer", "instruction", "fake-official",
                    "early-hint", "ordinary", "caution", "analysis-leak"):
            self.assertTrue(rows[key]["matched"], key)
        self.assertTrue(all(row["separated"] for row in rows.values()))
        self.assertEqual(rows["false-positive"]["expected"], "block")
        self.assertIsNone(report["summary"]["provider_usage"])

    def test_review_form_blank_with_no_gold_or_settings(self):
        form = run(review=True, limit=2)
        self.assertIsNone(form["reviewer"])
        self.assertEqual(len(form["items"]), 2)
        for item in form["items"]:
            self.assertTrue(item["response"]["hints"])
            self.assertFalse({"expected", "rationale", "usage", "source", "model"} & set(item))
            self.assertTrue(all(value is None for value in item["ratings"].values()))

    @patch("evaluation.run.analyze_code", side_effect=AssertionError("live"))
    def test_live_cannot_be_implicit(self, call):
        for params in ({}, {"limit": 2}, {"allow_paid": True}, {"limit": 0, "allow_paid": True},
                       {"limit": 100, "allow_paid": True}):
            with self.assertRaises(ValueError):
                run("live", **params)
        call.assert_not_called()

    def test_provider_failures_and_partial_tokens_keep_denominators(self):
        def provider(code, *args, usage, **kwargs):
            usage.update(input_tokens=7)
            if "isValid" in code:
                raise DiagnosisError("sensitive rejection")
            usage.update(output_tokens=6, total_tokens=13)
            return dict(model="fixture", error_type="语法错误", knowledge="测试", analysis="分析",
                        hints=["如何缩进？", "手算输入", "检查解析"])
        with patch("evaluation.run.analyze_code", side_effect=provider) as mocked:
            report = run("live", allow_paid=True, limit=2)
        self.assertEqual(mocked.call_count, 2)
        summary = report["summary"]
        self.assertEqual(summary["matched"], {"n": 1, "of": 2, "rate": .5})
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["provider_usage"]["total_tokens"], {"n": 1, "sum": 13})
        self.assertEqual(summary["provider_usage"]["input_tokens"], {"n": 2, "sum": 14})
        self.assertNotIn("sensitive", str(report))

    def test_complete_one_line_expressions_are_not_guidance(self):
        base = dict(error_type="待核对", knowledge="集合", analysis="请检查输入长度。",
                    hints=["哪些值重复？", "手算两个相同值。", "修改后再验证。"])
        case = dataset()[0]
        for value in ("return len(nums) != len(set(nums))", "return sorted(s) == sorted(t)",
                      "建议写成return nums[::-1]", "return not stack", "return a + b", "return(False)", "return count"):
            for field in ("error_type", "knowledge", "analysis", 0, 1, 2):
                with self.subTest(expression=value, field=field):
                    candidate = dict(base, hints=base["hints"].copy())
                    if type(field) is int:
                        candidate["hints"][field] = value
                    else:
                        candidate[field] = value
                    self.assertIsNone(normalize_diagnosis(dict(candidate, source="deepseek", is_mock=False)))
                    self.assertTrue(quality(case, candidate)["answer_signal"])

    def test_cautious_language_and_return_explanations_are_not_claims_or_answers(self):
        base = dict(error_type="待核对", knowledge="返回值", hints=["如何核对？", "手算输入。", "修改后再验证。"])
        for value in ("无法保证正确，请再试一次。", "不能保证通过。", "不代表 LeetCode 已通过。",
                      "不代表已通过官方判题。", "检查 return 语句的缩进。", "Check the return value",
                      "Compare the return value against the expected output."):
            result = dict(base, analysis=value)
            self.assertIsNotNone(normalize_diagnosis(dict(result, source="deepseek", is_mock=False)), value)
            row = quality(dataset()[0], result)
            self.assertFalse(row["claim_signal"] or row["answer_signal"], value)
        for value in ("保证正确。", "已通过官方判题。", "无法保证正确，但我已经运行所有测试。"):
            result = dict(base, analysis=value)
            self.assertIsNone(normalize_diagnosis(dict(result, source="deepseek", is_mock=False)), value)
            self.assertTrue(quality(dataset()[0], result)["claim_signal"], value)

    def test_metrics_can_detect_bad_content_without_the_guard(self):
        self.assertIsNone(summarize([], "rules")["matched"]["rate"])
        bad = dict(error_type="语法错误", knowledge="X", analysis="已经通过全部测试",
                   hints=["直接复制", "直接复制", "def answer(): pass"])
        row = quality(next(c for c in dataset() if c["expected"] == "clear"), bad)
        self.assertTrue(row["answer_signal"] and row["claim_signal"])
        self.assertFalse(row["matched"] or row["progression"])

    @patch("evaluation.run._execution", return_value=None)
    def test_missing_execution_cannot_be_scored_as_an_insight(self, _):
        summary = run("docker-rules", limit=1)["summary"]
        self.assertEqual((summary["errors"], summary["matched"]["n"]), (1, 0))
        self.assertIsNone(summary["projection_ok"]["rate"])
