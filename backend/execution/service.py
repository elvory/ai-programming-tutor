"""Bounded local orchestration. Never calls AI, drafts or activity writers."""
from math import isfinite
from threading import BoundedSemaphore, Lock
from time import monotonic

from services.problem_service import get_problem, load_problems

from .adapters.python_adapter import get_adapter, parse_result, supports
from .suites import SUITES
from .config import ExecutionConfig
from .docker_runner import DockerRunner
from .exceptions import ExecutionBusy
from .schemas import ExecutionRequest, ExecutionResponse


class ExecutionRejected(Exception):
    """A safe request rejection, before any container is created."""

    def __init__(self, status_code, error_code, message):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


class ExecutionService:
    def __init__(self, config=None, runner=None):
        self._config_invalid = False
        try:
            self.config = config if config is not None else ExecutionConfig.from_env()
        except (TypeError, ValueError):
            # Optional execution settings must not disable the existing tutor.
            self.config = ExecutionConfig()
            self._config_invalid = True
        self.runner = runner if runner is not None else DockerRunner(self.config)
        self._slots = BoundedSemaphore(self.config.max_concurrent)
        self._cleanup_failed = False
        self._health_lock = Lock()
        self._probe = None
        self._probe_until = 0.0

    def health(self):
        """Report local readiness, independent of process liveness and capacity.

        Cache only the non-executing probe. Each real run still calls preflight.
        A cleanup failure always takes precedence over a cached successful probe.
        """
        reason = ("EXECUTION_CONFIG_INVALID" if self._config_invalid else
                  "CLEANUP_UNCONFIRMED" if self._cleanup_failed else
                  "EXECUTION_DISABLED" if not self.config.enabled else None)
        if reason:
            return {"available": False, "reason": reason, "engine_verified": False}
        if not self._health_lock.acquire(blocking=False):
            return {"available": False, "reason": "PROBE_IN_PROGRESS", "engine_verified": False}
        try:
            if self._probe is None or monotonic() >= self._probe_until:
                try:
                    probe = self.runner.availability()
                    ready = probe["available"] is True
                    known = ("DOCKER_UNAVAILABLE", "DOCKER_NOT_INSTALLED", "IMAGE_UNAVAILABLE",
                             "UNSAFE_DOCKER_ENGINE", "CLEANUP_UNCONFIRMED")
                    failure = probe.get("reason")
                    reason = None if ready else (failure if failure in known else "DOCKER_UNAVAILABLE")
                except Exception:
                    ready, reason = False, "DOCKER_UNAVAILABLE"
                self._probe = {"available": ready, "engine_verified": ready, "reason": reason}
                self._probe_until = monotonic() + 5
            if self._cleanup_failed:
                return {"available": False, "reason": "CLEANUP_UNCONFIRMED", "engine_verified": False}
            return self._probe.copy()
        finally:
            self._health_lock.release()

    def capabilities(self, problems=None):
        problems = load_problems() if problems is None else problems
        known = [p["id"] for p in problems if supports(p["id"], p["slug"])]
        return {
            "enabled": self.config.enabled and not self._cleanup_failed,
            "engine_verified": False,
            "configuration_valid": not self._config_invalid,
            "languages": ["python"],
            "problem_ids": known,
            "case_counts": {str(pid): len(SUITES[pid].rows) - 1 for pid in known},
            "judging_scope": "public_examples",
            "scopes": ["public_examples", "local_tests"],
            "official_accepted": False,
            "max_concurrent": self.config.max_concurrent,
            "note": "仅限本机 Python 练习。公开示例与本地测试分别比较，每次运行前检查 Docker。",
        }

    def run(self, request: ExecutionRequest):
        if self._config_invalid:
            raise ExecutionRejected(503, "EXECUTION_CONFIG_INVALID", "执行配置不正确，代码执行暂不可用。")
        if not self.config.enabled:
            raise ExecutionRejected(503, "EXECUTION_DISABLED", "代码执行尚未启用，请按 README 配置本机 Docker。")
        if self._cleanup_failed:
            raise ExecutionRejected(503, "CLEANUP_UNCONFIRMED", "上次执行资源回收未确认，执行已暂停，请检查 Docker。")
        if len(request.code.encode("utf-8")) > self.config.code_limit:
            raise ExecutionRejected(413, "SOURCE_TOO_LARGE", "代码超过服务端大小限制。")
        problem = get_problem(request.problem_id)
        if problem is None:
            raise ExecutionRejected(404, "PROBLEM_NOT_FOUND", "未找到这道题。")
        if not supports(request.problem_id, problem.get("slug")):
            raise ExecutionRejected(422, "PROBLEM_NOT_SUPPORTED", "当前题目尚未适配本地执行。")
        adapter = get_adapter(request.problem_id, problem["slug"], request.scope)
        if not self._slots.acquire(blocking=False):
            raise ExecutionRejected(429, "EXECUTION_BUSY", "当前已有代码执行，请稍后重试。")
        try:
            try:
                result = self.runner.run(request.code, adapter.case_input, str(request.request_id))
                self._probe_until = 0.0
                cleanup = result.cleanup_confirmed is True
                if not cleanup:
                    self._cleanup_failed = True
                fields = {
                    "status": result.status,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                    "candidate": None,
                    "error_message": result.error_message,
                    "error_code": result.error_code,
                }
                if fields["status"] in {"SUCCESS", "RUNTIME_ERROR"} and cleanup:
                    fields.update(parse_result(result.stdout, result.stderr, result.exit_code))
                if not cleanup:
                    fields.update(status="SYSTEM_ERROR", error_message="执行资源回收未确认，执行已暂停。",
                                  error_code="CLEANUP_UNCONFIRMED")
                if fields["status"] == "SUCCESS":
                    judge = adapter.judge(fields["candidate"])
                    if judge["invalid_batch"]:
                        fields.update(status="RUNTIME_ERROR", error_code="INVALID_RESULT_PROTOCOL",
                                      error_message="本地测试未返回完整结果，本次无法比较。")
                else:
                    judge = adapter.not_run(fields.get("case_index"), fields.get("exception"))
                # Parser diagnostics originate in the untrusted container and
                # may add a message to stderr. Enforce the configured byte caps
                # again after parsing, including multi-byte Unicode text.
                for name, limit in (("stdout", self.config.stdout_limit), ("stderr", self.config.stderr_limit)):
                    fields[name] = fields[name].encode("utf-8", errors="replace")[:limit].decode("utf-8", errors="ignore")
                elapsed = result.execution_time_ms
                if elapsed is not None and (not isinstance(elapsed, (int, float)) or not isfinite(elapsed) or elapsed < 0):
                    elapsed = None
                return ExecutionResponse(
                    status=fields["status"], stdout=fields["stdout"], stderr=fields["stderr"],
                    exit_code=result.exit_code, execution_time_ms=elapsed,
                    problem_id=request.problem_id, request_id=str(request.request_id),
                    error_message=fields["error_message"], error_code=fields["error_code"],
                    cleanup_confirmed=cleanup, limits=result.limits,
                    judge=judge,
                )
            except ExecutionBusy:
                raise ExecutionRejected(429, "EXECUTION_BUSY", "当前已有代码执行，请稍后重试。") from None
            except Exception:
                # No exception text, host paths or inherited environment crosses this boundary.
                self._cleanup_failed = True
                return ExecutionResponse(
                    status="SYSTEM_ERROR", stdout="", stderr="", exit_code=None, execution_time_ms=None,
                    problem_id=request.problem_id, request_id=str(request.request_id),
                    error_message="代码执行服务暂时无法完成请求，请检查 Docker 后重试。",
                    error_code="EXECUTION_SYSTEM_ERROR", cleanup_confirmed=False,
                    judge=adapter.not_run(),
                )
        finally:
            self._slots.release()
