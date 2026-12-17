"""Build minimal follow-up context without sending private drafts or console output."""
from services.llm_service import DiagnosisError, analyze_code_rules, normalize_diagnosis


def context_for(snapshot, state, evidence):
    context = {}
    if evidence:
        context["execution"] = evidence
    if snapshot.question:
        context["question"] = snapshot.question
        prior = state.get("diagnosis")
        if (prior and state.get("diagnosis_language") == snapshot.language
                and state.get("diagnosis_problem_id") == snapshot.problem_id
                and state.get("diagnosed_code") == snapshot.code):
            context["previous"] = {"error_type": prior["error_type"], "knowledge": prior["knowledge"],
                                   "hint_level": state["hint_level"]}
    return context


def coach(snapshot, problem, context, remote):
    run = context.get("execution")
    if snapshot.mode == "rules":
        raw = analyze_code_rules(snapshot.code, problem, language=snapshot.language, execution=run)
    else:
        raw = remote(snapshot.code, problem, language=snapshot.language, coaching=context)
    result = normalize_diagnosis(raw)
    if (not result or result["source"] != snapshot.mode
            or result["is_mock"] != (snapshot.mode == "rules") or len(result["hints"]) != 3):
        raise DiagnosisError("未获得完整有效的诊断结果。")
    if run:
        result["execution"] = run
        # Evidence is authoritative for the tested cases only. Keep the original
        # provider label separate from the user's grade and flag contradictions.
        if snapshot.mode == "deepseek":
            message = result["error_type"]
            if run["all_passed"] and not any(w in message for w in ("未发现", "未见", "无明显", "风险", "复杂度")):
                result["caution"] = "当前用例均通过。诊断是待验证的假设，请先尝试构造新的反例。"
            elif not run["all_passed"] and any(w in message for w in ("未发现", "未见", "无明显", "正确")):
                result["caution"] = "本次运行未通过全部用例。请以运行记录为准，核对首个出错位置。"
    return result
