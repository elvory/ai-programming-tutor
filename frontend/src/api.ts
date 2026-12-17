import type {
  Assessment,
  Bootstrap,
  DiagnosisRequest,
  EvidenceSnapshot,
  LearningProfile,
  DiagnosisResult,
  History,
  Language,
  Problem,
  Snapshot,
} from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  // Include the response body in the budget; fetch resolves on headers.
  // Do not automatically repeat writes or a potentially billable diagnosis.
  const limit = path === "/diagnoses" ? 45_000 : path === "/execution/run" ? 120_000 : 15_000;
  const cancel = new AbortController();
  const stopped = () => new DOMException("请求已取消", "AbortError");
  if (options.signal?.aborted) throw stopped();
  let interrupt!: (error: Error) => void;
  const canceled = new Promise<never>((_, reject) => { interrupt = reject; });
  const stop = () => { interrupt(stopped()); cancel.abort(); };
  const timer = setTimeout(() => {
    const message = path === "/diagnoses"
      ? "诊断等待超时，未自动重发。远程请求可能仍在处理，请稍后再试。"
      : path === "/execution/run"
        ? "等待运行结果超时。请先确认本地执行服务状态，再手动重试。"
        : options.method === "POST" && path !== "/workspace/sync"
          ? "本地请求超时，保存状态未确认。请先检查学习记录，再手动重试。"
          : "本地服务响应超时，请检查服务状态后重试。";
    interrupt(new ApiError(message, 408));
    cancel.abort();
  }, limit);
  options.signal?.addEventListener("abort", stop, { once: true });
  try {
    return await Promise.race([readResponse<T>(path, { ...options, signal: cancel.signal }), canceled]);
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener("abort", stop);
  }
}

async function readResponse<T>(path: string, options: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...options.headers },
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new ApiError(
      "无法连接本地服务，请确认 Python 后端正在运行。草稿已保留。",
      0,
    );
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as { detail: unknown }).detail
        : null;
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : "操作未完成，请检查输入或稍后重试。",
      response.status,
    );
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    throw new ApiError("本地服务返回了不完整或不匹配的结果，请重试。", 502);
  }
  return body as T;
}
const post = <T>(path: string, body: unknown, signal?: AbortSignal) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body), signal });
function verifyDiagnosis(result: DiagnosisResult, level: number, id?: string) {
  const data = result.diagnosis;
  const nonempty = (value: unknown) => typeof value === "string" && !!value.trim();
  const optional = (value: unknown) => value == null || typeof value === "string";
  if (!nonempty(result.diagnosis_id) || (id !== undefined && id !== result.diagnosis_id)
      || result.hint_count !== 3 || result.hint_level !== level || !data
      || !Array.isArray(data.hints) || data.hints.length !== level || !data.hints.every(nonempty)
      || !["deepseek", "rules"].includes(data.source)
      || ![data.error_type, data.knowledge, data.analysis, data.source].every(nonempty)
      || ![result.warning, data.caution, data.execution?.focus].every(optional)) {
    throw new ApiError("诊断或提示等级与当前请求不符，请重新诊断。", 502);
  }
  return result;
}

async function save<T extends { ok: boolean }>(path: string, body: unknown): Promise<T> {
  const result = await post<T>(path, body);
  if (result.ok !== true)
    throw new ApiError("服务未确认保存。请先检查学习记录，再手动重试。", 502);
  return result;
}
export const api = {
  bootstrap: async (): Promise<Bootstrap> => {
    type Route = { id: number; title: string; problems: (number | Problem)[] };
    const data = await request<Omit<Bootstrap, "route"> & { route: Route[] }>("/bootstrap?compact=true");
    const invalid = () => new ApiError("题库或学习路线数据异常，请检查服务端配置。", 502);
    if (!Array.isArray(data.problems) || !data.problems.length || !Array.isArray(data.route)
        || !Array.isArray(data.summary?.completed_ids) || !Array.isArray(data.heatmap)) throw invalid();
    const catalog = new Map(data.problems.map((p) => [p.id, p]));
    if (catalog.size !== data.problems.length) throw invalid();
    // Accept older servers that include full problems in their routes.
    const route = data.route.map((stage) => {
      if (!Array.isArray(stage.problems)) throw invalid();
      return { ...stage, problems: stage.problems.map((ref) => {
        const item = catalog.get(typeof ref === "number" ? ref : ref?.id);
        if (!item) throw invalid();
        return item;
      }) };
    });
    return { ...data, route };
  },
  health: (signal?: AbortSignal) => request<{
    execution_available: boolean; execution: { reason: string | null };
  }>("/health", { cache: "no-store", signal }),
  learning: async (signal?: AbortSignal) => {
    const profile = await request<LearningProfile>("/learning", { signal });
    if (!Array.isArray(profile.review_plan) || !Array.isArray(profile.local_outcomes)
        || !Array.isArray(profile.signals) || !profile.hint_levels)
      throw new ApiError("学习记录格式异常，请检查本地数据。", 502);
    return profile;
  },
  problems: (
    query: string,
    difficulty: string,
    tags: string[],
    signal?: AbortSignal,
  ) => {
    const params = new URLSearchParams();
    if (query) params.set("query", query);
    if (difficulty) params.set("difficulty", difficulty);
    tags.forEach((tag) => params.append("tags", tag));
    return request<{ problems: Problem[] }>(`/problems?${params}`, { signal });
  },
  history: (problemId?: number) =>
    request<History>(`/history${problemId ? `?problem_id=${problemId}` : ""}`),
  sync: (snapshot: Snapshot) =>
    post<{ revision: number; problem_id: number }>("/workspace/sync", snapshot),
  diagnose: async (snapshot: DiagnosisRequest, signal?: AbortSignal) => {
    const candidate = await post<{ request_id: string; revision: number }>(
      "/diagnoses",
      snapshot,
      signal,
    );
    if (candidate.revision !== snapshot.revision || typeof candidate.request_id !== "string"
        || !candidate.request_id.trim())
      throw new ApiError("诊断与当前草稿版本不符，请重试。", 502);
    return candidate;
  },
  accept: async (
    workspace_id: string,
    request_id: string,
    revision: number,
    signal?: AbortSignal,
  ) =>
    verifyDiagnosis(await post<DiagnosisResult>(
      "/diagnoses/accept",
      { workspace_id, request_id, revision },
      signal,
    ), 1),
  hint: async (
    workspace_id: string,
    diagnosis_id: string,
    revision: number,
    expected_hint_level: number,
  ) =>
    verifyDiagnosis(await post<DiagnosisResult>("/hints", {
      workspace_id,
      diagnosis_id,
      revision,
      expected_hint_level,
    }), Math.min(3, expected_hint_level + 1), diagnosis_id),
  review: (snapshot: EvidenceSnapshot, assessment: Assessment, event_id = crypto.randomUUID()) =>
    save<{ ok: boolean; assessment: Assessment; timestamp: string }>("/reviews", {
      ...snapshot, assessment, event_id,
    }),
  submission: (snapshot: EvidenceSnapshot & { submission_id?: string }) =>
    save<{ ok: boolean }>("/submissions", {
      ...snapshot,
      submission_id: snapshot.submission_id ?? crypto.randomUUID(),
    }),
  accepted: (problem_id: number, language: Language = "python", event_id = crypto.randomUUID()) =>
    save<{ ok: boolean }>("/accepted", {
      problem_id,
      language,
      confirmed: true,
      event_id,
    }),
};
