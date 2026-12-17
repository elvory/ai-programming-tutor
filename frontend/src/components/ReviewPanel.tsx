import { useState } from "react";
import { ArrowRight, BookOpenCheck, Check } from "lucide-react";
import type { Assessment, Problem } from "../types";

const choices: [Assessment, string][] = [
  ["again", "仍需练习"], ["guided", "借助提示完成"], ["independent", "自评独立完成"],
];

export function ReviewPanel({ problem, busy, conflict, onReview, onPlan }: {
  problem: Problem;
  busy?: boolean;
  conflict: boolean;
  onReview: (assessment: Assessment) => Promise<boolean>;
  onPlan?: () => void;
}) {
  const [assessment, setAssessment] = useState<Assessment | null>(null);
  const [saved, setSaved] = useState(false);
  return (
    <div className="review-content">
      <div className="knowledge-heading">
        <BookOpenCheck size={21} />
        <h3>合上提示，重新讲一遍</h3>
      </div>
      <div className="tag-list knowledge-tags">
        {problem.tags.map((tag) => <span key={tag}>{tag}</span>)}
      </div>
      <ol className="recall-steps">
        <li>用一句话说明每一步要保留的信息。</li>
        <li>构造一个与示例不同的输入，预测你的代码会返回什么。</li>
        <li>说明最坏情况下的时间和额外空间开销。</li>
      </ol>
      <fieldset className="assessment">
        <legend>这次能独立完成吗？</legend>
        {choices.map(([key, label]) => (
          <label key={key}>
            <input type="radio" name="assessment" value={key} checked={assessment === key}
              disabled={busy} onChange={() => { setAssessment(key); setSaved(false); }} />
            {label}
          </label>
        ))}
      </fieldset>
      {conflict && assessment === "independent" &&
        <p className="inline-warning">这份草稿看过提示，或关联的运行尚未通过。保留你的自评，明天再试一次。</p>}
      <p className="coach-fine">按题目和语言安排复习。自评只影响复习日期，不计为提交或官方通过。</p>
      <button className="primary-button save-review" disabled={!assessment || busy || saved}
        onClick={async () => { if (assessment && await onReview(assessment)) setSaved(true); }}>
        {saved && <Check size={14} />}{saved ? "复盘已保存" : busy ? "正在保存…" : "保存复盘"}
      </button>
      {onPlan && <button className="text-button go-plan" onClick={onPlan}>
        查看复习计划 <ArrowRight size={14} />
      </button>}
    </div>
  );
}
