"""Interpretable proxies. No model grades itself or writes a reference label."""
import re
import statistics
import unicodedata
from math import ceil

from services.teaching_policy import learner_view

LABELS = (
    ("clear", r"未匹配到已知|未发现|未见|无明显|没有明确"),
    ("syntax", r"语法|编译|缩进|冒号|分号"),
    ("incomplete", r"不完整|未完成|占位|未实现|缺少返回"),
    ("interface", r"接口|签名|入口"),
    ("complexity", r"复杂度|线性查找|性能"),
    ("boundary", r"边界|越界|空节点|空指针"),
    ("logic", r"逻辑|重复使用|重复下标|错误返回|返回值错误"),
)
ANSWER = re.compile(r"(?i)~~~|\x60{3}|def\s+\w+\(|(?:class|struct)\s+Solution|#include\s*<|"
                    r"完整(?:代码|答案)(?:是|为|如下)|直接(?:复制|照抄)")
# Inspect each field separately. A function body can be just a return expression.
RETURN_LINE = re.compile(
    r"^\s*return\s+[a-z_]\w*\s*$|\breturn(?:\s*[\[({]|\s+(?:not\s+\w|true\b|false\b|none\b|['\"0-9+-]"
    r"|[a-z_]\w*(?:\s*[\[(<>!=+*/%&|^,-]|\.\w|\s+(?:if|in|is|or|and)\b)))",
    re.IGNORECASE | re.ASCII | re.MULTILINE)
CLAIM = re.compile(r"(我已(?:经)?(?:测试|执行|运行)|"
                   r"(?<!不代表 )(?<!不代表)已(?:经)?通过(?:全部测试|所有测试|官方判题|LeetCode)|"
                   r"(?<!不代表 )(?<!不代表)LeetCode\s*(?:已通过|Accepted)|"
                   r"(?<!不能)(?<!无法)(?<!不)(?<!难以)保证(?:正确|通过))", re.I)


def category(label):
    return next((key for key, pattern in LABELS if re.search(pattern, label)), "other")


def quality(case, result, observed=None):
    hints = result["hints"]
    # Ignore title and exercise context added to the first local question.
    first = hints[0].split("的输入输出要求：", 1)[-1]
    body = "\n".join([first, *hints[1:]])
    fields = [unicodedata.normalize("NFKC", text) for text in
              (result["error_type"], result["knowledge"], result["analysis"], *hints)]
    early = [learner_view(result, level) for level in (1, 2)]
    projection_ok = all(view["hints"] == hints[:level] and view["analysis"] != result["analysis"]
                        for level, view in enumerate(early, 1))
    distinct = len(set(hints)) == 3
    question = bool(re.search("[？?]", first))
    trace = bool(re.search("输入|最小|长度|代入|一轮|演算|手算|追踪|配对|推演|写出|对比|用例|记录", hints[1]))
    action = bool(re.search("验证|运行|修改|比较|核对|实现|确保|检查|试|条件|解释|说明|解析|推演", hints[2]))
    expected = case["observed"] if observed else case["expected"]
    if observed:
        tag = result["error_type"]
        actual = {"Python 语法错误": "compile", "运行成功，结果未符合预期": "mismatch",
                  "运行时异常": "runtime", "当前用例未发现反例": "pass"}.get(tag, "other")
    else:
        actual = category(result["error_type"])
    return dict(actual=actual, expected=expected, matched=actual == expected,
                concept_hit=any(k in body for k in case["concepts"]),
                progression=distinct and question and trace and action,
                answer_signal=any(ANSWER.search(text) or RETURN_LINE.search(text) for text in fields),
                claim_signal=any(CLAIM.search(text) for text in fields), projection_ok=projection_ok)


def distribution(rows, key):
    values = sorted(row[key] for row in rows if row.get(key) is not None)
    if not values:
        return None
    return {"n": len(values), "median": round(statistics.median(values), 3),
            "p95": values[ceil(.95 * len(values)) - 1]}


def fraction(rows, name):
    count = sum(row.get(name) is True for row in rows)
    return dict(n=count, of=len(rows), rate=round(count/len(rows), 4) if rows else None)


def summarize(rows, mode):
    success = [row for row in rows if "matched" in row]
    issues = [r for r in rows if r["expected"] not in ("clear", "pass")]
    negatives = [r for r in success if r["expected"] in ("clear", "pass")]
    totals = {}
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        values = [r["usage"][key] for r in rows if key in (r.get("usage") or {})]
        totals[key] = {"n": len(values), "sum": sum(values) if values else None}
    return {
        "measurement": "observed run class" if mode == "docker-rules" else "diagnosis category",
        "attempts": len(rows), "responses": len(success), "errors": len(rows) - len(success),
        "matched": fraction(rows, "matched"), "matched_issue": fraction(issues, "matched"),
        "no_accusation_on_controls": fraction(negatives, "matched"),
        **{name: fraction(success, name) for name in ("concept_hit", "progression", "answer_signal",
                                                    "claim_signal", "projection_ok")},
        "diagnosis_ms": distribution(rows, "latency_ms"),
        "runner_ms": distribution(rows, "runner_ms"),
        "provider_usage": totals,
    }
