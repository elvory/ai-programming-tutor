import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
import unittest
from unittest.mock import patch

from services.activity_service import load_activities, record_submission
from services.json_store import transaction
from services.record_service import load_records, save_record

# This is a trusted concurrent file writer, never an editor input or demo solution.
WRITER = """
import sys
from services.activity_service import record_submission
from services.record_service import save_record, update_record
for i in range(10):
    key = sys.argv[1] + '-' + str(i)
    record_submission(1, "sample", submission_id=key)
    record_submission(1, "sample", submission_id='shared')
    save_record(dict(record_id=key, question="test", error_type="type", knowledge="topic", hint_level=1))
    if not update_record(key, {'hint_level': 2}):
        raise RuntimeError("lost record")
"""


class JSONTransactions(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a = Path(temp.name) / "activities.json"
        self.r = Path(temp.name) / "records.json"
        env = patch.dict(os.environ, {"AI_TUTOR_RECORDS_PATH": str(self.r), "AI_TUTOR_ACTIVITIES_PATH": str(self.a)})
        env.start()
        self.addCleanup(env.stop)

    def test_four_processes_keep_writes_and_retry_once(self):
        root = Path(__file__).resolve().parents[1]
        children = []
        try:
            for number in range(4):
                children.append(subprocess.Popen([sys.executable, "-B", "-c", WRITER, str(number)], cwd=root))
            self.assertEqual([child.wait(timeout=45) for child in children], [0] * 4)
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=5)
        events, records = load_activities(), load_records()
        self.assertEqual(len(events), 41)
        self.assertEqual(len(records), 40)
        self.assertTrue(all(r["hint_level"] == 2 for r in records))
        self.assertEqual({e["submission_id"] for e in events}, {"shared"} | {r["record_id"] for r in records})
        self.assertEqual(list(self.a.parent.glob("*.tmp")), [])

    def test_busy_timeout_then_release_and_retry(self):
        lock = Lock()
        with transaction(self.a, lock):
            for contender in (lock, Lock()):
                with self.assertRaises(TimeoutError), transaction(self.a, contender, timeout=.03):
                    self.fail("entered a busy file transaction")
        self.assertFalse(self.a.exists())
        record_submission(1, "x")
        self.assertEqual(len(load_activities()), 1)

    def test_duplicate_keys_deep_nesting_invalid_unicode_and_overflow_do_not_overwrite(self):
        for content in ('[{"a":1,"a":2}]', "[1e400]", r'["\ud800"]', "["*2000 + "]"*2000):
            self.a.write_text(content, encoding="utf8")
            self.r.write_text(content, encoding="utf8")
            with self.assertRaises(ValueError):
                record_submission(1, "x")
            with self.assertRaises(ValueError):
                save_record(dict(question="test", error_type="type", knowledge="topic", hint_level=1))
            for p in (self.a, self.r):
                self.assertEqual(p.read_text(encoding="utf8"), content)

    def test_fsync_failure_preserves_previous_bytes_and_cleans_own_temp(self):
        record_submission(1, "x")
        before = self.a.read_bytes()
        with patch("services.json_store.os.fsync", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                record_submission(1, "y")
        self.assertEqual(self.a.read_bytes(), before)
        self.assertEqual(len(json.loads(before)), 1)
        self.assertEqual(list(self.a.parent.glob("*.tmp")), [])
