import { useRef, useState } from "react";
import { Download, FolderInput, RotateCcw, ShieldCheck, X } from "lucide-react";
import { exportDrafts, importDrafts } from "../storage";

import { useDialogFocus } from "../useDialogFocus";

interface Props {
  problemIds: number[];
  onClose: () => void;
  onImported: () => void;
  onResetLayout: () => void;
  getUnsavedDrafts: () => Record<string, string>;
  getMemoryDrafts: () => Record<string, string>;
}
export function SettingsDialog({
  problemIds,
  onClose,
  onImported,
  onResetLayout,
  getUnsavedDrafts,
  getMemoryDrafts,
}: Props) {
  const dialog = useDialogFocus();
  const input = useRef<HTMLInputElement>(null);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  function download(memoryOnly = false) {
    try {
      const storage = memoryOnly ? { getItem: () => null } as unknown as Storage : localStorage;
      const url = URL.createObjectURL(
        new Blob([exportDrafts(problemIds, storage, memoryOnly ? getMemoryDrafts() : getUnsavedDrafts())], {
          type: "application/json;charset=utf-8",
        }),
      );
      const link = document.createElement("a");
      link.href = url;
      const localDate = new Date().toLocaleDateString("sv-SE", {
        timeZone: "Asia/Shanghai",
      });
      link.download = `ai-tutor-${memoryOnly ? "memory-drafts-partial" : "drafts"}-${localDate}.json`;
      link.click();
      URL.revokeObjectURL(url);
      setMessage(memoryOnly ? "已导出当前页面访问过的草稿。这是部分备份，不包含仅保存在浏览器、当前页面尚未读取的草稿。" : "草稿备份已导出。");
      setFailed(false);
    } catch {
      setMessage("无法读取全部浏览器草稿。可使用「导出当前会话草稿」备份页面内仍可访问的部分代码，或直接复制当前代码。");
      setFailed(true);
    }
  }
  return (
    <div
      className="dialog-backdrop centered"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className="settings-dialog"
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-label="工作台设置"
      >
        <header>
          <div>
            <strong>工作台设置</strong>
            <p>备份本地草稿与调整布局。</p>
          </div>
          <button
            className="icon-button"
            aria-label="关闭设置"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>
        <div className="settings-body">
          <div className="settings-section-title">草稿备份与迁移</div>
          <p>
            草稿按题目与语言独立保存在当前浏览器，刷新与切页后可以恢复。清除浏览器数据前，请先导出备份。
          </p>
          <div className="settings-actions">
            <button className="secondary-button" onClick={() => download()}>
              <Download size={15} />
              导出全部草稿
            </button>
            <button className="secondary-button" onClick={() => download(true)}>
              <Download size={15} />
              导出当前会话草稿（部分备份）
            </button>
            <button
              className="secondary-button"
              onClick={() => input.current?.click()}
            >
              <FolderInput size={15} />
              导入草稿 JSON
            </button>
          </div>
          <input
            ref={input}
            type="file"
            accept="application/json,.json"
            hidden
            aria-label="导入草稿文件"
            onChange={async (event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              try {
                if (file.size > 16 * 1024 * 1024) throw new Error("备份超过 16 MiB，请分批导入。");
                const result = importDrafts(
                  await file.text(),
                  problemIds,
                  localStorage,
                  getUnsavedDrafts(),
                );
                setMessage(
                  `已导入 ${result.imported} 份草稿；${result.conflicts} 份同题同语言已有草稿保留不变${result.ignored ? `，${result.ignored} 份不在当前题库中已忽略` : ""}。`,
                );
                setFailed(false);
                onImported();
              } catch (error) {
                setMessage(
                  error instanceof Error ? error.message : "草稿导入失败。",
                );
                setFailed(true);
              }
              event.target.value = "";
            }}
          />
          <div className="migration-note">
            <ShieldCheck size={18} />
            <p>
              从旧版 Streamlit
              迁移：先在旧练习页展开「导出当前会话草稿到新版工作台」并导出，再在此导入。旧格式归入 Python 3，同题同语言已有草稿不会被覆盖。
            </p>
          </div>
          {message && (
            <div
              className={failed ? "inline-error" : "inline-success"}
              role="status"
            >
              {message}
            </div>
          )}
          <div className="settings-section-title">工作台布局</div>
          <p>主题、面板宽度、测试区高度和字号会保存在浏览器。按 Esc 可退出全屏。</p>
          <details className="shortcut-reference">
            <summary>编辑器快捷键</summary>
            <dl>
              <dt><kbd>Ctrl + M</kbd></dt><dd>切换 Tab 缩进或移出编辑器</dd>
              <dt><kbd>Ctrl + 空格</kbd></dt><dd>打开本地代码补全</dd>
              <dt><kbd>Ctrl + /</kbd></dt><dd>切换行注释</dd>
              <dt><kbd>Ctrl + F</kbd></dt><dd>查找当前代码</dd>
              <dt><kbd>Ctrl + Enter</kbd></dt><dd>运行公开示例</dd>
              <dt><kbd>Ctrl + Shift + Enter</kbd></dt><dd>运行本地测试</dd>
            </dl>
            <p>运行需要已适配的 Python 题目和就绪的 Docker 隔离环境。</p>
          </details>
          <button className="secondary-button" onClick={onResetLayout}>
            <RotateCcw size={15} />
            恢复默认布局
          </button>
        </div>
      </section>
    </div>
  );
}
