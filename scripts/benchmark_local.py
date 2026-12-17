"""Measure in-process local endpoints with synthetic files and no external calls."""
import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

from fastapi.testclient import TestClient

# Also usable from an archived checkout by changing the current directory.
sys.path.insert(0, str(Path.cwd()))


def sample(client, endpoint):
    measurements = []
    for i in range(33):
        start = time.perf_counter()
        response = client.get(endpoint)
        elapsed = (time.perf_counter() - start) * 1000
        response.raise_for_status()
        if i >= 3:
            measurements.append(elapsed)
    return {"path": endpoint, "bytes": len(response.content),
            "median_ms": round(statistics.median(measurements), 3),
            "p95_ms": round(sorted(measurements)[28], 3)}


def benchmark(compact):
    endpoints = ["/api/bootstrap", "/api/history?problem_id=1", "/api/problems/1"]
    if compact:
        endpoints.extend(["/api/bootstrap?compact=true", "/api/learning"])
    results = []
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        os.environ["AI_TUTOR_EXECUTION_ENABLED"] = "0"
        for name in ("records", "activities"):
            os.environ[f"AI_TUTOR_{name.upper()}_PATH"] = str(base / (name + ".json"))
        from backend.app import create_app
        with TestClient(create_app(), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 40112)) as client:
            for count in (0, 1000):
                events = [dict(kind="submission", language="python", problem_id=1 if i % 4 == 0 else 217,
                               title="练习", timestamp="2026-11-01T12:00:00+08:00", hints_used=[],
                               submission_id=str(i)) for i in range(count)]
                (base / "activities.json").write_text(json.dumps(events), encoding="utf-8")
                for endpoint in endpoints:
                    results.append({"entries": count, **sample(client, endpoint)})
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compact", action="store_true", help="include new endpoints, omit on the old checkout")
    args = parser.parse_args()
    print(json.dumps(benchmark(args.compact), indent=2))
