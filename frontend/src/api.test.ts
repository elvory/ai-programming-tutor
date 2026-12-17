import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";

afterEach(() => vi.unstubAllGlobals());

const next = {
  diagnosis_id: "diagnosis-one", hint_level: 2, hint_count: 3,
  diagnosis: { error_type: "边界", knowledge: "下标", source: "rules",
    analysis: "第三级后显示", hints: ["先预测", "再手算"] },
};
describe("local Python API boundary", () => {
  it("sends a snapshot unchanged and includes the currently viewed level in hint requests", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ request_id: "one", revision: 7 }),
      });
    vi.stubGlobal("fetch", fetch);
    const snapshot = {
      workspace_id: "workspace",
      problem_id: 1,
      code: "# 中文\npass",
      revision: 7,
    };
    await api.diagnose(snapshot);
    expect(fetch).toHaveBeenCalledWith(
      "/api/diagnoses",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(snapshot),
      }),
    );
    fetch.mockResolvedValueOnce({ ok: true, status: 200, json: async () => next });
    await api.hint("workspace", "diagnosis-one", 7, 1);
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
      workspace_id: "workspace",
      diagnosis_id: "diagnosis-one",
      revision: 7,
      expected_hint_level: 1,
    });
  });
  it("preserves server error messages and status without treating them as a diagnosis", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue({
          ok: false,
          status: 502,
          json: async () => ({ detail: "DeepSeek 余额不足" }),
        }),
    );
    await expect(api.bootstrap()).rejects.toEqual(
      expect.objectContaining({ message: "DeepSeek 余额不足", status: 502 }),
    );
  });
  it("reports an unavailable backend clearly and never retries automatically", async () => {
    const fetch = vi
      .fn()
      .mockRejectedValue(new TypeError("internal transport details"));
    vi.stubGlobal("fetch", fetch);
    await expect(api.bootstrap()).rejects.toBeInstanceOf(ApiError);
    expect(fetch).toHaveBeenCalledOnce();
  });
});

it("resolves compact routes against canonical problems and rejects dangling IDs", async () => {
  const data = { problems: [{ id: 1 }, { id: 2 }], summary: { completed_ids: [] },
    heatmap: [], route: [{ id: 1, title: "one", problems: [2, 1] }] };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => data }));
  const first = await api.bootstrap();
  expect(first.route[0].problems[0]).toBe(first.problems[1]);
  data.route[0].problems = [999];
  await expect(api.bootstrap()).rejects.toThrow("学习路线数据异常");
});

it("rejects a candidate from an earlier revision before confirmation", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ revision: 1, request_id: "a" }) }));
  await expect(api.diagnose({ workspace_id: "w", problem_id: 1, code: "x", revision: 2 }))
    .rejects.toThrow("版本不符");
});

it("rejects unexpected hints, changes of identity and jumps in level", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => next }));
  await expect(api.accept("w", "r", 1)).rejects.toThrow("提示等级");
  await expect(api.hint("w", "another", 1, 1)).rejects.toThrow("提示等级");
  await expect(api.hint("w", "diagnosis-one", 1, 2)).rejects.toThrow("提示等级");
  const extra = { ...next, diagnosis: { ...next.diagnosis, hints: ["1", "2", "3"] } };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => extra }));
  await expect(api.hint("w", "diagnosis-one", 1, 1)).rejects.toThrow("提示等级");
});

it("rejects malformed success responses", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => null }));
  await expect(api.bootstrap()).rejects.toBeInstanceOf(ApiError);
  await expect(api.learning()).rejects.toBeInstanceOf(ApiError);
});

describe("end-to-end browser deadlines", () => {
  afterEach(() => vi.useRealTimers());
  it.each(["request", "body"])("aborts a hanging %s and never repeats a diagnosis", async (part) => {
    vi.useFakeTimers();
    const forever = new Promise<never>(() => {});
    const send = vi.fn().mockReturnValue(part === "request" ? forever : Promise.resolve({ ok: true, json: () => forever }));
    vi.stubGlobal("fetch", send);
    const request = api.diagnose({ workspace_id: "w", revision: 3, problem_id: 1, code: "sample" });
    let failure: unknown;
    void request.catch((reason) => { failure = reason; });
    await vi.advanceTimersByTimeAsync(46_000);
    expect(failure).toMatchObject({ status: 408, message: expect.stringContaining("超时") });
    expect(send.mock.calls[0][1].signal.aborted).toBe(true);
    expect(send).toHaveBeenCalledOnce();
    expect(vi.getTimerCount()).toBe(0);
  });
  it("distinguishes user cancellation from deadlines even while parsing", async () => {
    vi.useFakeTimers();
    const stop = new AbortController();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: () => new Promise(() => {}) }));
    let failure: unknown;
    void api.learning(stop.signal).catch((reason) => { failure = reason; });
    await vi.advanceTimersByTimeAsync(10);
    stop.abort();
    await vi.advanceTimersByTimeAsync(1);
    expect(failure).toMatchObject({ name: "AbortError" });
    expect(vi.getTimerCount()).toBe(0);
  });
});

it("rejects a result with an unrecognized provider rather than relabeling it", async () => {
  const bad = { ...next, diagnosis: { ...next.diagnosis, source: "unknown" } };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => bad }));
  await expect(api.hint("w", "diagnosis-one", 2, 1)).rejects.toBeInstanceOf(ApiError);
});

it("does not treat a string-valued success response as a saved activity", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ok: "false" }) }));
  await expect(api.accepted(1, "python")).rejects.toBeInstanceOf(ApiError);
});
