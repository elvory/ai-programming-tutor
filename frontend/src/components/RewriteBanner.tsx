import { Download, Undo2 } from "lucide-react";
import { LANGUAGES } from "../languages";
import type { Language } from "../types";

export function RewriteBanner({ problemId, language, code, onReturn, onError }: {
  problemId: number;
  language: Language;
  code: string;
  onReturn: () => void;
  onError: (message: string) => void;
}) {
  function download() {
    try {
      const url = URL.createObjectURL(new Blob([code], { type: "text/plain;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "practice-" + problemId + "." + LANGUAGES[language].extension;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      onError("下载失败，请在编辑器中复制本次复写稿。");
    }
  }

  return <aside className="rewrite-banner" aria-label="临时复写">
    <span><strong>单独复写</strong> · 原稿不变，离开前请下载。</span>
    <button onClick={download}><Download size={14} />下载复写稿</button>
    <button onClick={onReturn}><Undo2 size={14} />返回原稿</button>
  </aside>;
}
