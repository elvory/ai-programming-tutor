import { useEffect, useState } from "react";
import { api } from "./api";
import type { ExecutionCapabilities } from "./executionTypes";

const messages: Record<string, string> = {
  UNSUPPORTED_ORIGIN: "此地址无法使用执行接口，请通过 127.0.0.1:8000 打开工作台。",
  IMAGE_UNAVAILABLE: "未找到本地运行镜像，请检查 Docker 配置。",
  UNSAFE_DOCKER_ENGINE: "Docker 未满足隔离要求，本次执行已停用。",
  CLEANUP_UNCONFIRMED: "容器回收未确认，执行已暂停。请检查本机 Docker。",
  DOCKER_NOT_INSTALLED: "未找到 Docker 命令。仍可在 Python 下使用本地检查。",
  PROBE_IN_PROGRESS: "服务正在检查执行环境，稍后可再试。",
};

/** Bootstrap describes the catalog. Only the health endpoint can report current readiness. */
export function useReadiness(capabilities?: ExecutionCapabilities) {
  const enabled = capabilities?.enabled;
  const [version, setVersion] = useState(0);
  const [probe, setProbe] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    setProbe(null);
    const request = new AbortController();
    api.health(request.signal).then((report) => {
      if (!request.signal.aborted) {
        setProbe(report.execution_available === true ? "" : messages[report.execution?.reason ?? ""] ??
          "无法连接本机 Docker。启动后可重新检查。");
      }
    }).catch(() => {
      if (!request.signal.aborted) setProbe("暂时无法检查执行服务。请确认后端正在运行。");
    });
    return () => request.abort();
  }, [enabled, version]);
  const message = enabled === undefined ? "" : enabled === false
    ? (capabilities?.configuration_valid === false ? "执行配置无效，请检查后端设置。"
      : "Docker 执行未启用。可先用本地检查，启用方法见 README。")
    : (probe ?? "正在检查本机 Docker…");
  return { message, retry: enabled && probe ? () => setVersion((n) => n + 1) : undefined };
}
