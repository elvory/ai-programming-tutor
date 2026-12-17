"""Local submission, review and self-reported acceptance events."""

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
from threading import Lock
from uuid import uuid4

from services.hint_trace import validate_hint_trace
from services.json_store import read_list, replace_list, transaction

from services.language_service import LANGUAGES, validate_language


FILE_PATH = Path(__file__).resolve().parents[1] / "data" / "activities.json"
SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")
_SAVE_LOCK = Lock()
ASSESSMENTS = {"again": "仍需练习", "guided": "借助提示完成", "independent": "自评独立完成"}


class EventConflict(ValueError):
    """An idempotency key was reused for a different operation."""


def valid_execution(run):
    """Accept only coherent local counts; do not project arbitrary stored fields."""
    if not isinstance(run, dict) or run.get("scope") not in ("public_examples", "local_tests"):
        return False
    if run.get("status") not in ("SUCCESS", "RUNTIME_ERROR", "COMPILE_ERROR", "TIME_LIMIT_EXCEEDED",
                                  "MEMORY_LIMIT_EXCEEDED", "OUTPUT_LIMIT_EXCEEDED"):
        return False
    if not isinstance(run.get("suite_version"), str) or run.get("official_accepted") is not False:
        return False
    if any(type(run.get(key)) is not int for key in ("total", "passed", "executed")):
        return False
    passed, total, executed = run["passed"], run["total"], run["executed"]
    return (0 <= passed <= executed <= total and 1 <= total <= 100
            and executed == (total if run["status"] == "SUCCESS" else 0)
            and run.get("all_passed") is (passed == total))


def execution_label(run):
    if not valid_execution(run):
        return "未关联"
    label = "本地测试" if run["scope"] == "local_tests" else "公开示例"
    if run["executed"] == 0:
        return f"{label} · 未完成比较（{run['status']}）"
    return f"{label} · 通过 {run['passed']}/{run['total']}"


def _activity_path():
    return Path(os.environ.get("AI_TUTOR_ACTIVITIES_PATH") or FILE_PATH).expanduser()


def load_activities():
    return read_list(_activity_path(), "活动文件")


def _timestamp(value):
    if value is None:
        return datetime.now(SHANGHAI)
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else ""))
        except ValueError as exc:
            raise ValueError("timestamp 必须是带时区的 ISO 时间。") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp 必须是带时区的 ISO 时间。")
    return value.astimezone(SHANGHAI)


def _positive_id(value):
    return type(value) is int and value > 0


def validate_activity(activity):
    """Validate one event without modifying it; optional snapshots must be JSON-safe."""
    if not isinstance(activity, dict):
        raise ValueError("活动必须是字典。")
    kind = activity.get("kind")
    if kind not in ("submission", "accepted", "review"):
        raise ValueError("kind 必须是 submission、review 或 accepted。")
    if kind == "review" and (not isinstance(activity.get("assessment"), str)
                             or activity["assessment"] not in ASSESSMENTS or "language" not in activity):
        raise ValueError("复盘必须包含有效语言和自评结果。")
    if "execution" in activity and not valid_execution(activity["execution"]):
        raise ValueError("运行摘要无效。")
    if not _positive_id(activity.get("problem_id")):
        raise ValueError("problem_id 必须是正整数。")
    if not isinstance(activity.get("title"), str) or not activity["title"].strip():
        raise ValueError("title 必须是非空字符串。")
    if not isinstance(activity.get("timestamp"), str):
        raise ValueError("timestamp 必须是带时区的 ISO 时间。")
    _timestamp(activity["timestamp"])
    identity = "submission_id" if kind == "submission" else "event_id"
    if not isinstance(activity.get(identity), str) or not activity[identity].strip():
        raise ValueError(f"{identity} 必须是非空字符串。")
    if "language" in activity:
        validate_language(activity["language"])
    if "diagnosis" in activity and activity["diagnosis"] is not None and not isinstance(activity["diagnosis"], dict):
        raise ValueError("diagnosis 快照必须是字典。")
    validate_hint_trace(activity)
    try:
        json.dumps(activity, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("活动快照必须是可序列化的 JSON，且不包含 NaN 或 Infinity。") from exc


def _write_activities(activities):
    replace_list(_activity_path(), activities, indent=2)


def _append_event(event):
    validate_activity(event)
    identity = "submission_id" if event["kind"] == "submission" else "event_id"
    with transaction(_activity_path(), _SAVE_LOCK):
        activities = load_activities()
        for old in activities:
            if isinstance(old, dict) and old.get("kind") == event["kind"] and old.get(identity) == event[identity]:
                validate_activity(old)
                if old["problem_id"] != event["problem_id"]:
                    raise EventConflict("同一活动 ID 不能用于不同题目。")
                # A retry of a pre-language event must preserve its unknown
                # language rather than rewriting or rejecting old data.
                if "language" in old and old["language"] != event.get("language"):
                    raise EventConflict("同一活动 ID 不能用于不同语言。")
                if event["kind"] == "review" and event["assessment"] != old["assessment"]:
                    raise EventConflict("同一复盘 ID 不能用于不同自评。")
                return old
        activities.append(event)
        _write_activities(activities)
    return event


def record_submission(problem_id, title, *, submission_id=None, timestamp=None,
                      diagnosis=None, hints_used=None, language="python", execution=None, session_id=None):
    event = {"kind": "submission", "problem_id": problem_id, "title": title,
             "timestamp": _timestamp(timestamp).isoformat(),
             "submission_id": uuid4().hex if submission_id is None else submission_id,
             "language": validate_language(language)}
    if session_id is not None:
        event["session_id"] = session_id
    if diagnosis is not None:
        event["diagnosis"] = diagnosis
    if hints_used is not None:
        event["hints_used"] = hints_used
    if execution is not None:
        event["execution"] = execution
    return _append_event(event)


def record_review(problem_id, title, *, assessment, event_id, language="python", timestamp=None,
                  hints_used=None, execution=None, session_id=None):
    """Self-assessment is not a submission or a verified solution."""
    event = {"kind": "review", "problem_id": problem_id, "title": title,
             "timestamp": _timestamp(timestamp).isoformat(),
             "event_id": event_id, "language": validate_language(language),
             "assessment": assessment, "hints_used": [] if hints_used is None else hints_used}
    if execution is not None:
        event["execution"] = execution
    if session_id is not None:
        event["session_id"] = session_id
    return _append_event(event)


def mark_accepted(problem_id, title, *, event_id=None, timestamp=None, language="python"):
    """Record a user-reported LeetCode acceptance; this is not a submission."""
    return _append_event({"kind": "accepted", "problem_id": problem_id, "title": title,
                          "timestamp": _timestamp(timestamp).isoformat(),
                          "event_id": uuid4().hex if event_id is None else event_id,
                          "language": validate_language(language)})


def _today(value):
    if value is None:
        return datetime.now(SHANGHAI).date()
    if isinstance(value, datetime):
        return _timestamp(value).date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError("today 必须是日期或带时区时间。")


def _valid_events(activities, today):
    """Ignore malformed/future events and repeated event identities in views only."""
    seen = set()
    for activity in activities:
        try:
            validate_activity(activity)
            event_date = _timestamp(activity["timestamp"]).date()
        except (ValueError, OverflowError):
            continue
        if event_date > today:
            continue
        identity = (activity["kind"], activity.get("submission_id") if activity["kind"] == "submission"
                    else activity.get("event_id"))
        if identity in seen:
            continue
        seen.add(identity)
        yield activity, event_date


def summarize_activity(activities, problems, today=None):
    """Summarize submissions, user-reported completions, and submission-day streaks."""
    today = _today(today)
    counts = {}
    known = {p["id"] for p in problems if isinstance(p, dict) and _positive_id(p.get("id"))}
    completed = set()
    completed_by_language = {language: set() for language in LANGUAGES}
    for activity, event_date in _valid_events(activities, today):
        if activity["kind"] == "submission":
            day = event_date.isoformat()
            counts[day] = counts.get(day, 0) + 1
        elif activity["kind"] == "accepted" and (not known or activity["problem_id"] in known):
            completed.add(activity["problem_id"])
            if activity.get("language") in completed_by_language:
                completed_by_language[activity["language"]].add(activity["problem_id"])
    current = today if today.isoformat() in counts else today - timedelta(days=1)
    streak = 0
    while current.isoformat() in counts:
        streak += 1
        current -= timedelta(days=1)
    stages = {}
    for problem in problems:
        if not isinstance(problem, dict):
            continue
        problem_id, stage = problem.get("id"), problem.get("stage")
        if _positive_id(problem_id) and type(stage) is int and 1 <= stage <= 8:
            stages.setdefault(stage, set()).add(problem_id)
    recommended = 1
    if counts or completed:
        recommended = next((stage for stage in sorted(stages)
                            if not stages[stage].issubset(completed)), 8 if stages else 1)
    return {"total_submissions": sum(counts.values()), "completed_problems": len(completed),
            "streak_days": streak, "recommended_stage": recommended,
            "completed_ids": completed, "counts_by_day": dict(sorted(counts.items())),
            "completed_by_language": {language: sorted(ids) for language, ids in completed_by_language.items()}}


def build_heatmap(activities, today=None, days=365, *, summary=None):
    """Return an inclusive date window; levels are 0, 1, 2, 3, and 4+ submissions."""
    if type(days) is not int or days <= 0:
        raise ValueError("days 必须是正整数。")
    today = _today(today)
    counts = (summary if summary is not None else summarize_activity(activities, [], today))["counts_by_day"]
    first = today - timedelta(days=days - 1)
    result = []
    for offset in range(days):
        day = (first + timedelta(days=offset)).isoformat()
        count = counts.get(day, 0)
        result.append({"date": day, "count": count, "level": min(count, 4)})
    return result


def problem_status(activities, problem_id, today=None):
    """Status from valid past/present events, independent of diagnosis records."""
    if not _positive_id(problem_id):
        raise ValueError("problem_id 必须是正整数。")
    count, accepted, latest = 0, False, None
    for activity, _ in _valid_events(activities, _today(today)):
        if activity["problem_id"] != problem_id:
            continue
        if activity["kind"] == "accepted":
            accepted = True
        elif activity["kind"] == "submission":
            count += 1
            timestamp = _timestamp(activity["timestamp"])
            if latest is None or timestamp > latest:
                latest = timestamp
    return {"problem_id": problem_id, "accepted": accepted, "submission_count": count,
            "last_submission_at": latest.isoformat() if latest is not None else None}
