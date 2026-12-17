"""Browser snapshots and admission control. No credential or model access here."""
from collections import deque
from contextlib import contextmanager
from math import ceil
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Literal, Optional
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services.teaching_policy import SOURCE_LIMIT, valid_source

Language = Literal["python", "java", "c", "cpp"]
MAX_REVISION = 2**53 - 1


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Snapshot(RequestModel):
    workspace_id: UUID
    problem_id: int = Field(gt=0, strict=True)
    code: str = Field(strict=True, max_length=SOURCE_LIMIT)
    revision: int = Field(ge=0, le=MAX_REVISION, strict=True)
    language: Language = "python"

    @field_validator("code")
    @classmethod
    def bounded_source(cls, value):
        if not valid_source(value):
            raise ValueError("代码须为 64 KiB 以内的 UTF-8 文本。")
        return value  # The editor can intentionally sync an empty buffer.


class Acceptance(RequestModel):
    workspace_id: UUID
    request_id: str = Field(min_length=1, max_length=64, strict=True)
    revision: int = Field(ge=0, le=MAX_REVISION, strict=True)


class HintRequest(RequestModel):
    workspace_id: UUID
    diagnosis_id: str = Field(min_length=1, max_length=64, strict=True)
    revision: int = Field(ge=0, le=MAX_REVISION, strict=True)
    expected_hint_level: Optional[int] = Field(default=None, ge=1, le=3, strict=True)


class EvidenceSnapshot(Snapshot):
    execution_id: Optional[UUID] = None


class DiagnosisRequest(EvidenceSnapshot):
    mode: Literal["deepseek", "rules"] = "deepseek"
    question: str = Field(default="", strict=True, max_length=240)

    @field_validator("question")
    @classmethod
    def valid_question(cls, value):
        if not valid_source(value):
            raise ValueError("无效的问题")
        return value.strip()


class Submission(EvidenceSnapshot):
    submission_id: UUID


class Review(EvidenceSnapshot):
    event_id: UUID
    assessment: Literal["again", "guided", "independent"]


class AcceptedProblem(RequestModel):
    problem_id: int = Field(gt=0, strict=True)
    confirmed: bool = Field(strict=True)
    event_id: UUID
    language: Language = "python"


class DiagnosisGate:
    """Per application, non-queueing. Limit starts as well as in-flight work."""
    def __init__(self, concurrent=2, per_minute=20):
        self._slots = BoundedSemaphore(concurrent)
        self._starts = deque()
        self._lock = Lock()
        self._per_minute = per_minute

    @contextmanager
    def admit(self, *, remote=True):
        if not self._slots.acquire(blocking=False):
            raise HTTPException(429, "正在处理其他诊断，请稍后再试。", headers={"Retry-After": "1"})
        try:
            if remote:
                with self._lock:
                    now = monotonic()
                    while self._starts and self._starts[0] <= now - 60:
                        self._starts.popleft()
                    if len(self._starts) >= self._per_minute:
                        delay = max(1, ceil(60 + self._starts[0] - now))
                        raise HTTPException(429, "本分钟诊断次数已达上限，请稍后再试。",
                                            headers={"Retry-After": str(delay)})
                    self._starts.append(now)
            yield
        finally:
            self._slots.release()
