import { useEffect, useState } from "react";
import { ArrowRight, CalendarClock, History, Repeat2 } from "lucide-react";
import { api } from "../api";
import { LANGUAGES } from "../languages";
import type { Assessment, Language, LearningProfile, Problem } from "../types";

const assessments: Record<Assessment, string> = {
  independent: "自评独立完成", guided: "借助提示完成", again: "仍需练习",
};

interface Props {
  problems: Problem[];
  refreshKey?: number;
  onRewrite?: (problem: Problem, language: Language) => void;
  onSelect: (problem: Problem, language?: Language) => void;
}

export function LearningPanel({ problems, onSelect, onRewrite, refreshKey }: Props) {
  const [profile, setProfile] = useState<LearningProfile | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api.learning(controller.signal).then((value) => {
      if (!controller.signal.aborted) setProfile(value);
    }).catch((reason) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "复习计划暂不可用。");
    });
    return () => controller.abort();
  }, [reload, refreshKey]);

  if (error) return <div className="inline-error" role="alert">
    {error} <button className="text-button" onClick={() => setReload((v) => v + 1)}>重新读取</button>
  </div>;
  if (!profile) return <p role="status">正在整理复盘与学习记录…</p>;
  const catalog = new Map(problems.map((item) => [item.id, item]));
  const { review_plan: reviews, transfer, signals, local_outcomes: outcomes } = profile;
  const next = transfer ? catalog.get(transfer.problem_id) : null;

  return (
    <section className="personal-plan" aria-label="复盘与学习证据">
      <div className="study-calendar">
        <header>
          <h2><CalendarClock size={18} />复习计划</h2>
          <span>{profile.due_count ? `待复习 ${profile.due_count} 题` : "今天没有到期任务"}</span>
        </header>
        {reviews.length ? (
          <ul className="review-list">
            {(expanded ? reviews : reviews.slice(0, 3)).map((item) => {
              const problem = catalog.get(item.problem_id);
              if (!problem || !LANGUAGES[item.language]) return null;
              return <li key={item.problem_id + item.language}>
                <button onClick={() => onSelect(problem, item.language)}>
                  <time className={item.due ? "is-due" : ""} dateTime={item.due_date}>{item.due_date}
                    <small>{item.due ? "现在复习" : "下次复习"}</small>
                  </time>
                  <span><b>{problem.id}. {problem.title_zh} · {LANGUAGES[item.language].label}</b>
                    <small>{assessments[item.assessment]} · 复盘 {item.review_days} 天
                      {item.conflict && " · 看过提示或仍有未通过用例"}</small>
                  </span>
                  <ArrowRight size={15} />
                </button>
                {onRewrite && <button className="rewrite-link"
                  aria-label={"复写第 " + problem.id + " 题 · " + LANGUAGES[item.language].label}
                  onClick={() => onRewrite(problem, item.language)}>单独复写</button>}
              </li>;
            })}
          </ul>
        ) : <p>在工作台的「复盘」中记录一次自评，这里会给出下次练习日期。</p>}
        {reviews.length > 3 && <button className="text-button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "收起" : `查看全部 ${reviews.length} 项`}</button>}
        <details>
          <summary>复习日期如何安排？</summary>
          <p>按北京时间、题目与语言分开计算。仍需帮助、看过本轮提示或关联运行未通过时，次日再练。自评独立完成且没有上述冲突时，依次间隔 3、7、14、30 天。同日取最后一次自评，提前重复练习不会加速。</p>
        </details>
        {next && transfer && <div className="transfer-card">
          <span><Repeat2 size={15} />迁移练习 · 从 #{transfer.source_id} 出发</span>
          <p>{transfer.reason}。{transfer.question}</p>
          <button className="text-button" onClick={() => onSelect(next, transfer.language)}>
            试试 {next.id}. {next.title_zh} <ArrowRight size={14} />
          </button>
        </div>}
      </div>
      <div className="study-evidence">
        <header>
          <h2><History size={18} />学习证据</h2><span>{profile.sessions} 次会话 · {profile.problems} 题</span>
        </header>
        <p>共复盘 {profile.review_count} 次，其中自评独立完成 {profile.independent_reports} 次。只有主动记录提交的本地测试计入下方结果。</p>
        <div className="hint-totals" aria-label="诊断达到的最高提示等级">
          {(["1", "2", "3"] as const).map((level) =>
            <span key={level}>提示 {level} 级 <b>{profile.hint_levels[level]} 次</b></span>)}
        </div>
        {outcomes.length > 0 && <ul className="study-runs">
          {outcomes.slice(0, 4).map((item) => {
            const problem = catalog.get(item.problem_id);
            if (!problem) return null;
            return <li key={item.problem_id + item.language}>
              <button onClick={() => onSelect(problem, item.language)}>
                <span>#{item.problem_id} {problem.title_zh}</span>
                <small>{item.passes}/{item.attempts} 次通过</small>
                <strong>{item.recovered ? "后续通过" : item.last_passed ? "最近通过" : "待验证"}</strong>
              </button>
            </li>;
          })}
        </ul>}
        {signals.length > 0 && <details className="study-signals" open>
          <summary>值得复查的诊断标签</summary>
          {signals.map((entry, index) => <div key={index}>
            <b>{entry.knowledge} · {entry.count} 次</b>
            <span>{entry.error_type} · {entry.source === "rules" ? "本地规则" : "DeepSeek"}</span>
            <small>最近 {entry.last_date} · {entry.problem_ids.map((pid) => "#" + pid).join(" ")}</small>
          </div>)}
        </details>}
        <p className="coach-fine">{profile.limited && "关联本地测试的题目少于 3 道，样本有限。"}
          诊断标签是待验证的线索。提示按每次诊断看到的最高等级统计，不能证明独立解题能力。</p>
      </div>
    </section>
  );
}
