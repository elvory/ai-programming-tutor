import json
import os
from pathlib import Path
from threading import Lock

from services.hint_trace import validate_hint_trace
from services.json_store import read_list, replace_list, transaction

FILE_PATH = Path(__file__).resolve().parents[1] / "data" / "records.json"
_SAVE_LOCK = Lock()


def _record_path():
    """Resolve at call time so deployments and tests can isolate their data."""
    return Path(os.environ.get("AI_TUTOR_RECORDS_PATH") or FILE_PATH).expanduser()


def load_records():
    return read_list(_record_path(), "学习记录")


def validate_record(record):
    """只校验本次新增的记录，不修改或校验已有历史列表。"""
    if not isinstance(record, dict):
        raise ValueError(f"新增学习记录必须是字典，实际类型为 {type(record).__name__}。")

    text_fields = ("question", "error_type", "knowledge")
    missing = [field for field in (*text_fields, "hint_level") if field not in record]
    errors = ["缺少必填字段：" + "、".join(missing)] if missing else []
    for field in text_fields:
        if field not in record:
            continue
        value = record[field]
        if value is None:
            errors.append(f"{field} 为空值（null）")
        elif not isinstance(value, str):
            errors.append(f"{field} 必须是字符串，实际类型为 {type(value).__name__}")
        elif not value.strip():
            errors.append(f"{field} 不能为空字符串或纯空白")

    if "hint_level" in record:
        level = record["hint_level"]
        if level is None:
            errors.append("hint_level 为空值（null），必须是正整数")
        elif type(level) is not int or level <= 0:
            errors.append(f"hint_level 必须是正整数，实际类型为 {type(level).__name__}，值为 {level!r}")
        elif level > 3:
            errors.append("hint_level 超出三级提示范围。")
        else:
            validate_hint_trace(record, maximum=level)
    if errors:
        raise ValueError("；".join(errors))
    try:
        json.dumps(record, ensure_ascii=False, allow_nan=False)
    except ValueError:
        raise ValueError("学习记录必须是标准 JSON，不能包含 NaN 或 Infinity。") from None


def save_record(record):
    validate_record(record)
    with transaction(_record_path(), _SAVE_LOCK):
        _save_record(record)


def _save_record(record):
    records = load_records()
    records.append(record)
    _write_records(records)


def update_record(record_id, updates):
    """Update one identified record, preserving unrelated and legacy entries.

    Return False when the ID is absent. Ambiguous IDs or invalid updates raise
    ValueError before writing; a record's identity cannot be changed.
    """
    if not isinstance(record_id, str) or not record_id.strip():
        raise ValueError("record_id 必须是非空字符串。")
    if not isinstance(updates, dict):
        raise ValueError("更新内容必须是字典。")
    if "record_id" in updates and updates["record_id"] != record_id:
        raise ValueError("不能修改 record_id。")
    with transaction(_record_path(), _SAVE_LOCK):
        records = load_records()
        matches = [index for index, record in enumerate(records)
                   if isinstance(record, dict) and record.get("record_id") == record_id]
        if not matches:
            return False
        if len(matches) > 1:
            raise ValueError("存在重复 record_id，不能确定要更新的记录。")
        index = matches[0]
        updated = {**records[index], **updates}
        validate_record(updated)
        records[index] = updated
        _write_records(records)
        return True


def _write_records(records):
    replace_list(_record_path(), records, indent=4)
