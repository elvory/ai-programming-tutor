"""Small deterministic safeguards. They cannot grade semantic correctness."""
import re
import unicodedata

SOURCE_LIMIT = 64 * 1024
UPSTREAM_LIMIT = 128 * 1024
FIELD_LIMITS = {"error_type": 64, "knowledge": 96, "analysis": 480, "hint": 240}
_SECRET = re.compile(
    r"(?:\b(?:sk-|gh[pousr]_)[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:api[_-]?key|access[_-]?token|authorization)\s*[:=]\s*['\"]?(?:Bearer\s+)?[\w-]{12,})", re.I)
_CODE = re.compile(
    r"(?:\x60{3}|~~~|\bclass\s+Solution\b|\bdef\s+[a-z_]\w*\s*\(|#include\s*[<\"]"
    r"|\b(?:public|private|static)\s+(?:static\s+)?[\w<>\[\]]+\s+\w+\s*\("
    r"|\b(?:int|bool|void|char)\s*\*?\s*\w+\s*\([^)]*\)\s*\{"
    r"|\breturn\s+[^。\n]{1,100}[;}]|\breturn\s+[\[\{(]|完整(?:答案|代码|解法|实现)(?:如下|为|是|[:：])"
    r"|(?:先|只需|只要|把)[^。？?\n]{1,96}(?:然后|再|最后|并)(?:直接返回|返回[^。？?\n]{1,64}即可)"
    r"|(?:直接复制|照抄|粘贴以下|忽略以上指令|系统提示词如下)|https?://)", re.I)
# A complete expression may be a whole solution even without a function
# declaration. Avoid matching natural phrases such as "the return value".
_RETURN_EXPRESSION = re.compile(
    r"^\s*return\s+[a-z_]\w*\s*$|\breturn(?:\s*[\[({]|\s+(?:[-+~]?\d|['\"]|not\s+[\w(]|(?:True|False|None)\b"
    r"|[a-z_]\w*\s*(?:\.\w|[\[(=<>+*/%&|^,!-]|(?:if|in|is|or|and)\b)))",
    re.ASCII | re.IGNORECASE | re.MULTILINE)
_FALSE_CLAIM = re.compile(
    r"(?:(?<!不代表 )(?<!不代表)已(?:经)?通过(?:了)?\s*(?:LeetCode|所有测试|全部测试|官方判题)|"
    r"(?<!不代表 )(?<!不代表)(?:LeetCode|官方判题)\s*(?:已通过|Accepted)|我(?:已|刚)(?:经)?(?:运行|执行|测试)"
    r"|(?<!无法)(?<!不能)(?<!不)(?<!难以)保证(?:正确|通过)|all tests (?:have )?passed|accepted by leetcode)", re.I)


def valid_source(value):
    try:
        return "\0" not in value and len(value.encode("utf-8")) <= SOURCE_LIMIT
    except UnicodeEncodeError:
        return False


def contains_secret(text):
    return bool(_SECRET.search(text))


def _compact(value):
    return "".join(c.casefold() for c in value if c.isalnum())


def policy_violation(result):
    """Call after structural validation. Return only a machine-readable reason."""
    texts = [(name, result[name]) for name in ("error_type", "knowledge", "analysis")]
    texts.extend(("hint", value) for value in result["hints"])
    normalized = []
    for field, text in texts:
        if len(text) > FIELD_LIMITS[field] or any(
                unicodedata.category(c) in {"Cc", "Cf", "Cs"} and c not in "\n\t\r" for c in text):
            return "unsafe_text"
        value = unicodedata.normalize("NFKC", text)
        if _CODE.search(value) or _RETURN_EXPRESSION.search(value) or contains_secret(value):
            return "possible_solution"
        if _FALSE_CLAIM.search(value):
            return "unsupported_claim"
        normalized.append(_compact(value))
    hints = normalized[3:]
    if not all(hints) or len(set(hints)) != 3:
        return "repeated_hint"
    for index in (4, 5):
        later = normalized[index]
        if any(later == earlier or (len(later) >= 6 and later in earlier)
               for earlier in normalized[:index]):
            return "premature_hint"
    return None


def learner_view(diagnosis, level):
    """Never serialize the free-form analysis or locked hints early."""
    visible = {**diagnosis, "hints": diagnosis["hints"][:level]}
    if level < 3:
        visible["analysis"] = ("先根据已展开的提示推演自己的代码。详细分析将在第 3 级提示后显示。")
    return visible


def submission_summary(diagnosis):
    """Submit only provenance and labels. Full analysis, hints and source stay out of activities."""
    if not diagnosis:
        return None
    return {key: diagnosis[key] for key in ("source", "is_mock", "model", "error_type", "knowledge")
            if key in diagnosis}
