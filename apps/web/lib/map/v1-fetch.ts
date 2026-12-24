/**
 * ブラウザから `/v1` を読む、ただ 1 つの口（D-61）。
 *
 * **自分のサイトの `/v1/…` しか受けない**（型が `V1Path`）。外の相手とは話さない——地図の材料は
 * MapLibre が取りに行き、相手は CSP で限ってある。CI の「外向きの fetch」の検査が許す 3 つ目。
 *
 * **例外を投げない。** 失敗は種類にして返し、言葉は画面が選ぶ。サーバーが理由（`detail`）を
 * 返したときは、それをそのまま出せるように運ぶ。
 */
import { problemSchema } from "@bikechance/shared";
import type { z } from "zod";
import type { V1Path } from "./v1-url";

const TIMEOUT_MS = 12_000;
const HTTP_TOO_MANY_REQUESTS = 429;

export type V1Failure =
  | { readonly kind: "offline" }
  /** 同じ回線からの要求が多すぎる（10 分に 600 回）。 */
  | { readonly kind: "rate_limited" }
  /** 応答の形が違う。 */
  | { readonly kind: "malformed" }
  /** 断られた。`detail` はサーバーの日本語の理由、`code` はその種類（どちらも無いことがある）。 */
  | {
      readonly kind: "server";
      readonly status: number;
      readonly detail: string | null;
      readonly code: string | null;
    };

export type V1Result<T> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly failure: V1Failure }
  /** 呼ぶ側がやめた。画面は何もしない。 */
  | { readonly ok: false; readonly failure: null };

const failed = (failure: V1Failure | null): { ok: false; failure: V1Failure | null } => ({
  ok: false,
  failure,
});

const refusal = async (response: Response): Promise<V1Failure> => {
  if (response.status === HTTP_TOO_MANY_REQUESTS) return { kind: "rate_limited" };
  const body: unknown = await response.json().catch(() => null);
  const problem = problemSchema.safeParse(body);
  return {
    kind: "server",
    status: response.status,
    detail: problem.success ? problem.data.detail : null,
    code: problem.success ? problem.data.code : null,
  };
};

const readBody = async <S extends z.ZodType>(
  response: Response,
  schema: S,
): Promise<V1Result<z.infer<S>>> => {
  if (!response.ok) return failed(await refusal(response));
  const parsed = schema.safeParse(await response.json().catch(() => null));
  return parsed.success ? { ok: true, value: parsed.data } : failed({ kind: "malformed" });
};

/** 呼ぶ側の取り消しと時間切れを 1 つにする（`AbortSignal.any` は Safari 17.4 から）。 */
const withTimeout = (signal: AbortSignal): { signal: AbortSignal; done: () => void } => {
  const controller = new AbortController();
  const abort = (): void => controller.abort();
  const timer = setTimeout(abort, TIMEOUT_MS);
  signal.addEventListener("abort", abort, { once: true });
  const done = (): void => {
    clearTimeout(timer);
    signal.removeEventListener("abort", abort);
  };
  return { signal: controller.signal, done };
};

export const getV1 = async <S extends z.ZodType>(
  path: V1Path,
  schema: S,
  signal: AbortSignal,
): Promise<V1Result<z.infer<S>>> => {
  if (signal.aborted) return failed(null);
  const limited = withTimeout(signal);
  try {
    const response = await fetch(path, {
      signal: limited.signal,
      headers: { Accept: "application/json" },
      // ブラウザの控えは使わない（取り直しで古い応答を掴まない）。CDN の控えは、これでも効く
      cache: "no-store",
    });
    return await readBody(response, schema);
  } catch {
    return failed(signal.aborted ? null : { kind: "offline" });
  } finally {
    limited.done();
  }
};
