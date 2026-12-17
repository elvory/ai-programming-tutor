import argparse
import json

from .run import mock_probes, run


def main():
    parser = argparse.ArgumentParser(description="Offline by default. Live mode may incur provider charges.")
    parser.add_argument("--mode", choices=("offline", "rules", "mock", "docker-rules", "live"), default="offline")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--allow-paid", action="store_true", help="explicitly authorize the bounded live run")
    parser.add_argument("--review-form", action="store_true", help="output a blank reviewer packet instead of metrics")
    args = parser.parse_args()
    if args.mode in ("mock", "offline") and (args.allow_paid or args.review_form or args.limit is not None):
        parser.error("options require a single rules, docker-rules or live run")
    try:
        if args.mode == "offline":
            data = [run(), mock_probes()]
        elif args.mode == "mock":
            data = mock_probes()
        else:
            data = run(args.mode, allow_paid=args.allow_paid, limit=args.limit, review=args.review_form)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    reports = data if isinstance(data, list) else [data]
    if any(report.get("summary", {}).get("errors") for report in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
