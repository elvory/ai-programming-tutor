import {
  ArrowRight,
  Check,
  Flame,
  GitCommitHorizontal,
  Route,
  Trophy,
} from "lucide-react";
import { LearningPanel } from "./LearningPanel";
import type { Bootstrap, Language, Problem } from "../types";
import { useEffect, useRef } from "react";
import { CapabilityProfile } from "./CapabilityProfile";
import { ProblemChecklist } from "./ProblemChecklist";

export function ProgressPage({
  data,
  refreshKey,
  onRewrite,
  onSelect,
}: {
  data: Bootstrap;
  refreshKey?: number;
  onRewrite?: (problem: Problem, language: Language) => void;
  onSelect: (problem: Problem, language?: Language) => void;
}) {
  const { summary, heatmap, route } = data;
  const heatmapScroll = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = heatmapScroll.current;
    if (element) element.scrollLeft = element.scrollWidth;
  }, [heatmap]);
  const padding = heatmap.length
    ? new Date(`${heatmap[0].date}T00:00:00`).getDay()
    : 0;
  return (
    <div className="secondary-page">
      <div className="page-intro">
        <h1>学习路线</h1>
        <p>查看待复习的题目、近期测试结果和下一步练习。</p>
      </div>
      <div className="metric-grid">
        <article>
          <GitCommitHorizontal size={19} />
          <span>累计本地提交</span>
          <strong>{summary.total_submissions}</strong>
          <small>来自你主动记录的学习活动</small>
        </article>
        <article>
          <Trophy size={19} />
          <span>已完成题目</span>
          <strong>
            {summary.completed_problems}
            <em> / {data.problems.length}</em>
          </strong>
          <small>LeetCode 已通过 · 用户自报</small>
        </article>
        <article>
          <Flame size={19} />
          <span>连续学习</span>
          <strong>
            {summary.streak_days}
            <em> 天</em>
          </strong>
          <small>按北京时间统计提交日</small>
        </article>
        <article>
          <Route size={19} />
          <span>推荐学习阶段</span>
          <strong>
            <em>第 </em>
            {summary.recommended_stage}
            <em> 阶段</em>
          </strong>
          <small>
            {route.find((stage) => stage.id === summary.recommended_stage)
              ?.title || "开始学习"}
          </small>
        </article>
      </div>
      <LearningPanel onRewrite={onRewrite} refreshKey={refreshKey} problems={data.problems} onSelect={onSelect} />
      <div className="learning-overview">
      <div className="overview-left">
      <section className="progress-section activity-section">
        <header>
          <div>
            <h2>学习活动</h2>
            <p>按天统计主动记录的提交。</p>
          </div>
          <span>过去 365 天</span>
        </header>
        <div className="heatmap-scroll" ref={heatmapScroll}>
          <div className="heatmap-labels">
            <span>周一</span>
            <span>周三</span>
            <span>周五</span>
          </div>
          <div className="heatmap-grid" aria-label="过去365天本地提交绿墙">
            {Array.from({ length: padding }, (_, i) => (
              <span className="heatmap-blank" key={`blank-${i}`} />
            ))}
            {heatmap.map((day) => (
              <span
                key={day.date}
                className={`heatmap-day level-${day.level}`}
                title={`${day.date}：${day.count} 次本地提交`}
                aria-label={`${day.date}：${day.count} 次本地提交`}
              />
            ))}
          </div>
        </div>
        <div className="heatmap-footer">
          <span>仅「记录提交」点亮绿墙。横向滚动可查看全年。</span>
          <div>
            <span>少</span>
            {[0, 1, 2, 3, 4].map((level) => (
              <i className={`heatmap-day level-${level}`} key={level} />
            ))}
            <span>多</span>
          </div>
        </div>
      </section>
      <ProblemChecklist data={data} onSelect={onSelect} />
      </div>
      <CapabilityProfile data={data.capability} problems={data.problems} onSelect={onSelect} />
      </div>
      <section className="route-section" id="full-learning-route">
        <div className="section-heading">
          <h2>推荐刷题路线</h2>
          <span>8 个阶段，从基础走向进阶</span>
        </div>
        <div className="route-grid">
          {route.map((stage) => {
            const done = stage.problems.filter((problem) =>
              summary.completed_ids.includes(problem.id),
            ).length;
            return (
              <article
                className={`route-stage ${stage.id === summary.recommended_stage ? "recommended" : ""}`}
                key={stage.id}
              >
                <header>
                  <span>{String(stage.id).padStart(2, "0")}</span>
                  <div>
                    <h3>{stage.title}</h3>
                    <small>
                      {done} / {stage.problems.length} 已完成
                    </small>
                  </div>
                  {stage.id === summary.recommended_stage && <b>推荐</b>}
                </header>
                <div className="stage-progress">
                  <i
                    style={{
                      width: `${stage.problems.length ? (done / stage.problems.length) * 100 : 0}%`,
                    }}
                  />
                </div>
                {stage.problems.map((problem) => (
                  <button key={problem.id} onClick={() => onSelect(problem)}>
                    {summary.completed_ids.includes(problem.id) ? (
                      <Check size={13} />
                    ) : (
                      <span className="route-unsolved" />
                    )}
                    <span>
                      {problem.id}. {problem.title_zh}
                    </span>
                    <small
                      className={`difficulty ${problem.difficulty.toLowerCase()}`}
                    >
                      {problem.difficulty}
                    </small>
                    <ArrowRight size={12} />
                  </button>
                ))}
              </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}
