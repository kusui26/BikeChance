/**
 * いまの台数の見せ方（iPhone の `Freshness.swift`・`StationDetail.swift` と同じ決まり）。
 *
 *   * **未観測は「—」。0 台と区別する**
 *   * **鮮度を超えた値は「いま」として出さない**（ODPT のガイドライン 2.1）
 *   * **止まっているときは、台数があっても数を出さず、理由を出す**
 *   * **上限なしのポートは、数の代わりに「上限なし」**（上流は 32767 のような数を返す）
 */
import type { FeedStatus, StationCurrent } from "@bikechance/shared";
import type { Intent } from "./chance";
import { minutesSince, toDate } from "./clock";

const MS_PER_S = 1000;

export type Freshness =
  | { readonly kind: "fresh" | "stale"; readonly age_min: number }
  /** 最新のフィードにこのポートが現れなかった。値がいつのものか分からない。 */
  | { readonly kind: "unknown" };

export type Count =
  | { readonly kind: "count"; readonly value: number }
  | { readonly kind: "unbounded" }
  | { readonly kind: "unknown" };

export type CountView = {
  readonly intent: Intent;
  readonly count: Count;
  /** 貸出・返却が止まっている。 */
  readonly is_stopped: boolean;
};

export const freshnessOf = (
  station: StationCurrent,
  feed: FeedStatus | undefined,
  now: Date,
): Freshness => {
  if (!station.is_present || station.observed_at === null) return { kind: "unknown" };
  const observed = toDate(station.observed_at);
  const age_min = minutesSince(observed, now);
  const age_s = (now.getTime() - observed.getTime()) / MS_PER_S;
  const isFresh = feed === undefined || age_s <= feed.stale_after_s;
  return { kind: isFresh ? "fresh" : "stale", age_min };
};

const isStopped = (station: StationCurrent, intent: Intent): boolean =>
  (intent === "borrow" ? station.is_renting : station.is_returning) === false;

/** 現在値として出してよい台数。**鮮度切れ・停止中・未観測なら null。** */
export const presentableCount = (
  station: StationCurrent,
  intent: Intent,
  freshness: Freshness,
): number | null => {
  if (freshness.kind !== "fresh" || isStopped(station, intent)) return null;
  return intent === "borrow" ? station.bikes : station.docks;
};

export const countView = (
  station: StationCurrent,
  intent: Intent,
  freshness: Freshness,
): CountView => {
  const value = presentableCount(station, intent, freshness);
  return { intent, count: toCount(station, intent, value), is_stopped: isStopped(station, intent) };
};

const toCount = (station: StationCurrent, intent: Intent, value: number | null): Count => {
  if (value === null) return { kind: "unknown" };
  if (intent === "return" && station.capacity_unbounded) return { kind: "unbounded" };
  return { kind: "count", value };
};

/** ポートの大きさ。**動的な系統の「容量」は固定のラック数ではないので、出さない。** */
export const capacityOf = (station: StationCurrent, feed: FeedStatus | undefined): Count => {
  if (station.capacity_unbounded) return { kind: "unbounded" };
  if (feed?.capacity_is_dynamic === true || station.capacity === null) return { kind: "unknown" };
  return { kind: "count", value: station.capacity };
};

/** いま返せるか。**分からなければ null**（行き先を選ぶ地図の色。確率は塗らない。D-58）。 */
export const canReturnNow = (
  station: StationCurrent,
  feed: FeedStatus | undefined,
  now: Date,
): boolean | null => {
  const freshness = freshnessOf(station, feed, now);
  if (freshness.kind !== "fresh" || station.docks === null || station.is_returning === null) {
    return null;
  }
  return station.is_returning && station.docks >= 1;
};

/** ポートを名指しする字（`docomo-cycle/10023`）。URL と選択に使う。 */
export type PortId = `${StationCurrent["system_id"]}/${string}`;
export const portIdOf = (station: Pick<StationCurrent, "system_id" | "station_id">): PortId =>
  `${station.system_id}/${station.station_id}`;

export const feedOf = (
  feeds: readonly FeedStatus[],
  system_id: StationCurrent["system_id"],
): FeedStatus | undefined => feeds.find((feed) => feed.system_id === system_id);
