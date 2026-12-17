import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Language, Problem } from "../types";

vi.mock("../useLocalEditor", () => ({
  useLocalEditor: () => ({ language, path, value, onChange }: { language: string; path: string; value: string; onChange: (value: string) => void }) => (
    <textarea aria-label="Monaco adapter" data-language={language} data-path={path} value={value} onChange={(event) => onChange(event.target.value)} />
  ),
}));
import { CodePanel } from "./CodePanel";

const problem = {
  id: 1,
  python_template: "Python template",
  templates: { python: "Python template", java: "Java template", c: "C template", cpp: "C++ template" },
  examples: [{ input: "nums=[1,2]", output: "[0,1]" }],
} as Problem;
function props(language: Language) {
  return { problem, language, code: "draft", fontSize: 14, fullscreen: false, testHeight: 27, storageError: false,
    onCode: vi.fn(), onLanguage: vi.fn(), onRun: vi.fn(), onFontSize: vi.fn(), onFullscreen: vi.fn(), onTestHeight: vi.fn(), onNotice: vi.fn() };
}
afterEach(cleanup);
describe("four-language Monaco adapter", () => {
  it("passes the active language and a distinct model path without changing the draft", () => {
    const initial = props("python");
    const view = render(<CodePanel {...initial} />);
    fireEvent.change(screen.getByLabelText("编程语言"), { target: { value: "java" } });
    expect(initial.onLanguage).toHaveBeenCalledWith("java");
    for (const language of ["python", "java", "c", "cpp"] as const) {
      view.rerender(<CodePanel {...props(language)} />);
      expect(screen.getByLabelText("编程语言")).toHaveValue(language);
      expect(screen.getByLabelText("Monaco adapter")).toHaveAttribute("data-language", language);
      expect(screen.getByLabelText("Monaco adapter").getAttribute("data-path")).toContain(`problem-1-${language}.`);
      expect(screen.getByLabelText("Monaco adapter")).toHaveValue("draft");
    }
  });
  it("resets only the active language to its corresponding template after confirmation", () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const current = props("cpp");
    render(<CodePanel {...current} />);
    fireEvent.click(screen.getByRole("button", { name: "重置代码" }));
    expect(current.onCode).toHaveBeenCalledWith("C++ template");
    expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining("C++"));
  });
  it("explains unsupported execution without reporting test success", () => {
    render(<CodePanel {...props("c")} />);
    fireEvent.click(screen.getByRole("button", { name: "测试结果" }));
    expect(screen.getByText("当前语言或题目尚未开放执行")).toBeVisible();
    expect(screen.getByText(/暂仅开放 Python/)).toBeVisible();
    expect(screen.queryByText("Accepted")).not.toBeInTheDocument();
  });
  it("opens only Python Two Sum and prevents empty or busy execution", () => {
    const initial = props("python");
    const view = render(<CodePanel {...initial} />);
    expect(screen.getByRole("button", { name: "运行公开示例" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "运行公开示例" }));
    expect(initial.onRun).toHaveBeenCalledOnce();
    for (const language of ["java", "c", "cpp"] as const) {
      view.rerender(<CodePanel {...props(language)} />);
      expect(screen.getByRole("button", { name: "运行公开示例" })).toBeDisabled();
    }
    view.rerender(<CodePanel {...initial} problem={{ ...problem, id: 217 }} />);
    expect(screen.getByRole("button", { name: "运行公开示例" })).toBeDisabled();
    view.rerender(<CodePanel {...initial} code=" " />);
    expect(screen.getByRole("button", { name: "运行公开示例" })).toBeDisabled();
    view.rerender(<CodePanel {...initial} execution={{ busy: true, result: null, error: "", stale: false }} />);
    const run = screen.getByRole("button", { name: "运行公开示例" });
    expect(run).toBeDisabled();
    fireEvent.click(run);
    expect(initial.onRun).toHaveBeenCalledOnce();
    expect(screen.getByText("正在运行公开示例…")).toBeVisible();
  });
  it("reveals execution failures automatically in the result tab", () => {
    const initial = props("python");
    const view = render(<CodePanel {...initial} />);
    expect(screen.queryByRole("region", { name: "代码执行结果" })).not.toBeInTheDocument();
    view.rerender(<CodePanel {...initial} execution={{ busy: false, result: null, error: "执行服务尚未启用", stale: false }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("执行服务尚未启用");
    expect(screen.getByText("运行未完成")).toBeVisible();
  });
});

it("uses server-provided case counts, keyboard commands and readiness", () => {
  const initial = props("python");
  const current = { ...initial, problem: { ...problem, id: 217 }, capabilities: {
    enabled: true, problem_ids: [217], engine_verified: false, configuration_valid: true,
    languages: ["python"], scopes: ["public_examples", "local_tests"] as ("public_examples" | "local_tests")[],
    case_counts: { "217": 4 }, judging_scope: "public_examples" as const, official_accepted: false as const,
    max_concurrent: 1, note: "local",
  } };
  const view = render(<CodePanel {...current} />);
  const button = screen.getByRole("button", { name: "运行本地测试" });
  expect(button).toBeEnabled();
  expect(button).toHaveTextContent("4");
  fireEvent.click(button);
  fireEvent.keyDown(screen.getByLabelText("Monaco adapter"), { key: "Enter", ctrlKey: true });
  fireEvent.keyDown(screen.getByLabelText("Monaco adapter"), { key: "Enter", shiftKey: true, metaKey: true });
  expect(initial.onRun.mock.calls).toEqual([["local_tests"], ["public_examples"], ["local_tests"]]);
  view.rerender(<CodePanel {...current} readiness={{ message: "Docker 未连接" }} />);
  expect(button).toBeDisabled();
  expect(screen.getByText("Docker 未连接")).toBeVisible();
});

it("never changes a read-only draft through reset, reindent, or editor callbacks", () => {
  const current = props("java");
  render(<CodePanel {...current} />);
  fireEvent.change(screen.getByLabelText("编辑模式"), { target: { value: "readonly" } });
  expect(screen.getByRole("button", { name: "重置代码" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "整理缩进" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Monaco adapter"), { target: { value: "unexpected" } });
  expect(current.onCode).not.toHaveBeenCalled();
});

it("makes test details recoverable and opens them when the next result arrives", () => {
  const current = { ...props("python"), testsCollapsed: true, onCollapseTests: vi.fn() };
  const view = render(<CodePanel {...current} />);
  expect(screen.getByText("示例输入")).not.toBeVisible();
  expect(screen.getByRole("button", { name: "展开测试面板" })).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(screen.getByRole("button", { name: "测试用例" }));
  expect(current.onCollapseTests).toHaveBeenCalledWith(false);
  current.onCollapseTests.mockClear();
  view.rerender(<CodePanel {...current} execution={{ busy: true, result: null, error: "", stale: false }} />);
  expect(current.onCollapseTests).toHaveBeenCalledWith(false);
  expect(screen.getByRole("button", { name: "测试结果" })).toHaveAttribute("aria-pressed", "true");
});

it("does not infer or rewrite Python block structure", () => {
  const current = { ...props("python"), code: "if ready:\n    pass\n" };
  render(<CodePanel {...current} />);
  fireEvent.click(screen.getByRole("button", { name: "整理缩进" }));
  expect(current.onNotice).toHaveBeenCalledWith(expect.stringContaining("没有需要转换"));
  expect(current.onCode).not.toHaveBeenCalled();
});

it("explains the optional Python tab conversion and respects cancellation", () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const current = { ...props("python"), code: "if ready:\n\tpass\n" };
  render(<CodePanel {...current} />);
  fireEvent.click(screen.getByRole("button", { name: "整理缩进" }));
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Ctrl + Z"));
  expect(current.onCode).not.toHaveBeenCalled();
});

it("can turn Tab navigation on and off without editing any code", () => {
  const current = props("cpp");
  render(<CodePanel {...current} />);
  const toggle = screen.getByRole("button", { name: "按 Tab 移出编辑器" });
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed", "false");
  expect(current.onCode).not.toHaveBeenCalled();
});
