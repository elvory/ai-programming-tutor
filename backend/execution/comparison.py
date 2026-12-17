"""Compare bounded JSON values outside the container. Never run a solution here."""
from collections import Counter


def _indices(data, actual):
    if type(actual) is not list or len(actual) != 2:
        return "invalid_index_count"
    if any(type(i) is not int for i in actual):
        return "invalid_index_type"
    if any(i < 0 or i >= len(data["nums"]) for i in actual):
        return "index_out_of_range"
    if actual[0] == actual[1]:
        return "reused_index"
    if sum(data["nums"][i] for i in actual) != data["target"]:
        return "wrong_sum"
    return None


def _rows(value, item_type):
    return type(value) is list and all(
        type(row) is list and all(type(item) is item_type for item in row)
        for row in value)


def _strict_equal(expected, actual):
    if type(actual) is not type(expected):
        return False  # bool is a subclass of int.
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(
            _strict_equal(left, right) for left, right in zip(expected, actual))
    return expected == actual


def mismatch(comparison, data, expected, actual):
    if comparison == "indices":
        return _indices(data, actual)
    if comparison in {"groups", "subsets", "permutations", "intervals"}:
        if not _rows(actual, str if comparison == "groups" else int):
            return "invalid_return_type"
        # Multiplicity matters. Each permutation and each interval is ordered,
        # whereas words within a group and elements within a subset are not.
        def canonical(rows):
            unordered = comparison in {"groups", "subsets"}
            return Counter(tuple(sorted(row) if unordered else row) for row in rows)

        if canonical(expected) != canonical(actual):
            return "wrong_membership" if comparison in {"subsets", "groups"} else "wrong_order_or_membership"
        return None
    if comparison not in {"bool", "int", "integers", "levels", "linked", "tree"}:
        raise ValueError("Unsupported comparison")
    if comparison == "levels" and not _rows(actual, int):
        return "invalid_return_type"
    if comparison in {"integers", "linked", "tree"} and (
            type(actual) is not list or any(type(x) is not int and not (comparison == "tree" and x is None)
                                            for x in actual)):
        return "invalid_return_type"
    if type(actual) is not type(expected):
        return "invalid_return_type"
    return None if _strict_equal(expected, actual) else "wrong_value"
