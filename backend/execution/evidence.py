"""Short-lived, workspace-bound run references. Never store code or streams."""
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException


def _binding(snapshot):
    return (snapshot.workspace_id, snapshot.problem_id, snapshot.language,
            sha256(snapshot.code.encode("utf-8")).digest())


def _summary(result):
    judge = result.judge
    failed = next((row for row in judge["cases"]
                   if not row["passed"] and row["error_type"] != "not_run"), None)
    # Only server-owned labels, counts and status. A driver's exception name is
    # a bounded observation, not proof of the underlying cause.
    return {"scope": judge["scope"], "suite_version": judge["suite_version"],
            "status": result.status, "passed": judge["passed"], "total": judge["total"],
            "executed": judge["executed"], "all_passed": judge["all_passed"],
            "case_id": failed["case_id"] if failed else None,
            "focus": failed["focus"] if failed else None,
            "issue": failed["error_type"] if failed else result.error_code,
            "official_accepted": False}


class ExecutionEvidence:
    def __init__(self, limit=256, ttl=1800):
        self.limit = limit
        self.ttl = ttl
        self._lock = Lock()
        self._entries = OrderedDict()

    def _expire(self):
        now = monotonic()
        while self._entries and next(iter(self._entries.values()))[0] <= now:
            self._entries.popitem(last=False)

    def issue(self, request, result):
        # A malformed transport frame is not evidence of a student error.
        if (request.workspace_id is None or not result.cleanup_confirmed or result.status == "SYSTEM_ERROR"
                or result.error_code == "INVALID_RESULT_PROTOCOL"):
            return None
        key = uuid4()
        with self._lock:
            self._expire()
            while len(self._entries) >= self.limit:
                self._entries.popitem(last=False)
            self._entries[key] = (monotonic() + self.ttl, _binding(request), _summary(result))
        return key

    def resolve(self, snapshot):
        if snapshot.execution_id is None:
            return None
        with self._lock:
            self._expire()
            entry = self._entries.get(snapshot.execution_id)
        if not entry or entry[1] != _binding(snapshot):
            raise HTTPException(409, "执行结果已过期或与当前草稿不一致。请重新运行，或取消关联后重试。")
        return entry[2].copy()
