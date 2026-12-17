import { useEffect, useRef, useState } from "react";
import {
  ArrowDown, ArrowRight, BookOpen, BookOpenCheck, Check, CircleHelp, Cpu, Lightbulb,
  LoaderCircle, LockKeyhole, PanelRightClose, ScanLine, Send, Sparkles,
} from "lucide-react";
import type { ExecutionResult } from "../executionTypes";
import type { Assessment, DiagnosisMode, DiagnosisResult, Language, Problem } from "../types";
import { ReviewPanel } from "./ReviewPanel";

interface Props {
  problem: Problem;
  language?: Language;
  revision?: number;
  result: DiagnosisResult | null;
  loading: boolean;
  hintLoading: boolean;
  error: string;
  simulated?: boolean;
  activeRun?: ExecutionResult | null;
  linkRun?: boolean;
  reviewBusy?: boolean;
  seenHelp?: boolean;
  initialThought?: string;
  onThought?: (text: string) => void;
  onReview?: (assessment: Assessment) => Promise<boolean>;
  onPlan?: () => void;
  onLink?: (active: boolean) => void;
  onDiagnose: (mode: DiagnosisMode, question?: string) => void;
  onHint: () => void;
  onCollapse: () => void;
}

const prompts = [
  "处理一个元素之前，你需要知道哪些已经出现的信息？",
  "移动边界时，哪些信息必须保留？",
  "每一步之后，哪些候选仍然值得考虑？",
  "修改链接之前，哪些节点之后还要访问？",
  "当前节点需要从子树得到什么？",
  "一个状态什么时候应该继续探索，什么时候可以停下？",
  "当前选择会怎样影响后面的可行选择？",
  "能否用更小的输入解释当前结果？",
];
const tabs = [
  ["hints", Lightbulb, "AI 提示"],
  ["diagnosis", ScanLine, "代码诊断"],
  ["review", BookOpenCheck, "复盘"],
] as const;

export function AssistantPanel({
  problem, result, loading, hintLoading, error, onDiagnose, onHint, onCollapse,
  initialThought = "", onThought,
  language = "python", revision, simulated, activeRun, linkRun, seenHelp, reviewBusy, onReview, onPlan, onLink,
}: Props) {
  const [tab, setTab] = useState("hints");
  const [thought, setThought] = useState(initialThought);
  const [question, setQuestion] = useState("");
  const content = useRef<HTMLDivElement>(null);
  const currentCard = useRef<HTMLElement>(null);
  const diagnosis = result?.diagnosis;
  const observed = diagnosis?.execution;
  const canCheck = language === "python";
  const provider = simulated ? "DeepSeek 模拟响应" : "DeepSeek";
  const privacy = simulated ? "验收环境使用模拟响应，不连接模型。" :
    "AI 诊断会发送题目、代码及已关联的运行摘要到 DeepSeek，可能产生费用。";
  useEffect(() => {
    if (loading || error || result?.diagnosis_id) setTab("hints");
    if (result?.diagnosis_id) setQuestion("");
  }, [loading, result?.diagnosis_id, error]);
  useEffect(() => {
    if (content.current) content.current.scrollTop = 0;
  }, [tab, result?.diagnosis_id, loading, error]);
  useEffect(() => {
    const area = content.current;
    const card = currentCard.current;
    if (!area || !card || tab !== "hints" || error || !result || result.hint_level < 2) return;
    // Scroll this column only. The analysis lives after the clues, so revealing
    // level three cannot push the new card below the reader's current position.
    const panel = area.getBoundingClientRect();
    const latest = card.getBoundingClientRect();
    const above = latest.top - panel.top - 12;
    const below = latest.bottom - panel.bottom + 64;
    if (above < 0 || below > 0) {
      area.scrollTop += Math.min(above, Math.max(0, below));
    }
    if (document.activeElement === document.body || area.contains(document.activeElement)) {
      card.focus({ preventScroll: true });
    }
  }, [tab, result?.diagnosis_id, result?.hint_level, error]);
  const actions = (
    <>
      <div className="coach-actions">
        {canCheck && <button className="secondary-button check-local" onClick={() => onDiagnose("rules")}>
          <Cpu size={15} /> 本地检查
        </button>}
        <button className="primary-button start-guidance" onClick={() => onDiagnose("deepseek")}>
          <Sparkles size={15} /> 获取 AI 提示 <ArrowRight size={14} />
        </button>
      </div>
      <p className="guidance-footnote">{canCheck && "本地检查不联网，也不运行代码。"}{privacy}</p>
    </>
  );

  return (
    <aside className="panel assistant-panel" aria-label="AI 辅导面板">
      <div className="assistant-heading">
        <span className="assistant-logo"><Sparkles size={16} /></span>
        <div>
          <strong>编程辅导</strong>
          <span>{simulated ? "模拟 AI · 临时记录" : "渐进提示 · 独立练习"}</span>
        </div>
        <button className="icon-button push-right" data-side-toggle="assistant" aria-label="折叠 AI 面板" title="折叠 AI 面板" onClick={onCollapse}>
          <PanelRightClose size={15} />
        </button>
      </div>
      <div className="panel-tabs ai-tabs">
        {tabs.map(([id, Icon, text]) =>
          <button key={id} className={tab === id ? "active" : ""} aria-pressed={tab === id}
            disabled={loading} onClick={() => setTab(id)}>
            <Icon size={14} />{text}
          </button>)}
      </div>
      <div className="panel-scroll assistant-content" ref={content}>
        {error && <div className="inline-error" role="alert">
          <CircleHelp size={16} /><div><b>本次诊断未完成</b><p>{error}</p>
            <small>代码已保留。可先检查输入{canCheck && "，或使用本地检查"}。</small></div>
        </div>}
        {activeRun?.execution_id && onLink && (
          <label className="run-link">
            <input type="checkbox" checked={!!linkRun} disabled={loading || reviewBusy}
              onChange={(event) => onLink(event.target.checked)} />
            <span>关联运行摘要 · {activeRun.judge.scope === "local_tests" ? "本地测试" : "公开示例"}{" "}
              {activeRun.judge.executed ? activeRun.judge.passed + "/" + activeRun.judge.total : "未完成比较"}
              <small>用于下次诊断、记录提交和复盘，不含控制台输出。</small>
            </span>
          </label>
        )}
        {loading && <div className="analysis-loading" role="status">
          <LoaderCircle className="spin" size={24} />
          <h3>正在阅读你的代码</h3><p>编辑、切题或切换语言会使本轮诊断失效。</p>
        </div>}
        {!loading && !diagnosis && tab === "hints" && (
          <div className="coach-start">
            <div className="coach-intro">
              <span className="eyebrow"><Lightbulb size={15} /> 先想一想</span>
              <h2>{prompts[problem.stage - 1] ?? "这道题的输入和返回值是什么？"}</h2>
              <textarea maxLength={500} rows={3} value={thought} aria-label="本题思路草稿" aria-describedby="thought-privacy"
                placeholder="写下你的预测，或一个想验证的边界…"
                onChange={(event) => {
                  setThought(event.target.value);
                  onThought?.(event.target.value);
                }} />
              <p className="coach-fine" id="thought-privacy"><LockKeyhole size={12} /> 仅本页暂存，刷新即清空，不发给模型。</p>
            </div>
            {actions}
            <div className="hint-steps">
              <strong>自己先走一遍</strong>
              <div><span>1</span><p>回忆条件<small>用自己的话说清输入和约束。</small></p></div>
              <div><span>2</span><p>追踪示例<small>预测和实际结果第一次在哪里不同？</small></p></div>
              <div><span>3</span><p>修改验证<small>只改一处，再测同一组用例。</small></p></div>
            </div>
          </div>
        )}
        {!loading && !diagnosis && tab === "diagnosis" && (
          <>
            <div className="empty-state">
              <ScanLine size={28} /><h3>先写代码，再检查</h3>
              <p>可先运行用例，让诊断结合真实的返回值比较或异常类型。</p>
            </div>
            {actions}
          </>
        )}
        {!loading && diagnosis && tab !== "review" && (
          <>
            <div className="diagnosis-status" role="status">
              <span><Check size={12} />分析完成</span>
              <small>{diagnosis.source === "deepseek" ? provider : "本地规则"} · {observed ? "参考运行" : "静态检查"}</small>
            </div>
            <div className="diagnosis-summary">
              <h3>{diagnosis.error_type}</h3>
              <div className="knowledge-chip"><BookOpen size={12} />{diagnosis.knowledge}</div>
              {observed && <p>诊断依据 · {observed.scope === "local_tests" ? "本地测试" : "公开示例"}
                {observed.executed ? ` ${observed.passed}/${observed.total} 通过` : "未完成比较"}
                {observed.focus && " · " + observed.focus}
              </p>}
              {diagnosis.caution && <div className="inline-warning" role="status">{diagnosis.caution}</div>}
              {tab === "diagnosis" && (result.hint_level >= 3 ? <p>{diagnosis.analysis}</p> :
                <p className="coach-fine">详细分析将在第 3 级提示后展开。</p>)}
            </div>
            {result.warning && <div className="inline-warning" role="status">{result.warning}</div>}
            {tab === "hints" ? (
              <>
                <div className="hints-divider">
                  <span>渐进提示</span><small>{result.hint_level} / {result.hint_count}</small>
                </div>
                <div className="hint-progress" aria-hidden="true">
                  {[1, 2, 3].map((level) =>
                    <span key={level} className={level <= result.hint_level ? "reached" : ""} />)}
                </div>
                <div className="revealed-hints" aria-live="polite">
                  {diagnosis.hints.slice(0, result.hint_level).map((hint, i) => (
                    <article className={`hint-card hint-${i + 1}`} key={i}
                      aria-current={i + 1 === result.hint_level ? "step" : undefined}
                      ref={i + 1 === result.hint_level ? currentCard : undefined} tabIndex={-1}>
                      <div>
                        <span className="hint-number">0{i + 1}</span>
                        <b>{["轻度提示", "进一步引导", "深入思考"][i]}</b>
                        {i + 1 === result.hint_level ? <Lightbulb size={15} /> : <Check size={14} />}
                      </div>
                      <p>{hint}</p>
                    </article>
                  ))}
                </div>
                <button className="next-hint-button"
                  disabled={hintLoading || result.hint_level >= result.hint_count} onClick={onHint}>
                  {hintLoading ? <LoaderCircle className="spin" size={15} /> :
                    result.hint_level >= result.hint_count ? <Check size={15} /> : <ArrowDown size={15} />}
                  {result.hint_level >= result.hint_count ? "已展开全部三级提示" : "查看下一条提示"}
                  {result.hint_level < result.hint_count && <span>{result.hint_level + 1} / 3</span>}
                </button>
                {result.hint_level === 3 && <div className="expanded-analysis">
                  <h4>完整分析</h4>
                  <p>{diagnosis.analysis}</p>
                </div>}
              </>
            ) : (
              <div className="coaching-note">
                <Lightbulb size={16} /><p>先写出能推翻当前假设的输入。逐步执行到第一次分歧，再选择要修改的位置。</p>
              </div>
            )}
            <div className="coach-next">
              {canCheck && <button className="text-button" onClick={() => onDiagnose("rules")}>
                <Cpu size={14} /> 重新本地检查
              </button>}
              <button className="text-button" onClick={() => setTab("review")}>去复盘 <ArrowRight size={14} /></button>
            </div>
            <form className="follow-up" onSubmit={(event) => {
              event.preventDefault();
              if (question.trim()) onDiagnose("deepseek", question.trim());
            }}>
              <label htmlFor="followup-question">继续追问</label>
              <textarea id="followup-question" value={question} rows={2} maxLength={240}
                placeholder="我预测的结果和实测不同，应该先检查哪里？"
                onChange={(event) => setQuestion(event.target.value)} />
              <p className="coach-fine">{simulated ? privacy : "追问会将问题、同一草稿的上轮标签与提示等级一并发送给 DeepSeek，可能产生费用。新一轮从第 1 级开始。"}</p>
              <button type="submit" className="secondary-button" disabled={!question.trim() || hintLoading}>
                <Send size={14} /> 发送追问
              </button>
            </form>
          </>
        )}
        {!loading && tab === "review" && onReview &&
          <ReviewPanel key={revision} problem={problem} busy={reviewBusy}
            conflict={!!seenHelp || !!result || Boolean(linkRun && activeRun?.execution_id && !activeRun.judge.all_passed)}
            onPlan={onPlan} onReview={onReview} />}
      </div>
      <div className="assistant-footer">
        <BookOpen size={12} /><span>第 {problem.stage} 阶段</span>
        <span className="push-right">{problem.tags.slice(0, 2).join(" · ")}</span>
      </div>
    </aside>
  );
}
