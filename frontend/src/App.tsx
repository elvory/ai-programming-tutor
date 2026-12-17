import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import {
  BookOpen,
  Braces,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Code2,
  Command,
  ExternalLink,
  GitCommitHorizontal,
  History,
  LayoutDashboard,
  ListFilter,
  LoaderCircle,
  Moon,
  Sun,
  PanelLeftOpen,
  PanelRightOpen,
  RotateCcw,
  Route,
  Settings2,
  Sparkles,
  X,
} from "lucide-react";
import { api, ApiError } from "./api";
import { DraftWorkspace } from "./draftWorkspace";
import { useExecution } from "./useExecution";
import { useReadiness } from "./useReadiness";
import { isLanguage, LANGUAGES, problemTemplate } from "./languages";
import { AssistantPanel } from "./components/AssistantPanel";
import { CodePanel } from "./components/CodePanel";
import { HistoryPage } from "./components/HistoryPage";
import { LibraryDrawer } from "./components/LibraryDrawer";
import { ProblemPanel } from "./components/ProblemPanel";
import { RewriteBanner } from "./components/RewriteBanner";

import { SettingsDialog } from "./components/SettingsDialog";
import { SplitHandle } from "./components/SplitHandle";
import {
  readPreference,
  sameSnapshot,
  storePreference,
  tabIdentity,
} from "./storage";
import type {
  Assessment,
  Bootstrap,
  DiagnosisMode,
  DiagnosisResult,
  Language,
  MobilePanel,
  Page,
  Problem,
  Snapshot,
  Theme,
} from "./types";

const ProgressPage = lazy(() => import("./components/ProgressPage").then((module) => ({ default: module.ProgressPage })));

const DEFAULT_LAYOUT = { left: 25, right: 25, test: 26 };
function widthMode() {
  if (window.innerWidth < 768) return "phone";
  return window.innerWidth < 1024 ? "tablet" : "desktop";
}
function clamp(value: number, min: number, max: number) {
  return Math.max(min, Math.min(max, value));
}

export default function App() {
  const [data, setData] = useState<Bootstrap | null>(null);
  const [bootError, setBootError] = useState("");
  const [problem, setProblem] = useState<Problem | null>(null);
  const [code, setCode] = useState("");
  const [language, setLanguage] = useState<Language>(() => {
    const preferred = readPreference<unknown>("lastLanguage", "python");
    return isLanguage(preferred) ? preferred : "python";
  });
  const [theme, setTheme] = useState<Theme>(() =>
    readPreference<unknown>("theme", "dark") === "light" ? "light" : "dark");
  const [rewriting, setRewriting] = useState(false);
  const scratchChanged = Boolean(rewriting && problem && code !== problemTemplate(problem, language));
  const thoughts = useRef(new Map<string, string>());
  const thoughtKey = rewriting ? "temporary" : problem?.id + ":" + language;
  const [page, setPage] = useState<Page>("workbench");
  const [result, setResult] = useState<DiagnosisResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [seenHelp, setSeenHelp] = useState(false);
  const [hintLoading, setHintLoading] = useState(false);
  const [diagnosisError, setDiagnosisError] = useState("");
  const [activityBusy, setActivityBusy] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [mode, setMode] = useState(widthMode);
  const [desktopLeftClosed, setDesktopLeftClosed] = useState(false);
  const [desktopRightClosed, setDesktopRightClosed] = useState(false);
  const [tabletSide, setTabletSide] = useState<MobilePanel>("problem");
  const [testsCollapsed, setTestsCollapsed] = useState(false);
  // Two columns on tablets: swap the reading side rather than covering the editor.
  // Preserve desktop preferences and keep all three mobile destinations available.
  const leftCollapsed = mode === "tablet" ? tabletSide !== "problem" : mode === "desktop" && desktopLeftClosed;
  const rightCollapsed = mode === "tablet" ? tabletSide !== "assistant" : mode === "desktop" && desktopRightClosed;
  const setLeftCollapsed = (closed: boolean) => {
    if (mode === "tablet") setTabletSide(closed ? "code" : "problem");
    else if (mode === "desktop") setDesktopLeftClosed(closed);
  };
  const setRightCollapsed = (closed: boolean) => {
    if (mode === "tablet") setTabletSide(closed ? "problem" : "assistant");
    else if (mode === "desktop") setDesktopRightClosed(closed);
  };
  useEffect(() => {
    const resize = () => setMode(widthMode());
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  const workspace = useRef<HTMLDivElement>(null);
  const focusAfterSplit = useRef<"problem" | "assistant" | null>(null);
  const toggleSide = (side: "problem" | "assistant", closed: boolean) => {
    focusAfterSplit.current = side;
    if (side === "problem") setLeftCollapsed(closed);
    else setRightCollapsed(closed);
  };
  useEffect(() => {
    const target = focusAfterSplit.current;
    if (!target) return;
    focusAfterSplit.current = null;
    workspace.current?.querySelector<HTMLButtonElement>(`[data-side-toggle="${target}"]`)?.focus({ preventScroll: true });
  }, [leftCollapsed, rightCollapsed]);
  const [fullscreen, setFullscreen] = useState(false);
  const [mobilePanel, setMobilePanel] = useState<MobilePanel>("code");
  const [layout, setLayout] = useState(() => {
    const stored = readPreference("layout", DEFAULT_LAYOUT);
    return {
      left: clamp(Number(stored?.left) || DEFAULT_LAYOUT.left, 18, 38),
      right: clamp(Number(stored?.right) || DEFAULT_LAYOUT.right, 20, 38),
      test: clamp(Number(stored?.test) || DEFAULT_LAYOUT.test, 15, 55),
    };
  });
  const [fontSize, setFontSize] = useState(() =>
    clamp(Number(readPreference("fontSize", 14)) || 14, 12, 20),
  );
  const [notice, setNotice] = useState("");
  const [drafts] = useState(() => new DraftWorkspace());
  const [draftStatus, setDraftStatus] = useState(drafts.status);
  const execution = useExecution();
  const readiness = useReadiness(data?.execution);
  const [linkRun, setLinkRun] = useState(true);
  const activeRun = execution.state.stale || execution.state.busy ? null : execution.state.result;
  const receipt = linkRun ? activeRun?.execution_id ?? undefined : undefined;
  const [tab] = useState(tabIdentity);
  const identity = useRef(tab);
  const retryIds = useRef(new Map<string, ReturnType<typeof crypto.randomUUID>>());
  const syncTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const snapshot = useRef<Snapshot | null>(null);
  const controller = useRef<AbortController | null>(null);
  const noticeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  function showNotice(message: string) {
    if (noticeTimer.current) clearTimeout(noticeTimer.current);
    setNotice(message);
    noticeTimer.current = setTimeout(() => setNotice(""), 6500);
  }
  function nextSnapshot(selected: Problem, source: string, selectedLanguage: Language = language): Snapshot {
    identity.current.revision++;
    const next = { ...identity.current, problem_id: selected.id, code: source, language: selectedLanguage };
    snapshot.current = next;
    return next;
  }
  function invalidateDiagnosis() {
    controller.current?.abort();
    controller.current = null;
    setResult(null);
    setDiagnosisError("");
    setLoading(false);
    setHintLoading(false);
  }
  function cancelSync() {
    if (syncTimer.current !== null) clearTimeout(syncTimer.current);
    syncTimer.current = null;
  }
  function sync(next: Snapshot, defer = false) {
    cancelSync();
    if (defer) {
      syncTimer.current = setTimeout(() => {
        if (sameSnapshot(next, snapshot.current)) sync(next);
      }, 240);
      return;
    }
    void api.sync(next).catch((reason) => {
      if (
        sameSnapshot(next, snapshot.current) &&
        !(reason instanceof ApiError && reason.status === 409)
      )
        showNotice(reason.message);
    });
  }
  function selectProblem(selected: Problem, selectedLanguage: Language = language, rewrite = false) {
    if (scratchChanged && !confirm("离开后将丢弃本次临时复写稿。请先下载，确定离开？")) return;
    const template = problemTemplate(selected, selectedLanguage);
    const source = rewrite ? template : drafts.open(selected.id, selectedLanguage, template);
    setRewriting(rewrite);
    thoughts.current.delete("temporary");
    setDraftStatus(drafts.status);
    execution.invalidate();
    setSeenHelp(false);
    invalidateDiagnosis();
    const next = nextSnapshot(selected, source, selectedLanguage);
    setProblem(selected);
    setCode(source);
    setLanguage(selectedLanguage);
    setPage("workbench");
    setMobilePanel("code");
    storePreference("lastProblem", selected.id);
    storePreference("lastLanguage", selectedLanguage);
    sync(next);
  }
  function updateCode(source: string, expectedProblem = problem?.id, expectedLanguage = language) {
    if (!problem || snapshot.current?.problem_id !== expectedProblem
      || snapshot.current?.language !== expectedLanguage || source === snapshot.current?.code) return;
    execution.invalidate();
    setSeenHelp(false);
    // Rehearsals are deliberately separate from the learner's original code.
    if (!rewriting) {
      drafts.edit(source);
      setDraftStatus(drafts.status);
    }
    // Only the network copy is coalesced.
    const invalidateNow = Boolean(controller.current || result || hintLoading);
    invalidateDiagnosis();
    const next = nextSnapshot(problem, source);
    setCode(source);
    sync(next, !invalidateNow);
  }
  function resolveDraft(keepPage: boolean) {
    if (!problem) return;
    const restored = drafts.resolve(keepPage, problemTemplate(problem, language));
    setDraftStatus(drafts.status);
    if (restored !== undefined && restored !== snapshot.current?.code) selectProblem(problem);
  }
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (drafts.inspect(event.key)) setDraftStatus(drafts.status);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [drafts]);
  useEffect(() => {
    if (!draftStatus.pending && !scratchChanged) return;
    const protect = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", protect);
    return () => window.removeEventListener("beforeunload", protect);
  }, [draftStatus.pending, scratchChanged]);
  async function refreshData() {
    try {
      const fresh = await api.bootstrap();
      setData(fresh);
    } catch (reason) {
      showNotice(
        reason instanceof Error ? reason.message : "学习进度暂时无法刷新。",
      );
    }
    setRefreshKey((value) => value + 1);
  }
  useEffect(() => {
    let active = true;
    api
      .bootstrap()
      .then((fresh) => {
        if (!active) return;
        setData(fresh);
        const preferredId = readPreference("lastProblem", 1);
        const selected =
          fresh.problems.find((item) => item.id === preferredId) ||
          fresh.problems[0];
        if (selected && !snapshot.current) selectProblem(selected);
      })
      .catch((reason) => {
        if (active) setBootError(reason.message);
      });
    return () => {
      active = false;
      controller.current?.abort();
      cancelSync();
      if (noticeTimer.current) clearTimeout(noticeTimer.current);
    };
    // Bootstrap is deliberately one-shot; later refreshes must never reinitialize a draft.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    storePreference("theme", theme);
  }, [theme]);
  useEffect(() => {
    storePreference("layout", layout);
  }, [layout]);
  useEffect(() => {
    storePreference("fontSize", fontSize);
  }, [fontSize]);
  useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (settingsOpen) setSettingsOpen(false);
      else if (libraryOpen) setLibraryOpen(false);
      else if (fullscreen) setFullscreen(false);
      else if (mode === "tablet" && tabletSide === "assistant") {
        focusAfterSplit.current = "assistant";
        setTabletSide("problem");
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [libraryOpen, settingsOpen, fullscreen, mode, tabletSide]);

  async function diagnose(mode: DiagnosisMode = "deepseek", question?: string) {
    if (!problem || !snapshot.current || controller.current) return;
    setFullscreen(false);
    if (!snapshot.current.code.trim()) {
      setDiagnosisError("请先写下代码，再获取 AI 提示。");
      setMobilePanel("assistant");
      setRightCollapsed(false);
      return;
    }
    cancelSync();
    invalidateDiagnosis();
    const captured = nextSnapshot(problem, snapshot.current.code);
    const pending = new AbortController();
    controller.current = pending;
    setLoading(true);
    setRightCollapsed(false);
    setMobilePanel("assistant");
    try {
      const candidate = await api.diagnose({
        ...captured, mode, execution_id: receipt, question: question?.trim() || undefined,
      }, pending.signal);
      if (!sameSnapshot(captured, snapshot.current)) return;
      const accepted = await api.accept(
        captured.workspace_id,
        candidate.request_id,
        captured.revision,
        pending.signal,
      );
      if (!sameSnapshot(captured, snapshot.current)) return;
      if (accepted.language !== undefined && accepted.language !== captured.language)
        throw new ApiError("诊断返回的语言与当前草稿不符，请重试。", 502);
      setResult(accepted);
      setSeenHelp(true);
      setRefreshKey((value) => value + 1);
    } catch (reason) {
      if (
        !sameSnapshot(captured, snapshot.current) ||
        (reason instanceof DOMException && reason.name === "AbortError")
      )
        return;
      setDiagnosisError(
        reason instanceof Error ? reason.message : "诊断失败，请稍后重试。",
      );
    } finally {
      if (controller.current === pending) controller.current = null;
      if (sameSnapshot(captured, snapshot.current)) setLoading(false);
    }
  }
  async function nextHint() {
    if (!result || !snapshot.current || hintLoading) return;
    const captured = { ...snapshot.current };
    setHintLoading(true);
    try {
      const revealed = await api.hint(
        captured.workspace_id,
        result.diagnosis_id,
        captured.revision,
        result.hint_level,
      );
      if (sameSnapshot(captured, snapshot.current)) {
        if (revealed.language !== undefined && revealed.language !== captured.language)
          throw new ApiError("诊断返回的语言与当前草稿不符，请重试。", 502);
        setResult(revealed);
        setRefreshKey((value) => value + 1);
      }
    } catch (reason) {
      if (sameSnapshot(captured, snapshot.current))
        showNotice(reason instanceof Error ? reason.message : "提示读取失败。");
    } finally {
      if (sameSnapshot(captured, snapshot.current)) setHintLoading(false);
    }
  }
  // A transport failure after a server write is ambiguous. Retain a distinct
  // idempotency key for each action so unrelated saves cannot disturb retries.
  function eventId(key: string) {
    const pending = retryIds.current;
    const id = pending.get(key) ?? crypto.randomUUID();
    pending.set(key, id);
    if (pending.size > 128) pending.delete(pending.keys().next().value!);
    return id;
  }
  async function recordReview(assessment: Assessment) {
    if (!snapshot.current || activityBusy) return false;
    const captured = { ...snapshot.current, execution_id: receipt };
    const key = [assessment, captured.revision, receipt].join("/");
    setActivityBusy(true);
    try {
      const saved = await api.review(captured, assessment, eventId(key));
      if (!saved.ok) throw new Error("复盘尚未保存，请重试。");
      retryIds.current.delete(key);
      setRefreshKey((n) => n + 1);
      showNotice("已保存复盘，可在学习路线查看复习日期。");
      return sameSnapshot(captured, snapshot.current);
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "复盘保存失败。");
      return false;
    } finally {
      setActivityBusy(false);
    }
  }
  async function recordSubmission() {
    if (activityBusy) return;
    if (!snapshot.current || !snapshot.current.code.trim()) {
      showNotice("请先编写代码，再记录本地提交。");
      return;
    }
    const captured = { ...snapshot.current };
    const key = ["submit", captured.revision, receipt].join("/");
    setActivityBusy(true);
    try {
      const saved = await api.submission({ ...captured, execution_id: receipt, submission_id: eventId(key) });
      if (!saved.ok) throw new Error("本地提交尚未保存，请重试。");
      retryIds.current.delete(key);
      showNotice(
        "已记录一次本地提交，学习活动已更新。此操作不代表 LeetCode 通过。",
      );
      await refreshData();
    } catch (reason) {
      showNotice(
        reason instanceof Error ? reason.message : "提交记录保存失败。",
      );
    } finally {
      setActivityBusy(false);
    }
  }
  async function markAccepted() {
    if (
      !problem || activityBusy ||
      !confirm(
        `你确认已使用 ${LANGUAGES[language].label} 在 LeetCode 官方提交这道题并通过吗？此状态为用户自报，不额外增加本地提交次数。`,
      )
    )
      return;
    const key = ["accepted", problem.id, language].join("/");
    setActivityBusy(true);
    try {
      const saved = await api.accepted(problem.id, language, eventId(key));
      if (!saved.ok) throw new Error("通过状态尚未保存，请重试。");
      retryIds.current.delete(key);
      showNotice("已记录用户自报的 LeetCode 通过状态。");
      await refreshData();
    } catch (reason) {
      showNotice(
        reason instanceof Error ? reason.message : "通过状态保存失败。",
      );
    } finally {
      setActivityBusy(false);
    }
  }
  function resetLayout() {
    setLayout(DEFAULT_LAYOUT);
    setDesktopLeftClosed(false);
    setDesktopRightClosed(false);
    setTabletSide("problem");
    setTestsCollapsed(false);
    setFullscreen(false);
    setFontSize(14);
    showNotice("已恢复默认工作台布局。");
  }

  const selectedIndex =
    data?.problems.findIndex((item) => item.id === problem?.id) ?? -1;
  const completed = data?.summary.completed_ids || [];
  const workbenchStyle = {
    "--left-size": `${layout.left}%`,
    "--right-size": `${layout.right}%`,
  } as CSSProperties;
  const activeCode = page === "workbench";

  return (
    <div className="app-shell">
      <header className="app-header">
        <button
          className="brand"
          onClick={() => setPage("workbench")}
          aria-label="AI Programming Tutor 工作台"
        >
          <span className="brand-mark">
            <Braces size={21} />
          </span>
          <span>
            AI <strong>Programming Tutor</strong>
          </span>
        </button>
        <nav className="main-nav" aria-label="主导航">
          <button
            aria-current={page === "workbench" ? "page" : undefined}
            className={page === "workbench" ? "active" : ""}
            onClick={() => setPage("workbench")}
          >
            <Code2 size={14} />
            工作台
          </button>
          <button
            aria-current={page === "route" ? "page" : undefined}
            className={page === "route" ? "active" : ""}
            onClick={() => setPage("route")}
          >
            <Route size={14} />
            学习路线
          </button>
          <button
            aria-current={page === "history" ? "page" : undefined}
            className={page === "history" ? "active" : ""}
            onClick={() => setPage("history")}
          >
            <History size={14} />
            学习记录
          </button>
        </nav>
        <div className="header-right">
          <span className="local-indicator">
            <span className="tiny-dot" />
            {data?.simulated_provider ? "模拟 AI · 验收环境" : "本地工作台"}
          </span>
          <button
            className="icon-button theme-toggle"
            aria-label={theme === "dark" ? "切换浅色主题" : "切换深色主题"}
            title={theme === "dark" ? "切换浅色主题" : "切换深色主题"}
            onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
          </button>
          <button
            className="icon-button"
            aria-label="打开工作台设置"
            title="工作台设置"
            onClick={() => setSettingsOpen(true)}
          >
            <Settings2 size={17} />
          </button>
          <a
            className="icon-button external-header"
            title="LeetCode 官方网站"
            href="https://leetcode.cn/problemset/"
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink size={16} />
          </a>

        </div>
      </header>
      {bootError ? (
        <main className="fatal-state">
          <LayoutDashboard size={34} />
          <h1>工作台暂时无法加载</h1>
          <p>{bootError}</p>
          <button
            className="secondary-button"
            onClick={() => location.reload()}
          >
            重新加载
          </button>
        </main>
      ) : !data || !problem ? (
        <main className="fatal-state">
          <LoaderCircle className="spin" size={28} />
          <p>正在准备你的编程工作台…</p>
        </main>
      ) : (
        <>
          <div className="workspace-toolbar">
            <div className="problem-navigation">
              <button
                className="library-trigger"
                aria-haspopup="dialog"
                aria-expanded={libraryOpen}
                onClick={() => setLibraryOpen(true)}
              >
                <ListFilter size={16} />
                <span>题库</span>
                <ChevronDown size={11} />
              </button>
              <span className="toolbar-divider" />
              <button
                className="icon-button"
                title="上一题"
                aria-label="上一题"
                disabled={selectedIndex <= 0}
                onClick={() => selectProblem(data.problems[selectedIndex - 1])}
              >
                <ChevronLeft size={17} />
              </button>
              <button
                className="icon-button"
                title="下一题"
                aria-label="下一题"
                disabled={
                  selectedIndex < 0 || selectedIndex >= data.problems.length - 1
                }
                onClick={() => selectProblem(data.problems[selectedIndex + 1])}
              >
                <ChevronRight size={17} />
              </button>
              <span className="problem-position" aria-label="当前题目在题库中的位置">
                {selectedIndex + 1} / {data.problems.length}
              </span>
              <span className="toolbar-problem-title" title={problem.title_zh}>
                {problem.id}. {problem.title_zh}
              </span>
              <span
                className={`difficulty ${problem.difficulty.toLowerCase()} toolbar-difficulty`}
              >
                {{ Easy: "简单", Medium: "中等", Hard: "困难" }[problem.difficulty]}
              </span>
            </div>
            <div className="toolbar-actions">
              {activeCode && (
                <>
                  <button
                    className="icon-button layout-reset"
                    title="恢复默认布局"
                    aria-label="恢复默认布局"
                    onClick={resetLayout}
                  >
                    <RotateCcw size={14} />
                  </button>
                  <button
                    className="secondary-button submission-button"
                    aria-label="记录提交"
                    title={receipt ? "记录提交并附上当前运行摘要" : "记录一次本地提交"}
                    disabled={activityBusy}
                    onClick={() => void recordSubmission()}
                  >
                    {activityBusy ? (
                      <LoaderCircle className="spin" size={14} />
                    ) : (
                      <GitCommitHorizontal size={14} />
                    )}
                    <span>记录提交</span>
                  </button>
                  {!data.simulated_provider && <span className="remote-cost" id="remote-cost">DeepSeek · 可能计费</span>}
                  <button
                    className="primary-button diagnose-button"
                    aria-describedby={data.simulated_provider ? undefined : "remote-cost"}
                    title={data.simulated_provider ? "使用测试响应" : "发送当前题目、代码和已关联的运行摘要至 DeepSeek，可能产生费用"}
                    disabled={loading}
                    onClick={() => void diagnose()}
                  >
                    {loading ? (
                      <LoaderCircle className="spin" size={14} />
                    ) : (
                      <Sparkles size={14} />
                    )}
                    <span>
                      {loading ? "分析中…" : result?.diagnosis.source === "deepseek" ? "重新诊断" : "AI 诊断"}
                      {!data.simulated_provider && <small className="mobile-cost" aria-hidden="true">可能计费</small>}
                    </span>
                  </button>
                </>
              )}
            </div>
          </div>
          {rewriting && <RewriteBanner problemId={problem.id} language={language} code={code}
            onReturn={() => selectProblem(problem, language)} onError={showNotice} />}
          {!rewriting && (draftStatus.conflict || draftStatus.blocked || draftStatus.pending > 0) && (
            <div className="storage-warning" role="alert">
              {draftStatus.conflict ? (
                <>
                  <span>另一页面已更改此草稿。自动保存已暂停，请先备份再选择版本。</span>
                  <button onClick={() => resolveDraft(false)}>载入浏览器版本</button>
                  <button onClick={() => resolveDraft(true)}>保留本页版本</button>
                </>
              ) : draftStatus.blocked ? (
                <>
                  <span>浏览器存储不可用。当前代码仍在页面中，请复制备份，刷新前勿关闭页面。</span>
                  {drafts.changed && <button onClick={() => resolveDraft(true)}>重试保存</button>}
                </>
              ) : <span>另有 {draftStatus.pending} 份草稿仅在本页，关闭前请备份。</span>}
              <button onClick={() => setSettingsOpen(true)}>备份草稿</button>
            </div>
          )}
          {activeCode ? (
            <div className="workspace-container">
              <div
                className={`workspace-grid ${leftCollapsed ? "left-collapsed" : ""} ${rightCollapsed ? "right-collapsed" : ""} ${fullscreen ? "fullscreen-mode" : ""} mobile-${mobilePanel}`}
                style={workbenchStyle}
                ref={workspace}
              >
                {leftCollapsed ? (
                  <button
                    className="collapsed-panel left-restore"
                    aria-label="展开题目面板"
                    data-side-toggle="problem"
                    onClick={() => toggleSide("problem", false)}
                  >
                    <PanelLeftOpen size={16} />
                    <span>题目描述</span>
                  </button>
                ) : (
                  <ProblemPanel
                    problem={problem}
                    language={language}
                    accepted={data.summary.completed_by_language?.[language]?.includes(problem.id) ?? false}
                    saving={activityBusy}
                    overallAccepted={completed.includes(problem.id)}
                    refreshKey={refreshKey}
                    onCollapse={() => toggleSide("problem", true)}
                    onRewrite={rewriting ? undefined : () => selectProblem(problem, language, true)}
                    onAccept={() => void markAccepted()}
                  />
                )}
                <SplitHandle
                  label="调整题目面板宽度"
                  value={layout.left}
                  onChange={(delta) =>
                    setLayout((previous) => ({
                      ...previous,
                      left: clamp(previous.left + delta, 18, 38),
                    }))
                  }
                />
                <CodePanel
                  problem={problem}
                  language={language}
                  onLanguage={(value) => {
                    if (value !== language) selectProblem(problem, value);
                  }}
                  code={code}
                  fontSize={fontSize}
                  fullscreen={fullscreen}
                  testHeight={layout.test}
                  testsCollapsed={testsCollapsed}
                  onCollapseTests={setTestsCollapsed}
                  rewriting={rewriting}
                  storageError={draftStatus.blocked || draftStatus.conflict}
                  execution={execution.state}
                  theme={theme}
                  capabilities={data.execution}
                  readiness={readiness}
                  onRun={(scope) => {
                    const current = snapshot.current;
                    if (current) void execution.run({ problem_id: current.problem_id,
                      language: current.language ?? "python", code: current.code, workspace_id: current.workspace_id },
                      scope === "local_tests" ? scope : "public_examples");
                  }}
                  onCode={(source) => updateCode(source, problem.id, language)}
                  onFontSize={setFontSize}
                  onFullscreen={() => { setMobilePanel("code"); setFullscreen((value) => !value); }}
                  onTestHeight={(delta) =>
                    setLayout((previous) => ({
                      ...previous,
                      test: clamp(previous.test + delta, 15, 55),
                    }))
                  }
                  onNotice={showNotice}
                />
                <SplitHandle
                  label="调整 AI 面板宽度"
                  value={layout.right}
                  onChange={(delta) =>
                    setLayout((previous) => ({
                      ...previous,
                      right: clamp(previous.right - delta, 20, 38),
                    }))
                  }
                />
                {rightCollapsed ? (
                  <button
                    className="collapsed-panel right-restore"
                    aria-label="展开 AI 面板"
                    data-side-toggle="assistant"
                    onClick={() => toggleSide("assistant", false)}
                  >
                    <PanelRightOpen size={16} />
                    <span>AI 辅导</span>
                  </button>
                ) : (
                  <AssistantPanel
                    key={thoughtKey}
                    initialThought={thoughts.current.get(thoughtKey)}
                    onThought={(text) => thoughts.current.set(thoughtKey, text)}
                    problem={problem}
                    language={language}
                    simulated={data.simulated_provider}
                    revision={snapshot.current?.revision}
                    activeRun={activeRun}
                    linkRun={linkRun}
                    onLink={setLinkRun}
                    onReview={recordReview}
                    reviewBusy={activityBusy}
                    onPlan={() => setPage("route")}
                    result={result}
                    seenHelp={seenHelp}
                    loading={loading}
                    hintLoading={hintLoading}
                    error={diagnosisError}
                    onDiagnose={(mode, question) => void diagnose(mode, question)}
                    onHint={() => void nextHint()}
                    onCollapse={() => toggleSide("assistant", true)}
                  />
                )}
              </div>
              <nav className="mobile-panel-nav" aria-label="工作台面板">
                <button
                  aria-pressed={mobilePanel === "problem"}
                  className={mobilePanel === "problem" ? "active" : ""}
                  onClick={() => {
                    setFullscreen(false);
                    setMobilePanel("problem");
                    setLeftCollapsed(false);
                  }}
                >
                  <BookOpen size={16} />
                  题目
                </button>
                <button
                  aria-pressed={mobilePanel === "code"}
                  className={mobilePanel === "code" ? "active" : ""}
                  onClick={() => setMobilePanel("code")}
                >
                  <Code2 size={16} />
                  代码
                </button>
                <button
                  aria-pressed={mobilePanel === "assistant"}
                  className={mobilePanel === "assistant" ? "active" : ""}
                  onClick={() => {
                    setFullscreen(false);
                    setMobilePanel("assistant");
                    setRightCollapsed(false);
                  }}
                >
                  <Sparkles size={16} />
                  AI 辅导
                </button>
              </nav>
            </div>
          ) : (
            <main className="page-container">
              {page === "route" ? (
                <Suspense fallback={<div className="fatal-state" role="status">正在读取学习路线…</div>}>
                  <ProgressPage refreshKey={refreshKey} data={data} onSelect={selectProblem}
                    onRewrite={(target, lang) => selectProblem(target, lang, true)} />
                </Suspense>
              ) : (
                <HistoryPage refreshKey={refreshKey} problems={data.problems} onSelect={selectProblem} />
              )}
            </main>
          )}
          <footer className="app-statusbar">
            <span>
              <span className="tiny-dot" />
              {data.simulated_provider ? "临时学习记录 · 模拟 AI" : activeCode ? "本地工作台" : "仅保存在本机"}
            </span>
            <span className="statusbar-right">
              <span className="status-shortcut">
                <Command size={10} />
                {rewriting ? "临时复写 · 请手动下载" : draftStatus.pending || draftStatus.conflict || draftStatus.blocked ? "草稿 · 请检查备份" : "本地草稿 · 自动保存"}
              </span>
              <span>{LANGUAGES[language].label}</span>
              <span>{receipt ? "已关联运行摘要" : "本地检查无需联网"}</span>
            </span>
          </footer>
          {libraryOpen && (
            <LibraryDrawer
              problems={data.problems}
              currentId={problem.id}
              completed={completed}
              onSelect={selectProblem}
              onClose={() => setLibraryOpen(false)}
            />
          )}
          {settingsOpen && (
            <SettingsDialog
              problemIds={data.problems.map((item) => item.id)}
              getUnsavedDrafts={() => drafts.exportBuffers(true)}
              getMemoryDrafts={() => drafts.exportBuffers(false)}
              onClose={() => setSettingsOpen(false)}
              onResetLayout={resetLayout}
              onImported={() => {
                if (!rewriting && !drafts.changed && snapshot.current?.problem_id === problem.id && snapshot.current.language === language)
                  selectProblem(problem, language);
              }}
            />
          )}
        </>
      )}
      {notice && (
        <div className="toast" role="status">
          <Check size={16} />
          <span>{notice}</span>
          <button
            className="icon-button"
            aria-label="关闭通知"
            onClick={() => setNotice("")}
          >
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
