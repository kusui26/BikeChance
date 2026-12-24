/**
 * 画面の言葉の形（日本語と英語。D-61）。**判断は持たない**——数と種類を受けて、言葉にするだけ。
 *
 * 日本語は iPhone の文字列と同じにする（`display-table.test.ts` が、iPhone の書き出した表と比べる）。
 */
import type { FeedStatus } from "@bikechance/shared";
import type { Band, Intent } from "./chance";
import type { BarsReason, Footnote } from "./outlook";
import type { Count, Freshness } from "./station-view";
import type { CalendarDay, TrendRow, TrendRun } from "./trend";

export const LANGS = ["ja", "en"] as const;
export type Lang = (typeof LANGS)[number];

/** `/v1` の失敗の種類。 */
export type FailureKind = "offline" | "rate_limited" | "malformed" | "server";

export type Copy = {
  readonly lang: Lang;
  /** サービスの名前。日本語はサーバーの名前のまま、英語は英字の名前にする。 */
  readonly service: (feed: Pick<FeedStatus, "system_id" | "display_name">) => string;
  readonly intent: Readonly<Record<Intent, string>>;
  readonly band: Readonly<Record<Band, string>>;
  /** 「20:50 到着」 */
  readonly arrival: (clock: string) => string;
  /** 「20:50 出発」 */
  readonly departure: (clock: string) => string;
  /** 「借りられる可能性 55%」 */
  readonly chance: (intent: Intent, percent: number) => string;
  readonly basis: (clock: string) => string;
  readonly footnote: (footnote: Footnote, clock: (at: Date) => string) => string | null;
  readonly reference: string;
  readonly bars: Readonly<Record<BarsReason, string>>;
  readonly count_changed: string;
  readonly freshness: (freshness: Freshness) => string;
  /** 「借りられる」「返せる」 */
  readonly count_title: Readonly<Record<Intent, string>>;
  readonly count: (count: Count) => { readonly value: string; readonly unit: string | null };
  readonly stopped: Readonly<Record<Intent, string>>;
  readonly unnamed: string;
  readonly trend: {
    readonly title: (intent: Intent) => string;
    readonly footnote: (profile_date: CalendarDay) => string;
    readonly unavailable: string;
    readonly date: (row: TrendRow) => string;
    readonly weekday: (row: TrendRow) => string;
    readonly cell: (row: TrendRow, hour: number, intent: Intent) => string;
    readonly summary: (row: TrendRow, runs: readonly TrendRun[]) => string;
  };
  readonly trip: {
    readonly outcome: (percent: number) => string;
    readonly window: (departure: string, arrival: string) => string;
    readonly unavailable: string;
    readonly ride: (minutes: number) => string;
    readonly ride_estimated: string;
    readonly walk: (distance_m: number) => string;
    /** 掛け算の注記。日本語はサーバーの文をそのまま、英語は訳を出す。 */
    readonly notice: (from_server: string) => string;
  };
};
