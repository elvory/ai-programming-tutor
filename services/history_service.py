"""Read-only presentation of new and legacy learning history."""

from services.activity_service import ASSESSMENTS, execution_label, summarize_activity, validate_activity
from services.record_service import validate_record
from services.language_service import LANGUAGES


def display_value(record, field):
    """区分缺字段和空值，保留 0、False 等历史原值。"""
    if field not in record:
        return "未记录"
    value = record[field]
    if value is None:
        return "空值（null）"
    if isinstance(value, str):
        if value == "":
            return '空字符串（""）'
        if not value.strip():
            return f"空白字符串（{value!r}）"
    return str(value)


def _first_value(record, *fields):
    for field in fields:
        if field in record:
            return display_value(record, field)
    return "未记录"


def _problem_id(record):
    for field in ("leetcode_id", "problem_id"):
        value = record.get(field)
        if type(value) is int and value > 0:
            return value
        if isinstance(value, str) and value.isdecimal():
            try:
                parsed = int(value)
            except ValueError:
                continue
            if parsed > 0:
                return parsed
    return None


def _hint_usage(record):
    if "hints_used" not in record:
        return "未记录"
    hints = record["hints_used"]
    if not isinstance(hints, list) or any(type(level) is not int or level not in (1, 2, 3)
                                          for level in hints):
        return "记录异常：" + display_value(record, "hints_used")
    return "Hint " + "、".join(str(level) for level in sorted(set(hints))) if hints else "未使用"


def _completion(record, accepted, completed_by_language=None):
    problem_id = _problem_id(record)
    if problem_id is None:
        return "未记录题号"
    language = record.get("language")
    if isinstance(language, str) and language in LANGUAGES:
        known = (completed_by_language or {}).get(language, [])
        if problem_id in known:
            return "用户自报本语言已通过（非官方同步）"
        return "题目已通过，当前语言未确认" if problem_id in accepted else "未确认通过"
    return "用户自报已通过（非官方同步）" if problem_id in accepted else "未确认通过"


def _language_label(record):
    language = record.get("language")
    if isinstance(language, str) and language in LANGUAGES:
        return LANGUAGES[language]["label"]
    return display_value(record, "language")


def _diagnosis_metadata(diagnosis):
    """Display explicit provenance only; do not guess the source of old records."""
    source, model = "未记录", "未记录"
    if isinstance(diagnosis, dict):
        if diagnosis.get("source") == "deepseek":
            source = "DeepSeek"
        elif diagnosis.get("source") == "rules" or diagnosis.get("is_mock") is True:
            source = "本地规则 / Mock"
        requested_model = diagnosis.get("model")
        if isinstance(requested_model, str) and requested_model.strip():
            model = requested_model
    return {"诊断来源": source, "请求模型": model}


def build_history_rows(records, activities, *, problem_id=None, summary=None):
    """保留每条历史及原始索引，不修复、丢弃或修改源记录。"""
    fields = {
        "question": "题目", "error_type": "错误类型",
        "knowledge": "知识点", "hint_level": "Hint 等级",
    }
    rows = []
    if summary is None:
        summary = summarize_activity(activities, [])
    accepted = summary["completed_ids"]
    for index, record in enumerate(records):
        if problem_id is not None and (not isinstance(record, dict) or _problem_id(record) != problem_id):
            continue
        status, issue = "完整", ""
        try:
            validate_record(record)
        except ValueError as exc:
            status = "记录异常"
            issue = str(exc)
            if isinstance(record, dict) and any(field not in record for field in fields):
                status = "记录不完整"
            if not isinstance(record, dict):
                issue += f"；实际类型：{type(record).__name__}；原始值：{record!r}"
        row = {"原始索引": str(index), "状态": status, "异常说明": issue}
        row.update({
            label: display_value(record, field) if isinstance(record, dict) else "不适用"
            for field, label in fields.items()
        })
        if isinstance(record, dict):
            row.update(_diagnosis_metadata(record))
            row.update({
                "LeetCode 题号": _first_value(record, "leetcode_id", "problem_id"),
                "题目名称": _first_value(record, "title", "problem_title"),
                "提交日期": _first_value(record, "created_at", "timestamp"),
                "Hint 使用情况": _hint_usage(record),
                "本地完成状态": _completion(record, accepted, summary["completed_by_language"]),
                "语言": _language_label(record),
                "运行依据": execution_label(record.get("execution")),
            })
        else:
            row.update({field: "不适用" for field in (
                "LeetCode 题号", "题目名称", "提交日期", "Hint 使用情况", "本地完成状态", "诊断来源", "请求模型", "语言")})
        rows.append(row)
    return rows


def build_activity_rows(activities, *, problem_id=None, summary=None):
    """本地活动与AI诊断独立展示；所有异常项仍有对应表格行。"""
    if summary is None:
        summary = summarize_activity(activities, [])
    accepted = summary["completed_ids"]
    rows = []
    for index, activity in enumerate(activities):
        if problem_id is not None and (not isinstance(activity, dict) or _problem_id(activity) != problem_id):
            continue
        row = {"原始索引": str(index), "状态": "完整", "异常说明": ""}
        try:
            validate_activity(activity)
        except (ValueError, TypeError, OverflowError) as exc:
            row["状态"] = "记录异常"
            row["异常说明"] = str(exc)
            if not isinstance(activity, dict):
                row["异常说明"] += f"；实际类型：{type(activity).__name__}；原始值：{activity!r}"
        if isinstance(activity, dict):
            kind = activity.get("kind")
            kind_label = ("本地刷题提交" if kind == "submission" else
                          "用户自报 LeetCode 通过" if kind == "accepted" else
                          "复盘 · " + ASSESSMENTS.get(str(activity.get("assessment")), "未知") if kind == "review" else
                          display_value(activity, "kind"))
            row.update({
                "LeetCode 题号": _first_value(activity, "problem_id", "leetcode_id"),
                "题目名称": _first_value(activity, "title", "problem_title"),
                "活动类型": kind_label,
                "提交日期": _first_value(activity, "timestamp", "created_at"),
                "Hint 使用情况": _hint_usage(activity),
                "本地完成状态": _completion(activity, accepted, summary["completed_by_language"]),
                "语言": _language_label(activity),
                "运行依据": execution_label(activity.get("execution")),
            })
            diagnosis = activity.get("diagnosis")
            row.update(_diagnosis_metadata(diagnosis))
            row["错误类型"] = display_value(diagnosis, "error_type") if isinstance(diagnosis, dict) else "未记录"
        else:
            row.update({field: "不适用" for field in (
                "LeetCode 题号", "题目名称", "活动类型", "提交日期", "Hint 使用情况", "本地完成状态", "错误类型", "诊断来源", "请求模型", "语言")})
        rows.append(row)
    return rows
