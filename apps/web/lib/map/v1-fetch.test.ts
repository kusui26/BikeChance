import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import { failureText, textsOf } from "./copies";
import { getV1 } from "./v1-fetch";

const schema = z.object({ count: z.number() });
const never = new AbortController().signal;

const answer = (body: unknown, status = 200): Response =>
  new Response(typeof body === "string" ? body : JSON.stringify(body), { status });

const stub = (make: () => Promise<Response>) => {
  const spy = vi.fn(make);
  vi.stubGlobal("fetch", spy);
  return spy;
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("`/v1` を読む口", () => {
  it("形を確かめてから返す", async () => {
    const spy = stub(async () => answer({ count: 3 }));
    expect(await getV1("/v1/meta", schema, never)).toEqual({ ok: true, value: { count: 3 } });
    expect(spy.mock.calls[0]).toEqual([
      "/v1/meta",
      expect.objectContaining({ headers: { Accept: "application/json" } }),
    ]);
  });

  it("形が違えば、値を使わない", async () => {
    stub(async () => answer({ count: "3" }));
    expect(await getV1("/v1/meta", schema, never)).toEqual({
      ok: false,
      failure: { kind: "malformed" },
    });
    stub(async () => answer("<html>"));
    expect(await getV1("/v1/meta", schema, never)).toEqual({
      ok: false,
      failure: { kind: "malformed" },
    });
  });

  it("断られたら、サーバーの理由と種類を運ぶ", async () => {
    const problem = {
      type: "/problems/arrival-out-of-range",
      title: "x",
      status: 400,
      detail: "到着が、予測できる範囲を超えています。",
      code: "arrival_out_of_range",
    };
    stub(async () => answer(problem, 400));
    const result = await getV1("/v1/trip-check", schema, never);
    if (result.ok || result.failure === null) throw new Error("失敗を期待した");
    expect(failureText(result.failure, textsOf("ja"))).toBe(problem.detail);
    expect(failureText(result.failure, textsOf("en"))).toContain("5 minutes to 3 hours");
  });

  it("理由の無い失敗と、混み合っているとき", async () => {
    stub(async () => answer("oops", 503));
    expect(await getV1("/v1/meta", schema, never)).toEqual({
      ok: false,
      failure: { kind: "server", status: 503, detail: null, code: null },
    });
    stub(async () => answer("", 429));
    expect(await getV1("/v1/meta", schema, never)).toEqual({
      ok: false,
      failure: { kind: "rate_limited" },
    });
  });

  it("つながらない", async () => {
    stub(() => Promise.reject(new TypeError("Failed to fetch")));
    expect(await getV1("/v1/meta", schema, never)).toEqual({
      ok: false,
      failure: { kind: "offline" },
    });
  });

  it("**呼ぶ側がやめたら、失敗として見せない**", async () => {
    const caller = new AbortController();
    stub(() => {
      caller.abort();
      return Promise.reject(new DOMException("aborted", "AbortError"));
    });
    expect(await getV1("/v1/meta", schema, caller.signal)).toEqual({ ok: false, failure: null });
    const spy = stub(async () => answer({ count: 1 }));
    expect(await getV1("/v1/meta", schema, caller.signal)).toEqual({ ok: false, failure: null });
    expect(spy).not.toHaveBeenCalled();
  });

  it("12 秒で返らなければ、つながらないとみなす", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
          }),
      ),
    );
    const pending = getV1("/v1/meta", schema, never);
    await vi.advanceTimersByTimeAsync(12_000);
    expect(await pending).toEqual({ ok: false, failure: { kind: "offline" } });
  });
});
