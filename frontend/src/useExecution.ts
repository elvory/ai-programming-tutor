import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";
import { getExecutionSession, runExecution } from "./executionApi";
import type { ExecutionScope, ExecutionSession, ExecutionViewState } from "./executionTypes";
import type { Language } from "./types";

interface Source { problem_id: number; language: Language; code: string; workspace_id?: string }

export function useExecution() {
  const [state, setState] = useState<ExecutionViewState>({ busy: false, result: null, error: "", stale: false });
  const access = useRef<ExecutionSession | null>(null);
  const busy = useRef(false);
  const sourceEpoch = useRef(0);
  const generation = useRef(0);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; sourceEpoch.current++; access.current = null; };
  }, []);

  // Explicit intent changes protect A -> B -> A even within a single React batch.
  // This counter is independent of AI's revision and never changes draft storage.
  const invalidate = useCallback(() => {
    sourceEpoch.current++;
    setState((previous) => ({ busy: busy.current, result: null, error: "",
      stale: previous.busy || previous.result !== null || previous.stale }));
  }, []);

  const run = useCallback(async (source: Source, scope: ExecutionScope = "public_examples") => {
    if (busy.current) return;
    if (source.language !== "python" || !source.code.trim()) {
      setState({ busy: false, result: null, stale: false, error: "请先选择 Python 并填写代码。" });
      return;
    }
    busy.current = true; // Synchronous guard, before React updates the button.
    const epoch = sourceEpoch.current;
    const runGeneration = ++generation.current;
    const current = () => mounted.current && sourceEpoch.current === epoch && generation.current === runGeneration;
    setState({ busy: true, scope, result: null, error: "", stale: false });
    try {
      const request_id = crypto.randomUUID();
      const payload = { problem_id: source.problem_id, language: "python" as const, code: source.code,
        request_id, workspace_id: source.workspace_id, scope };
      const session = access.current ?? await getExecutionSession();
      if (!current()) return;
      const capabilities = session.capabilities;
      if (!capabilities.enabled) throw new Error("本机执行服务尚未启用，请启动支持执行的后端后重试。");
      if (!(capabilities.problem_ids ?? [1]).includes(source.problem_id)
          || !(capabilities.scopes ?? ["public_examples"]).includes(scope))
        throw new Error("当前题目尚未支持这组用例，请刷新后重试。");
      access.current = session;
      // There is no server cancellation. An edit only invalidates the displayed outcome.
      // Keep the slot busy until the original request actually settles.
      const result = await runExecution(payload, session.token);
      if (result.request_id !== request_id || result.problem_id !== payload.problem_id || result.language !== payload.language
          || result.judge.scope !== scope
          || (scope === "local_tests" && result.judge.total !== capabilities.case_counts?.[source.problem_id]))
        throw new Error("执行结果与当前请求不匹配，请重新运行。");
      if (current()) setState({ busy: true, scope, result, error: "", stale: false });
    } catch (reason) {
      if (reason instanceof ApiError && (reason.status === 401 || reason.status === 403)) access.current = null;
      if (current()) setState({ busy: true, result: null, stale: false,
        error: reason instanceof Error ? reason.message : "运行未能完成，请重试。" });
    } finally {
      busy.current = false;
      if (mounted.current) setState((previous) => ({ ...previous, busy: false }));
    }
  }, []);
  return { state, run, invalidate };
}
