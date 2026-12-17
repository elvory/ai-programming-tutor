"""Explainable, read-only projections from dated local events, never a skill score."""
from collections import Counter, defaultdict
from datetime import timedelta

from services.activity_service import _timestamp, _today, _valid_events
from services.language_service import LANGUAGES
from services.record_service import validate_record

# Transparent practice intervals, not an estimate of retention probability.
INTERVALS = (1, 3, 7, 14, 30)


def _schedule(items, today):
    """Latest response per Shanghai day. Early repeats cannot accelerate the interval."""
    by_day = {}
    for event in items:
        time = _timestamp(event["timestamp"])
        if time.date() not in by_day or time >= by_day[time.date()][0]:
            by_day[time.date()] = time, event
    stage, due = 0, None
    for day, (_, event) in sorted(by_day.items()):
        assessment = event["assessment"]
        conflict = assessment == "independent" and (
            bool(event.get("hints_used")) or event.get("execution", {}).get("all_passed") is False)
        if assessment != "independent" or conflict:
            stage = 0
            due = day + timedelta(days=1)
        elif due is None or day >= due:
            stage = min(stage + 1, len(INTERVALS) - 1)
            due = day + timedelta(days=INTERVALS[stage])
    return {"problem_id": event["problem_id"], "language": event["language"],
            "assessment": assessment, "conflict": conflict, "review_days": len(by_day),
            "last_date": day.isoformat(), "due_date": due.isoformat(),
            "interval": INTERVALS[stage], "due": due <= today}


def _transfer(catalog, recent, completed, practiced):
    if not recent:
        return None
    source, language = recent
    parent = catalog[source]
    options = []
    for pid, target in catalog.items():
        if pid == source or pid in completed:
            continue
        common = [tag for tag in parent["tags"] if tag in target["tags"]]
        same_stage = parent["stage"] == target["stage"]
        if common or same_stage:
            options.append(((not common, pid in practiced, -len(common), not same_stage,
                             abs(parent["stage"] - target["stage"])), target, common))
    if not options:
        return None
    _, target, common = min(options, key=lambda option: option[0])
    available = target.get("templates", {})
    selected = language if available.get(language) else "python"
    return {"problem_id": target["id"], "source_id": source, "language": selected,
            "reason": "共同知识点 · " + "、".join(common) if common else f"同属第 {parent['stage']} 阶段",
            "question": "先不看提示。这两道题能共用什么条件？哪一步必须改变？"}


def _dated_records(records, catalog, today):
    """Legacy records without traceable dates/identity stay in history only."""
    seen = set()
    for record in records:
        try:
            validate_record(record)
            key = record.get("record_id")
            pid = record.get("leetcode_id")
            language = record.get("language")
            if (not isinstance(key, str) or not key.strip() or key in seen
                    or type(pid) is not int or pid not in catalog
                    or not isinstance(language, str) or language not in LANGUAGES
                    or record["hint_level"] > 3 or not isinstance(record.get("created_at"), str)):
                continue
            at = _timestamp(record["created_at"])
            if at.date() <= today:
                seen.add(key)
                yield at, record
        except (TypeError, ValueError, OverflowError, RecursionError):
            continue


def _signals(dated):
    """Labels are hypotheses. Keep provenance and supporting problem IDs."""
    buckets = {}
    for at, record in dated:
        label = record["error_type"].strip()
        if any(word in label for word in ("未匹配", "未发现", "未见", "无明显", "暂无法", "未提供", "未知")):
            continue
        source = record.get("source")
        if source not in ("rules", "deepseek"):
            continue
        k = (label[:64], record["knowledge"].strip()[:96], source)
        bucket = buckets.setdefault(k, {"error_type": k[0], "knowledge": k[1], "source": source,
                                        "count": 0, "problem_ids": set(), "last_date": ""})
        bucket["problem_ids"].add(record["leetcode_id"])
        bucket["count"] += 1
        bucket["last_date"] = max(bucket["last_date"], at.date().isoformat())
    ranked = sorted(buckets.values(), key=lambda b: (b["count"], b["last_date"]), reverse=True)
    return [dict(bucket, problem_ids=sorted(bucket["problem_ids"])) for bucket in ranked[:6]]


def build_learning_profile(activities, records, problems, today=None):
    today = _today(today)
    catalog = {p["id"]: p for p in problems}
    dated = list(_dated_records(records, catalog, today))
    levels = Counter(row["hint_level"] for _, row in dated)
    latest = [(at, row["leetcode_id"], row["language"]) for at, row in dated]
    completed, sessions = set(), set()
    reviews = defaultdict(list)
    observations = defaultdict(list)
    used = [row for _, row in dated]
    for event, _ in _valid_events(activities, today):
        pid = event["problem_id"]
        if pid not in catalog:
            continue
        if event["kind"] == "accepted":
            completed.add(pid)
            continue
        language = event.get("language")
        if not language:
            continue
        at = _timestamp(event["timestamp"])
        latest.append((at, pid, language))
        used.append(event)
        if event["kind"] == "review":
            reviews[(pid, language)].append(event)
        elif event.get("execution", {}).get("scope") == "local_tests":
            observations[(pid, language)].append((at, event["execution"]["all_passed"]))
    for row in used:
        session = row.get("session_id")
        if isinstance(session, str) and session:
            sessions.add(session)
    plan = sorted((_schedule(events, today) for events in reviews.values()),
                  key=lambda r: (r["due_date"], r["problem_id"], r["language"]))
    outcomes = []
    for (pid, language), runs in observations.items():
        runs.sort(key=lambda pair: pair[0])
        successes = sum(ok for _, ok in runs)
        outcomes.append({"problem_id": pid, "language": language, "attempts": len(runs),
                         "passes": successes, "last_passed": runs[-1][1],
                         "recovered": runs[-1][1] and successes < len(runs),
                         "last_date": runs[-1][0].date().isoformat()})
    outcomes.sort(key=lambda row: row["last_date"], reverse=True)
    known = {pid for _, pid, _ in latest}
    recent = max(latest, key=lambda item: item[0])[1:] if latest else None
    # The threshold describes sample size only, never a confidence score.
    return {"as_of": today.isoformat(), "sessions": len(sessions), "problems": len(known),
            "limited": len({item["problem_id"] for item in outcomes}) < 3,
            "diagnoses": len(dated), "hint_levels": {str(i): levels[i] for i in (1, 2, 3)},
            "signals": _signals(dated), "local_outcomes": outcomes,
            "review_count": sum(map(len, reviews.values())),
            "independent_reports": sum(e["assessment"] == "independent" for events in reviews.values() for e in events),
            "due_count": sum(r["due"] for r in plan), "review_plan": plan,
            "transfer": _transfer(catalog, recent, completed, known)}
