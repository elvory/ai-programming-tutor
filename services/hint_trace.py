"""Shared validation for the three disclosed tutoring levels, not raw model output."""


def validate_hint_trace(row, *, maximum=3):
    # Older records sometimes have only the current level and no trace.
    if "hints_used" not in row:
        return
    values = row["hints_used"]
    if not isinstance(values, list) or any(type(value) is not int or not 1 <= value <= maximum
                                           for value in values):
        raise ValueError(f"hints_used 必须是 1 到 {maximum} 之间的整数列表。")
    if len(set(values)) != len(values):
        raise ValueError("hints_used 不能重复。")
