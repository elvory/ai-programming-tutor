import { useState } from "react";
import { AlertCircle, CheckCircle2, LoaderCircle, Terminal } from "lucide-react";
import type { ExecutionStatus, ExecutionViewState } from "../executionTypes";
import "../execution.css";

const STATUS_LABELS: Record<ExecutionStatus, string> = {
  SUCCESS: "运行成功",
  COMPILE_ERROR: "语法错误",
  RUNTIME_ERROR: "运行错误",
  TIME_LIMIT_EXCEEDED: "运行超时",
  OUTPUT_LIMIT_EXCEEDED: "输出超限",
  MEMORY_LIMIT_EXCEEDED: "内存超限",
  SYSTEM_ERROR: "执行服务错误",
};

function valueText(value: unknown) {
  if (value === undefined) return "未返回";
  return JSON.stringify(value) ?? "未返回";
}

interface Props {
  execution: ExecutionViewState;
  supported: boolean;
  unavailable?: string;
  retry?: () => void;
}

const issues: Record<string, string> = {
  invalid_index_count: "需要恰好两个下标。",
  invalid_index_type: "下标必须是整数。",
  reused_index: "两个下标指向了同一个位置。",
  index_out_of_range: "下标超出了输入范围。",
  wrong_sum: "这两个位置的值之和与目标值不同。",
  invalid_return_type: "返回类型或嵌套结构与题目要求不同。",
  wrong_value: "返回值与预期不同。",
  wrong_membership: "请检查遗漏和重复元素。",
  wrong_order_or_membership: "请核对元素、重复次数与组内顺序。",
};

export function ExecutionResultPanel({ execution, supported, unavailable, retry }: Props) {
  const [selected, setSelected] = useState<{ request: string; index: number } | null>(null);
  const { busy, result, error, stale } = execution;
  if (!supported) {
    return <div className="no-execution" role="region" aria-label="代码执行结果">
      <Terminal size={20} />
      <div><b>当前语言或题目尚未开放执行</b>
        <p>暂仅开放 Python 中已适配题目的执行。其他语言可编辑、保存和诊断。</p>
        {busy && <p>上次运行仍在结束中，旧结果不会显示在当前题目。</p>}
      </div>
    </div>;
  }
  if (busy) {
    return <div className="execution-pending" role="region" aria-label="代码执行结果">
      <LoaderCircle size={18} className="execution-spinner" />
      <div role="status"><b>{stale ? "等待上次运行结束" : execution.scope === "local_tests" ? "正在运行本地测试…" : "正在运行公开示例…"}</b>
        <p>{stale ? "当前代码已更新，旧结果已隔离。上次运行结束后可运行当前代码。" : "正在执行当前代码，请稍候。"}</p>
      </div>
    </div>;
  }
  if (error) {
    return <div className="execution-error" role="region" aria-label="代码执行结果">
      <AlertCircle size={18} /><div role="alert"><b>运行未能完成</b><p>{error}</p></div>
    </div>;
  }
  if (stale) {
    return <div className="no-execution" role="region" aria-label="代码执行结果">
      <Terminal size={20} /><div><b>执行结果已失效</b>
        <p>代码、题目或语言已更新，请重新运行当前代码。</p>
      </div>
    </div>;
  }
  if (!result) {
    return <div className="no-execution" role="region" aria-label="代码执行结果">
      <Terminal size={20} /><div><b>尚未执行代码</b>
        <p>{unavailable || "先预测返回值，再运行示例。选择本地测试可以检查更多输入。"}</p>
        {unavailable && retry && <button className="text-button" onClick={retry}>重新检查</button>}
      </div>
    </div>;
  }
  const successful = result.status === "SUCCESS";
  const { judge } = result;
  const local = judge.scope === "local_tests";
  const scope = local ? "本地测试" : "公开示例";
  const first = judge.cases.findIndex((item) => !item.passed && item.error_type !== "not_run");
  const active = selected?.request === result.request_id ? selected.index : Math.max(0, first);
  return <div className="execution-result" role="region" aria-label="代码执行结果">
    <div className={`execution-summary ${successful && result.judge.all_passed ? "is-passed" : "is-failed"}`} role="status">
      {successful && result.judge.all_passed ? <CheckCircle2 size={17} /> : <AlertCircle size={17} />}
      <div><b>{STATUS_LABELS[result.status]}</b>
        <p>{scope} {successful ? `${judge.passed} / ${judge.total} 通过` : "· 本次未完成比较"}</p>
      </div>
      <span className="execution-time"><span>沙箱耗时</span>
        <b>{result.execution_time_ms === null ? "未获取" : `${result.execution_time_ms.toFixed(2)} ms`}</b>
      </span>
    </div>
    {result.error_message && <p className="execution-message">{result.error_message}</p>}
    {(result.stdout.trim() || result.stderr.trim()) && <div className="execution-streams">
      <div><label>stdout</label><pre>{result.stdout.trim() ? result.stdout : "（无输出）"}</pre></div>
      <div><label>stderr</label><pre>{result.stderr.trim() ? result.stderr : "（无输出）"}</pre></div>
    </div>}
    <div className="execution-cases">
      {judge.cases.length > 1 && <div className="case-picker" role="group" aria-label="查看测试明细">
        {judge.cases.map((entry, index) => (
          <button key={entry.case_id} className={entry.status} aria-pressed={active === index}
            onClick={() => setSelected({ request: result.request_id, index })}>
            {entry.passed ? "✓" : entry.status === "failed" ? "×" : "–"} {index + 1} · {entry.focus}
          </button>
        ))}
      </div>}
      {judge.cases.map((testCase, index) => index === active && (
        <article className="execution-case" key={testCase.case_id}>
          <div className="execution-case-heading"><b>Case {index + 1} {local && testCase.focus}</b>
            <span className={testCase.passed ? "case-passed" : "case-failed"}>
              {testCase.status === "not_run" ? (local ? "未比较" : "未运行") : testCase.passed ? "通过" : "未通过"}
            </span>
            {testCase.error_type && testCase.error_type !== "not_run" &&
              <span className="case-reason">{issues[testCase.error_type] || testCase.error_type}</span>}
          </div>
          <div className="execution-case-values">
            <div><label>输入</label><pre>{valueText(testCase.input)}</pre></div>
            <div><label>预期结果</label><pre>{valueText(testCase.expected)}</pre></div>
            <div><label>实际结果</label><pre>{testCase.status === "not_run" ? "未返回" : valueText(testCase.actual)}</pre></div>
          </div>
        </article>
      ))}
    </div>
    <p className="execution-scope">{scope}只覆盖所列输入，不代表 LeetCode 官方通过。运行不会自动记作提交。</p>
  </div>;
}
