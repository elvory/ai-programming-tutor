"""Self-assessment, scheduling and traceability are independent of completion."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import create_app
from services.activity_service import (build_heatmap, load_activities, problem_status, record_review,
                                       summarize_activity, valid_execution)
from services.learning_service import build_learning_profile
from services.problem_service import load_problems

CATALOG = load_problems()


def review(day, assessment="independent", **changes):
    return {**dict(event_id=uuid4().hex, timestamp=f"2026-01-{day:02d}T12:30:00+08:00",
                   title="sample", problem_id=217, language="python", kind="review",
                   hints_used=[], assessment=assessment), **changes}


def result(ok=True):
    return dict(scope="local_tests", suite_version="fixture", passed=4 if ok else 3,
                total=4, executed=4, all_passed=ok, status="SUCCESS", official_accepted=False)


def submission(day, execution, **changes):
    return {**dict(submission_id=uuid4().hex, timestamp=f"2026-01-{day:02d}T12:30:00+08:00",
                   title="sample", problem_id=217, language="python", kind="submission",
                   hints_used=[], execution=execution), **changes}


def profile(events, records=None, today="2026-01-30"):
    return build_learning_profile(events, records or [], CATALOG, today)


class LearningTests(unittest.TestCase):
    def test_out_of_range_hints_cannot_be_counted_as_review_or_diagnosis(self):
        from services.history_service import build_activity_rows, build_history_rows
        bad = review(2, hints_used=[1, 4])
        diagnosis = dict(record_id="broken", question="q", error_type="x", knowledge="k",
                         created_at=bad["timestamp"], leetcode_id=217, language="python",
                         hint_level=7, hints_used=[1, 7])
        evidence = profile([bad, submission(2, result(), hints_used=[4])], [diagnosis])
        self.assertEqual(evidence["review_count"], 0)
        self.assertEqual(evidence["diagnoses"], 0)
        self.assertEqual(evidence["local_outcomes"], [])
        self.assertEqual(build_history_rows([diagnosis], [bad])[0]["状态"], "记录异常")
        self.assertEqual(build_activity_rows([bad])[0]["状态"], "记录异常")
        self.assertEqual(bad["hints_used"], [1, 4])

    def test_invalid_hint_trace_cannot_inflate_a_valid_diagnosis(self):
        base = dict(record_id="a", question="q", error_type="x", knowledge="k",
                    created_at=review(1)["timestamp"], leetcode_id=217, language="python", hint_level=1)
        rows = [base, dict(base, record_id="b", hints_used=[1, 1]),
                dict(base, record_id="c", hints_used=[1, 2]), dict(base, record_id="  ")]
        self.assertEqual(profile([], rows)["diagnoses"], 1)

    def test_spaced_intervals_keep_early_and_duplicate_reviews_from_promoting(self):
        first = review(1)
        early = review(2)
        events = [early, first, first, review(1), review(31)]
        actual = profile(events, today="2026-01-04")
        self.assertEqual(actual["review_count"], 3)
        self.assertEqual(actual["due_count"], 1)
        plan = actual["review_plan"][0]
        self.assertEqual((plan["due_date"], plan["review_days"], plan["interval"]), ("2026-01-04", 2, 3))
        plan = profile(events+[review(4), review(11), review(25)])["review_plan"][0]
        self.assertEqual((plan["due_date"], plan["interval"]), ("2026-02-24", 30))
        again = profile(events+[review(4), review(11, "again")])["review_plan"][0]
        self.assertEqual(again["due_date"], "2026-01-12")

    def test_same_day_latest_language_is_independent_and_evidence_conflicts(self):
        events = [review(1, timestamp="2025-12-31T16:10:00Z"), review(1, "guided"),
                  review(1, language="java"), review(2, problem_id=1, hints_used=[1]),
                  review(2, problem_id=20, execution=result(False))]
        plans = {(r["problem_id"], r["language"]): r for r in profile(events)["review_plan"]}
        self.assertEqual(plans[(217, "python")]["assessment"], "guided")
        self.assertEqual(plans[(217, "python")]["review_days"], 1)
        self.assertEqual(plans[(217, "java")]["interval"], 3)
        for pid in (1, 20):
            self.assertTrue(plans[(pid, "python")]["conflict"])
            self.assertEqual(plans[(pid, "python")]["interval"], 1)

    def test_reviews_and_unknown_completions_cannot_inflate_catalog(self):
        self_report = dict(kind="accepted", title="sample", problem_id=99999,
                           event_id="other", timestamp="2026-01-01T01:00:00Z")
        events = [review(1), review(1, language="java"), self_report]
        summary = summarize_activity(events, CATALOG, "2026-01-05")
        self.assertEqual(summary["completed_ids"], set())
        self.assertEqual(summary["total_submissions"], 0)
        self.assertEqual(summarize_activity(events, [], "2026-01-05")["completed_ids"], {99999})
        self.assertEqual(sum(r["count"] for r in build_heatmap(events, "2026-01-05")), 0)
        self.assertEqual(problem_status(events, 217, "2026-01-05"),
                         dict(problem_id=217, accepted=False, submission_count=0, last_submission_at=None))

    def test_count_explicit_local_results_not_reviews_examples_or_repeat_ids(self):
        first = submission(1, result(False))
        second = submission(3, result())
        example = submission(2, dict(result(), scope="public_examples"))
        events = [second, example, first, first, review(4, execution=result(False))]
        actual = profile(events)
        self.assertTrue(actual["limited"])
        self.assertEqual(actual["local_outcomes"], [dict(problem_id=217, language="python", attempts=2,
                         passes=1, last_passed=True, recovered=True, last_date="2026-01-03")])
        self.assertEqual(profile(events+[submission(5, result(), problem_id=p) for p in (1, 20)])["limited"], False)
        for invalid in (None, {}, dict(result(), passed=True), dict(result(), executed=2),
                        dict(result(), all_passed=False), dict(result(), official_accepted=True)):
            self.assertFalse(valid_execution(invalid))

    def test_legacy_malformed_future_labels_and_duplicates_do_not_become_facts(self):
        valid = dict(record_id="a", leetcode_id=217, language="python", session_id="A",
                     question="x", created_at="2026-01-01T06:00:00Z", source="rules",
                     error_type="可能越界", knowledge="边界", hint_level=2)
        records = [valid, valid, None, {"question": "legacy"}, dict(valid, record_id="b", language=[]),
                   dict(valid, record_id="c", error_type="未匹配到已知问题", hint_level=1),
                   dict(valid, record_id="d", created_at="2027-01-01T00:00:00Z")]
        events = [review(1, assessment=[]), review(1, language=None), review(3, session_id="B"),
                  review(1, problem_id=123456), []]
        actual = profile(events, records)
        self.assertEqual((actual["sessions"], actual["problems"], actual["diagnoses"]), (2, 1, 2))
        self.assertEqual(actual["hint_levels"], {"1": 1, "2": 1, "3": 0})
        self.assertEqual(len(actual["signals"]), 1)
        self.assertEqual(actual["signals"][0]["problem_ids"], [217])
        self.assertEqual(actual["signals"][0]["count"], 1)
        self.assertNotIn("score", actual)

    def test_transfer_uses_real_overlap_and_excludes_completed(self):
        self.assertIsNone(profile([])["transfer"])
        self.assertEqual(profile([review(1)])["transfer"]["problem_id"], 1)
        accepted = dict(kind="accepted", title="Two Sum", problem_id=1,
                        event_id="done", timestamp="2026-01-01T01:00:00Z")
        item = profile([review(2, language="java"), accepted])["transfer"]
        self.assertEqual(item["language"], "java")
        self.assertNotIn(item["problem_id"], [217, 1])
        self.assertIn("哈希表", item["reason"])


class LearningAPI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.events = Path(temp.name) / "activities.json"
        self.records = Path(temp.name) / "records.json"
        env = patch.dict(os.environ, {"AI_TUTOR_ACTIVITIES_PATH": str(self.events),
                                     "AI_TUTOR_RECORDS_PATH": str(self.records)})
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(create_app(), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 4000))
        self.addCleanup(self.client.close)
        self.snap = dict(workspace_id=str(uuid4()), problem_id=217, revision=1, code="private_code_variable = 1")
        self.data = dict(self.snap, event_id=str(uuid4()), assessment="independent")

    def test_review_idempotence_conflict_and_no_source_written(self):
        for _ in range(2):
            self.assertEqual(self.client.post("/api/reviews", json=self.data).status_code, 200)
        self.assertEqual(self.client.post("/api/reviews", json=dict(self.data, assessment="again")).status_code, 409)
        self.assertEqual(self.client.post("/api/reviews", json=dict(self.data, hints_used=[])).status_code, 422)
        self.assertEqual(self.client.post("/api/reviews", json=dict(self.data, execution_id=str(uuid4()))).status_code, 409)
        self.assertEqual(self.client.post("/api/reviews", json=dict(self.data, assessment="mastered")).status_code, 422)
        self.assertEqual(self.client.post("/api/reviews", json=dict(self.data, revision=0)).status_code, 409)
        self.assertEqual(len(load_activities()), 1)
        self.assertNotIn(self.snap["code"], self.events.read_text(encoding="utf8"))
        self.assertFalse(self.records.exists())
        self.assertEqual(self.client.get("/api/learning").json()["independent_reports"], 1)
        self.assertEqual(self.client.get("/api/bootstrap").json()["summary"]["completed_ids"], [])

    def test_tutoring_session_records_hints_and_history_retains_indices(self):
        record_review(1, "x", assessment="again", event_id="first")
        req = self.client.post("/api/diagnoses", json=dict(self.snap, mode="rules")).json()
        self.client.post("/api/diagnoses/accept", json=dict(req, workspace_id=self.snap["workspace_id"])).raise_for_status()
        self.client.post("/api/reviews", json=self.data).raise_for_status()
        self.client.post("/api/submissions", json=dict(self.snap, submission_id=str(uuid4()))).raise_for_status()
        actual = self.client.get("/api/learning").json()
        self.assertEqual(actual["sessions"], 1)
        self.assertEqual(actual["hint_levels"]["1"], 1)
        self.assertTrue(next(r for r in actual["review_plan"] if r["problem_id"] == 217)["conflict"])
        history = self.client.get("/api/history?problem_id=217").json()
        self.assertEqual([row["原始索引"] for row in history["activities"]], ["1", "2"])
        self.assertIn("自评独立", history["activities"][0]["活动类型"])
        self.assertEqual(len(history["records"]), 1)
        self.assertNotIn(self.snap["workspace_id"], json.dumps(actual))

    def test_compact_route_equivalent_and_profile_isolation(self):
        self.records.write_text("{", encoding="utf8")
        self.assertEqual(self.client.get("/api/learning").status_code, 503)
        full, small = [self.client.get("/api/bootstrap" + suffix) for suffix in ("", "?compact=true")]
        for row, reduced in zip(full.json()["route"], small.json()["route"], strict=True):
            self.assertEqual([p["id"] for p in row["problems"]], reduced["problems"])
        self.assertLess(len(small.content), len(full.content) * .75)
        self.assertEqual(full.json()["capability"], small.json()["capability"])
        self.assertEqual(self.records.read_text(encoding="utf8"), "{")
