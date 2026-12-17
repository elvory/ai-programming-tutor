import { useEffect, useState } from "react";
import {
  Clock3,
  GitCommitHorizontal,
  LoaderCircle,
  ScanLine,
} from "lucide-react";
import { api } from "../api";
import { LANGUAGE_IDS, LANGUAGES } from "../languages";
import type { DisplayRow, History, Language, Problem } from "../types";

export function HistoryPage({ refreshKey, problems = [], onSelect }: {
  refreshKey: number;
  problems?: Problem[];
  onSelect?: (problem: Problem, language: Language) => void;
}) {
  const [history, setHistory] = useState<History | null>(null);
  const [tab, setTab] = useState<"records" | "activities">("records");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(30);
  useEffect(() => {
    setError("");
    let current = true;
    api
      .history()
      .then((data) => {
        if (current) setHistory(data);
      })
      .catch((reason) => {
        if (current) setError(reason.message);
      });
    return () => {
      current = false;
    };
  }, [refreshKey]);
  const rows = (history?.[tab] || []).filter((row) => Object.values(row)
    .some((value) => value.toLowerCase().includes(query.trim().toLowerCase()))).reverse();
  const columns =
    tab === "records"
      ? [
          "题目名称",
          "LeetCode 题号",
          "语言",
          "错误类型",
          "知识点",
          "运行依据",
          "Hint 使用情况",
          "诊断来源",
          "提交日期",
          "状态",
        ]
      : [
          "题目名称",
          "活动类型",
          "语言",
          "运行依据",
          "Hint 使用情况",
          "诊断来源",
          "提交日期",
          "本地完成状态",
          "状态",
        ];
  function value(row: DisplayRow, column: string) {
    return column === "题目名称" && row[column] === "未记录"
      ? row["题目"] || row[column]
      : row[column] || "未记录";
  }
  function cell(row: DisplayRow, column: string) {
    const text = value(row, column);
    if (column === "语言") return <span className="language-badge">{text}</span>;
    if (column !== "题目名称" || !onSelect) return text;
    const problem = problems.find((item) => String(item.id) === row["LeetCode 题号"]);
    const language = LANGUAGE_IDS.find((key) => LANGUAGES[key].label === row["语言"]);
    if (!problem || !language) return text;
    return <button className="history-open" onClick={() => onSelect(problem, language)}
      aria-label={"打开第 " + problem.id + " 题 · " + LANGUAGES[language].label}
      title="打开此题此语言的当前草稿，不会还原历史代码">
      {text}
    </button>;
  }
  return (
    <div className="secondary-page history-page">
      <div className="page-intro">
        <h1>学习记录</h1>
        <p>点击题名回到该语言的当前草稿。记录按保存顺序倒序显示。</p>
      </div>
      <div className="history-switch">
        <button
          aria-pressed={tab === "records"}
          className={tab === "records" ? "active" : ""}
          onClick={() => setTab("records")}
        >
          <ScanLine size={16} />
          AI 诊断记录<span>{history?.records.length ?? "—"}</span>
        </button>
        <button
          aria-pressed={tab === "activities"}
          className={tab === "activities" ? "active" : ""}
          onClick={() => setTab("activities")}
        >
          <GitCommitHorizontal size={16} />
          本地学习活动<span>{history?.activities.length ?? "—"}</span>
        </button>
      </div>
      <input type="search" className="history-search" aria-label="筛选学习记录"
        placeholder="按题名、语言、运行结果或知识点筛选" value={query} maxLength={120}
        onChange={(event) => { setQuery(event.target.value); setLimit(30); }} />
      {error && <div className="inline-error" role="alert">{error}</div>}
      {!history && !error && (
        <div className="empty-state">
          <LoaderCircle className="spin" size={26} />
          <p>正在读取本地学习记录…</p>
        </div>
      )}
      {history && query && !rows.length && <p role="status">没有匹配记录，试试其他关键词。</p>}
      {history && !query && rows.length === 0 && (
        <div className="empty-state">
          <Clock3 size={32} />
          <h3>这里会记录你的成长</h3>
          <p>
            {tab === "records"
              ? "完成一次 AI 诊断后，就能在这里回顾相关知识点和 Hint 使用。"
              : "点击「记录提交」或主动确认 LeetCode 通过后，活动会显示在这里。"}
          </p>
        </div>
      )}
      {rows.length > 0 && (
        <div className="history-table-wrap">
          <table aria-label={tab === "records" ? "诊断记录" : "本地学习活动"}>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column}>{column}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, limit).map((row, index) => (
                <tr key={`${row["原始索引"]}-${index}`}>
                  {columns.map((column) => (
                    <td
                      key={column}
                      className={
                        column === "状态" && row[column] !== "完整"
                          ? "anomaly-text"
                          : ""
                      }
                      title={
                        column === "状态" ? row["异常说明"] : value(row, column)
                      }
                    >
                      {cell(row, column)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > limit && <button className="secondary-button" onClick={() => setLimit(limit + 30)}>
        加载更多 · 已显示 {limit} / {rows.length}
      </button>}
      <p className="history-note">
        诊断、复盘、提交与用户自报通过独立记录。旧记录与异常条目保持原样，缺失信息显示为「未记录」。
      </p>
    </div>
  );
}
