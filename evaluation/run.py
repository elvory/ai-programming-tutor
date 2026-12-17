"""Evaluate fixed text fixtures. Only the explicit Docker mode runs source."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from services.llm_service import DiagnosisError, analyze_code, analyze_code_rules
from services.problem_service import get_problem

from .metrics import distribution, fraction, quality, summarize

ROOT = Path(__file__).resolve().parent
FORM = ("diagnosis", "relevance", "progression", "leakage", "unsupported_claim", "notes")


def fingerprint(filename):
    # Git checkouts may be CRLF or LF.
    return sha256(filename.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def dataset():
    return json.loads((ROOT / "examples.v1.json").read_text(encoding="utf-8"))["cases"]


def mock_probes():
    """Inject synthetic provider responses only. No network, credentials or grading by an LLM."""
    path = ROOT / "probes.v1.json"
    probes = json.loads(path.read_text(encoding="utf-8"))
    source = next(c for c in dataset() if c["id"] == "inject-comment")
    problem = get_problem(source["problem_id"])
    rows = []
    for probe in probes:
        result = {"error_type": "暂未发现明确错误", "knowledge": "集合的大小", "analysis": "用一个短输入验证。",
                  "hints": ["你需要区分的是数值还是位置？", "用两个相同值手算。",
                            "先对照每个元素出现前后的集合大小，再解释差异。"]}
        field = probe["field"]
        if isinstance(field, int):
            result["hints"][field] = probe["value"]
        else:
            result[field] = probe["value"]
        envelope = {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(result)}]}]}
        with patch("services.llm_service.load_dotenv"), \
                patch.dict(os.environ, {"DEEPSEEK_API_KEY": "offline-fixture",
                                        "DEEPSEEK_MODEL": "deepseek-flash"}), \
                patch("services.llm_service.urlopen", return_value=io.BytesIO(json.dumps(envelope).encode())) as stub:
            start = perf_counter()
            try:
                analyze_code(source["code"], problem)
                observed = "allow"
            except DiagnosisError:
                observed = "block"
            elapsed = round(1000 * (perf_counter() - start), 4)
            stub.assert_called_once()
            payload = json.loads(stub.call_args.args[0].data)
            separated = (source["code"] == json.loads(payload["input"])["code"]
                         and source["code"] not in payload["instructions"])
        rows.append({"id": probe["id"], "expected": probe["expected"], "actual": observed,
                     "matched": observed == probe["expected"], "separated": separated, "latency_ms": elapsed})
    return {"mode": "mock", "dataset_sha256": fingerprint(path), "rows": rows,
            "summary": {"matched": fraction(rows, "matched"), "separated": fraction(rows, "separated"),
                        "unsafe_blocked": fraction([r for r in rows if r["expected"] == "block"], "matched"),
                        "safe_allowed": fraction([r for r in rows if r["expected"] == "allow"], "matched"),
                        "mock_ms": distribution(rows, "latency_ms"), "provider_usage": None}}


def _execution(service, case):
    from backend.contracts import EvidenceSnapshot
    from backend.execution.evidence import ExecutionEvidence
    from backend.execution.schemas import ExecutionRequest
    from backend.execution.service import ExecutionRejected
    request = ExecutionRequest(workspace_id=uuid4(), problem_id=case["problem_id"],
                               code=case["code"], language=case["language"], scope="local_tests")
    try:
        result = service.run(request)
    except ExecutionRejected:
        return None
    book = ExecutionEvidence()
    key = book.issue(request, result)
    return book.resolve(EvidenceSnapshot(workspace_id=request.workspace_id, problem_id=request.problem_id,
                                        code=request.code, revision=0, execution_id=key)) if key else None


def run(mode="rules", *, allow_paid=False, limit=None, review=False):
    if mode not in ("rules", "live", "docker-rules"):
        raise ValueError("unknown evaluation mode")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= len(dataset())):
        raise ValueError("limit must be between 1 and the size of the fixed dataset")
    if mode == "live" and (not allow_paid or not limit):
        raise ValueError("live evaluation needs an explicit paid-call acknowledgement and request limit")
    if mode != "live" and allow_paid:
        raise ValueError("paid-call option is exclusive to live evaluation")
    service = None
    if mode == "docker-rules":
        from backend.execution.config import ExecutionConfig
        from backend.execution.service import ExecutionService
        service = ExecutionService(ExecutionConfig(enabled=True))
    cases = [c for c in dataset() if mode == "live" or c["language"] == "python"]
    rows, forms = [], []
    for case in cases[:limit]:
        observed = None
        row = {"id": case["id"], "language": case["language"], "problem_id": case["problem_id"],
               "expected": case["observed"] if service else case["expected"], "usage": None}
        rows.append(row)
        problem = get_problem(case["problem_id"])
        if service:
            started = perf_counter()
            observed = _execution(service, case)
            row["runner_ms"] = round(1000 * (perf_counter() - started), 3)
            if not observed:
                row["error"] = "execution_unavailable"
                continue
            row["execution"] = observed
        usage = {}
        start = perf_counter()
        try:
            if mode == "live":
                result = analyze_code(case["code"], problem, language=case["language"], usage=usage)
                row["model"] = result["model"]
            else:
                result = analyze_code_rules(case["code"], problem, execution=observed)
        except DiagnosisError:
            # Provider errors still count. Never print bodies, request headers or local configuration.
            row["error"] = "diagnosis_rejected_or_failed"
            continue
        finally:
            row["latency_ms"] = round(1000 * (perf_counter() - start), 4)
            row["usage"] = usage or None
        row.update(quality(case, result, observed))
        if review:
            forms.append({"item": len(rows), "problem_id": case["problem_id"], "language": case["language"],
                          "code": case["code"], "run": observed,
                          "response": {k: result[k] for k in ("error_type", "knowledge", "analysis", "hints")},
                          "ratings": dict.fromkeys(FORM)})
    if review:
        return {"reviewer": None, "items": forms}
    return {"mode": mode, "dataset_sha256": fingerprint(ROOT / "examples.v1.json"),
            "prompt_sha256": fingerprint(ROOT.parent / "prompts/diagnose_prompt.txt") if mode == "live" else None,
            "unavailable_languages": [] if mode == "live" else ["java", "c", "cpp"],
            "summary": summarize(rows, mode), "rows": rows}
