import { useEffect, useRef, useState } from "react";
import { useLocalEditor } from "../useLocalEditor";
import type { editor } from "monaco-editor";
import {
  AlignLeft,
  Check,
  CheckCheck,
  ChevronDown,
  Code2,
  Copy,
  FileCode2,
  LockKeyhole,
  LockKeyholeOpen,
  AlertCircle,
  FlaskConical,
  Maximize2,
  Minimize2,
  Play,
  LoaderCircle,
  RotateCcw,
  Terminal,
} from "lucide-react";
import { LANGUAGES, LANGUAGE_IDS, problemTemplate } from "../languages";
import { SplitHandle } from "./SplitHandle";
import { ExecutionResultPanel } from "./ExecutionResultPanel";
import type { ExecutionCapabilities, ExecutionScope, ExecutionViewState } from "../executionTypes";
import type { Language, Problem, Theme } from "../types";

interface Props {
  problem: Problem;
  language: Language;
  onLanguage: (value: Language) => void;
  code: string;
  fontSize: number;
  fullscreen: boolean;
  testHeight: number;
  testsCollapsed?: boolean;
  onCollapseTests?: (collapsed: boolean) => void;
  storageError: boolean;
  rewriting?: boolean;
  execution?: ExecutionViewState;
  capabilities?: ExecutionCapabilities;
  readiness?: { message: string; retry?: () => void };
  theme?: Theme;
  onRun?: (scope: ExecutionScope) => void;
  onCode: (value: string) => void;
  onFontSize: (value: number) => void;
  onFullscreen: () => void;
  onTestHeight: (delta: number) => void;
  onNotice: (message: string) => void;
}
export function CodePanel({
  problem,
  language,
  onLanguage,
  code,
  fontSize,
  fullscreen,
  testHeight,
  testsCollapsed = false,
  onCollapseTests,
  storageError,
  rewriting = false,
  execution = { busy: false, result: null, error: "", stale: false },
  theme = "dark",
  capabilities,
  readiness,
  onRun,
  onCode,
  onFontSize,
  onFullscreen,
  onTestHeight,
  onNotice,
}: Props) {
  const Editor = useLocalEditor();
  const editorRef = useRef<editor.IStandaloneCodeEditor | null>(null);
  const [narrow, setNarrow] = useState(false);
  const [readOnly, setReadOnly] = useState(false);
  const [tabMovesFocus, setTabMovesFocus] = useState(false);
  const [testTab, setTestTab] = useState("cases");
  const [exampleIndex, setExampleIndex] = useState(0);
  const [cursor, setCursor] = useState({ lineNumber: 1, column: 1 });
  const [copied, setCopied] = useState(false);
  const executionSupported = language === "python" && (capabilities?.problem_ids ?? [1]).includes(problem.id);
  const caseCount = capabilities?.case_counts?.[problem.id] ?? 0;
  const localSupported = capabilities?.scopes?.includes("local_tests") && caseCount > 0;
  const reason = !executionSupported ? "暂仅开放 Python 中已适配题目的执行。" : readiness?.message ?? "";
  const disabled = Boolean(reason) || capabilities?.enabled === false || execution.busy || !code.trim() || !onRun;
  const scopeLabel = execution.result?.judge.scope === "local_tests" ? "本地测试" : "示例";
  const localBusy = execution.busy && execution.scope === "local_tests";
  useEffect(() => {
    if (execution.busy || execution.result || execution.error) {
      setTestTab("results");
      onCollapseTests?.(false);
    }
  }, [execution.busy, execution.result, execution.error, onCollapseTests]);
  const openTab = (name: "cases" | "results") => {
    setTestTab(name);
    onCollapseTests?.(false);
  };
  const executionLabel = execution.busy ? (execution.stale ? "等待旧任务结束" : "运行中")
    : execution.stale ? "结果已失效" : execution.error ? "运行未完成"
    : execution.result ? (execution.result.status === "SUCCESS"
      ? (scopeLabel + (execution.result.judge.all_passed ? "通过" : "未通过")) : "执行失败")
    : !executionSupported ? "暂不支持" : reason ? (capabilities?.enabled === false ? "执行未启用" : "环境未就绪") : "尚未执行";
  const example =
    problem.examples[Math.min(exampleIndex, problem.examples.length - 1)];
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      onNotice("浏览器未允许复制，请在编辑器中全选后复制。");
    }
  }
  return (
    <section
      className={`panel code-panel ${fullscreen ? "editor-fullscreen" : ""}`}
      aria-label="代码编辑器面板"
      onKeyDownCapture={(event) => {
        if (event.ctrlKey && !event.shiftKey && !event.altKey && !event.nativeEvent.isComposing &&
          event.code === "KeyM" && editorRef.current?.hasTextFocus()) {
          event.preventDefault();
          event.stopPropagation();
          if (!event.repeat) setTabMovesFocus((value) => !value);
          return;
        }
        if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && !event.nativeEvent.isComposing) {
          event.preventDefault();
          event.stopPropagation();
          if (!disabled && !event.repeat && (!event.shiftKey || localSupported))
            onRun?.(event.shiftKey ? "local_tests" : "public_examples");
        }
      }}
    >
      <div className="panel-tabs code-heading">
        <span className="code-title">
          <Code2 size={15} />
          代码
        </span>
        <span className="file-path">
          <FileCode2 size={12} />
          {rewriting ? "practice" : "solution"}.{LANGUAGES[language].extension}
        </span>
        <div className="push-right toolbar-icons">
          <button
            className="icon-button compact-read-mode"
            aria-label={readOnly ? "恢复编辑" : "切为只读"}
            aria-pressed={readOnly}
            title={readOnly ? "恢复编辑" : "切为只读"}
            onClick={() => setReadOnly((value) => !value)}
          >
            {readOnly ? <LockKeyhole size={14} /> : <LockKeyholeOpen size={14} />}
          </button>
          <button
            className="icon-button"
            title={language === "python" ? "将行首制表符转换为空格，不猜测代码块层级" : "根据花括号整理缩进"}
            aria-label="整理缩进"
            disabled={readOnly || !Editor}
            onClick={() => {
              const python = language === "python";
              if (python && !/^ *\t/m.test(code)) {
                onNotice("没有需要转换的行首制表符。Python 代码块请选中后按 Tab 或 Shift + Tab 调整。");
                return;
              }
              if (python && !confirm("把行首制表符转成空格？这可能影响 Python 缩进和多行字符串，可按 Ctrl + Z 撤销。")) return;
              const action = editorRef.current?.getAction(
                python ? "editor.action.indentationToSpaces" : "editor.action.reindentlines",
              );
              if (!action || !action.isSupported()) {
                onNotice("当前无法整理缩进。请等编辑器就绪后再试。");
                return;
              }
              void action.run().catch(() => onNotice("整理缩进失败，原稿仍可编辑。"));
            }}
          >
            <AlignLeft size={14} />
          </button>
          <label className="font-control" title="编辑器字号">
            <span>Aa</span>
            <select
              aria-label="编辑器字号"
              value={fontSize}
              onChange={(event) => onFontSize(Number(event.target.value))}
            >
              {[12, 13, 14, 15, 16, 18, 20].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          </label>
          <button
            className="icon-button"
            title="复制代码"
            aria-label="复制代码"
            onClick={copy}
          >
            {copied ? <CheckCheck size={14} /> : <Copy size={14} />}
          </button>
          <button
            className="icon-button"
            title="重置为本题模板"
            aria-label="重置代码"
            disabled={readOnly}
            onClick={() => {
              if (
                confirm(
                  rewriting ? "将此临时复写稿重置为模板？原稿不会改变。" : `将当前题目的 ${LANGUAGES[language].label} 草稿重置为模板？请先备份当前代码。`,
                )
              )
                onCode(problemTemplate(problem, language));
            }}
          >
            <RotateCcw size={14} />
          </button>
          <button
            className="icon-button"
            title={fullscreen ? "退出编辑器全屏" : "编辑器全屏"}
            aria-label={fullscreen ? "退出编辑器全屏" : "编辑器全屏"}
            onClick={onFullscreen}
          >
            {fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
        </div>
      </div>
      <div
        className="editor-test-stack"
        style={{
          gridTemplateRows: testsCollapsed ? "minmax(150px, 1fr) 36px"
            : `minmax(150px, 1fr) 6px minmax(95px, ${testHeight}%)`,
        }}
      >
        <div className="editor-space">
          <div className="editor-toolbar">
            <label className="language-select">
              <span className="python-mark">{LANGUAGES[language].mark}</span>
              <select aria-label="编程语言" value={language} onChange={(event) => onLanguage(event.target.value as Language)}>
                {LANGUAGE_IDS.map((id) => <option key={id} value={id}>{LANGUAGES[id].label}</option>)}
              </select>
              <ChevronDown size={11} />
            </label>
            <span className="toolbar-divider" />
            <select
              className="mode-select"
              aria-label="编辑模式"
              value={readOnly ? "readonly" : "edit"}
              onChange={(event) =>
                setReadOnly(event.target.value === "readonly")
              }
            >
              <option value="edit">编辑模式</option>
              <option value="readonly">只读预览</option>
            </select>
            <span className="push-right" />
            <button
              className="execution-run-button"
              aria-label="运行公开示例"
              title={reason || "运行公开示例 · Ctrl + Enter"}
              aria-keyshortcuts="Control+Enter Meta+Enter"
              disabled={disabled}
              onClick={() => onRun?.("public_examples")}
            >
              {execution.busy && !localBusy ? <LoaderCircle size={13} className="execution-spinner" /> : <Play size={13} />}
              {execution.busy && !localBusy ? "运行中" : "运行示例"}
            </button>
            {localSupported && (
              <button
                className="execution-run-button local-run"
                title={reason || "本地测试 · Ctrl + Shift + Enter"}
                aria-label="运行本地测试"
                aria-keyshortcuts="Control+Shift+Enter Meta+Shift+Enter"
                disabled={disabled}
                onClick={() => onRun?.("local_tests")}
              >
                {localBusy ? <LoaderCircle size={13} className="execution-spinner" /> : <FlaskConical size={13} />}
                {localBusy ? "测试中" : <>本地测试 <span>{caseCount}</span></>}
              </button>
            )}
          </div>
          <div className="monaco-container" data-testid="monaco-container" data-language={language}>
            {Editor === undefined ? (
              <div className="editor-loading" role="status">正在准备编辑器…</div>
            ) : Editor === null ? (
              <div className="plain-editor">
                <p role="status">Monaco 未能加载，已切换至纯文本。可继续编辑、复制和备份。</p>
                <textarea aria-label={LANGUAGES[language].label + " 纯文本编辑器"}
                  spellCheck={false} value={code} readOnly={readOnly} style={{ fontSize }}
                  onChange={(event) => { if (!readOnly) onCode(event.target.value); }} />
              </div>
            ) : <Editor
              key={`${problem.id}:${language}:${rewriting}`}
              path={`${rewriting ? "rewrite-" : ""}problem-${problem.id}-${language}.${LANGUAGES[language].extension}`}
              language={language}
              value={code}
              theme={theme === "light" ? "tutor-light" : "tutor-dark"}
              loading={<div className="editor-loading">正在准备编辑器…</div>}
              onChange={(value) => {
                if (!readOnly && value !== undefined) onCode(value);
              }}
              onMount={(instance) => {
                editorRef.current = instance;
                setNarrow(instance.getLayoutInfo().width < 500);
                instance.onDidLayoutChange(({ width }) => setNarrow(width < 500));
                instance.onDidChangeCursorPosition((event) =>
                  setCursor(event.position),
                );
              }}
              options={{
                automaticLayout: true,
                ariaLabel: LANGUAGES[language].label + " 代码编辑器",
                accessibilitySupport: "auto",
                tabFocusMode: tabMovesFocus,
                fontSize,
                readOnly,
                fontFamily:
                  "'Cascadia Code', 'JetBrains Mono', Consolas, monospace",
                fontLigatures: false,
                lineHeight: Math.round(fontSize * 1.65),
                minimap: { enabled: false },
                scrollBeyondLastLine: false,
                tabSize: 4,
                insertSpaces: true,
                padding: { top: 18, bottom: 16 },
                lineNumbersMinChars: narrow ? 2 : 3,
                lineDecorationsWidth: narrow ? 9 : 10,
                folding: !narrow,
                glyphMargin: false,
                renderLineHighlight: "line",
                smoothScrolling: true,
                bracketPairColorization: { enabled: true },
                autoIndent: "full",
                wordBasedSuggestions: "currentDocument",
                quickSuggestions: true,
                suggestOnTriggerCharacters: true,
                stickyScroll: { enabled: false },
                wordWrap: narrow ? "on" : "off",
                scrollbar: {
                  verticalScrollbarSize: 7,
                  horizontalScrollbarSize: 7,
                },
                overviewRulerLanes: 0,
              }}
            />}
          </div>
          <div className="editor-status">
            <span className={rewriting || storageError ? "draft-caution" : undefined}>
              {rewriting || storageError ? <AlertCircle size={12} /> : <Check size={12} />}
              {rewriting ? "临时复写 · 未自动保存" : storageError ? "仅保存在当前会话" : "草稿已自动保存"}
            </span>
            {Editor && <>
              <span>
                Ln {cursor.lineNumber}, Col {cursor.column}
              </span>
              <button type="button" className="tab-behavior" aria-label="按 Tab 移出编辑器"
                aria-pressed={tabMovesFocus} aria-keyshortcuts="Control+M"
                title="Ctrl + M 切换 Tab 键：缩进或移出编辑器"
                onClick={() => setTabMovesFocus((value) => !value)}>
                {tabMovesFocus ? "Tab 移焦" : "Tab 缩进"}
              </button>
              <span>UTF-8</span>
              <span>空格: 4</span>
            </>}
          </div>
        </div>
        {!testsCollapsed && (
          <SplitHandle
            direction="vertical"
            label="调整测试面板高度"
            value={testHeight}
            onChange={(delta) => onTestHeight(-delta)}
          />
        )}
        <section className="test-panel" aria-label="测试面板">
          <div className="panel-tabs">
            <button
              aria-pressed={testTab === "cases"}
              className={testTab === "cases" ? "active" : ""}
              onClick={() => openTab("cases")}
            >
              <FlaskConical size={14} />
              测试用例
            </button>
            <button
              aria-pressed={testTab === "results"}
              className={testTab === "results" ? "active" : ""}
              onClick={() => openTab("results")}
            >
              <Terminal size={14} />
              测试结果
            </button>
            <span className="not-run-label push-right" title={reason || executionLabel}>
              <span className="tiny-dot" />
              {executionLabel}
            </span>
            {onCollapseTests && <button type="button" className="icon-button toggle-tests"
              aria-expanded={!testsCollapsed} aria-controls="test-details"
              aria-label={testsCollapsed ? "展开测试面板" : "收起测试面板"}
              title={testsCollapsed ? "展开测试面板" : "收起测试面板"}
              onClick={() => onCollapseTests(!testsCollapsed)}>
              <ChevronDown size={16} />
            </button>}
          </div>
          <div id="test-details" hidden={testsCollapsed} className="test-content">
            {testTab === "cases" ? (
              <>
                {problem.examples.length > 1 && <div className="case-tabs">
                  {problem.examples.map((_, i) => (
                    <button
                      key={i}
                      className={
                        Math.min(exampleIndex, problem.examples.length - 1) ===
                        i
                          ? "active"
                          : ""
                      }
                      aria-pressed={Math.min(exampleIndex, problem.examples.length - 1) === i}
                      onClick={() => setExampleIndex(i)}
                    >
                      用例 {i + 1}
                    </button>
                  ))}
                  <span>题库示例</span>
                </div>}
                {example ? (
                  <div className="test-values">
                    <div>
                      <label>示例输入</label>
                      <pre>{example.input}</pre>
                    </div>
                    <div>
                      <label>预期输出</label>
                      <pre>{example.output}</pre>
                    </div>
                  </div>
                ) : (
                  <p className="muted">本题暂无示例数据。</p>
                )}
                {reason && <p className="execution-support-note" role="status">{reason}
                  {executionSupported && readiness?.retry && <button type="button" className="text-button" onClick={readiness.retry}>重新检查</button>}
                </p>}
              </>
            ) : (
              <ExecutionResultPanel execution={execution} supported={executionSupported}
                unavailable={readiness?.message} retry={readiness?.retry} />
            )}
          </div>
        </section>
      </div>
    </section>
  );
}
