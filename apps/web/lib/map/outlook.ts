/**
 * ポートの画面の「これから 3 時間」（iPhone の `ForecastOutlook.swift`・`ForecastTimeline.swift` と
 * 同じ決まり。D-58・D-61）。
 *
 *   * **はじめに言うのは、地図で選んだ時刻**（ピンと同じ値）。無ければ、いちばん近い棒
 *   * **押した棒は時刻で追う**：予測は 5 分ごとに新しくなり、棒の時刻も進む
 *   * **棒を線でつながない**。棒のない時刻は予測していないと添える（W7 プラン §10.3）
 *   * **過ぎた時刻の棒は出さない**。長さのそろわない曲線は読まない
 *   * **いまの台数と食い違って見えるとき、そう言うのは台数が後から変わったときだけ**
 */
import type {
  FeedStatus,
  ForecastCurve,
  StationCurrent,
  StationDetailResponse,
} from "@bikechance/shared";
import { makeChance, type Chance, type Intent } from "./chance";
import { addMinutes, toDate } from "./clock";
import { freshnessOf, presentableCount } from "./station-view";

export type Timeline = {
  /** **時刻の順。** 1 つ以上ある。 */
  readonly points: readonly Chance[];
  readonly basis: Date;
};

/** 棒を出せない理由。`other_times` は、地図で選んだ時刻だけは出せているとき。 */
export type BarsReason = "stale_feed" | "no_forecast" | "other_times";

export type Bars =
  | { readonly kind: "loading" }
  | { readonly kind: "failed"; readonly message: string }
  | { readonly kind: "unavailable"; readonly reason: BarsReason }
  | { readonly kind: "available"; readonly timeline: Timeline };

export type Headline = { readonly chance: Chance; readonly is_map_arrival: boolean };

/** 欄の下に添える、予測の基の観測。**大きな字と棒で違えば、両方を言う。** */
export type Footnote = { readonly headline_basis: Date | null; readonly bars_basis: Date | null };

export type Outlook = {
  readonly bars: Bars;
  readonly headline: Headline | null;
  /** 地図で選んだ時刻の印を引く所（この番号の棒と、次の棒のあいだ）。 */
  readonly map_mark_index: number | null;
  readonly count_has_changed: boolean;
  readonly footnote: Footnote;
  /** 棒の予測が、この時刻以降の観測に基づいていてほしい（届くまで早めに取り直す）。 */
  readonly wanted_basis: Date | null;
};

export type DetailState =
  | { readonly kind: "loading" }
  | { readonly kind: "failed"; readonly message: string }
  | { readonly kind: "loaded"; readonly response: Pick<StationDetailResponse, DetailFields> };
type DetailFields = "generated_at" | "forecast_curve" | "feeds";

const EVEN_PERCENT = 50;

const latest = (dates: readonly (Date | null)[]): Date | null =>
  dates.reduce<Date | null>(
    (best, date) => (date !== null && (best === null || date > best) ? date : best),
    null,
  );

// ── 棒 ──────────────────────────────────────────────────────────

const isReadable = (curve: ForecastCurve): boolean =>
  curve.p_bike.length === curve.horizons_min.length &&
  curve.p_dock.length === curve.horizons_min.length &&
  curve.horizons_min.every((minutes, i) => i === 0 || minutes > (curve.horizons_min[i - 1] ?? 0));

const pointsOf = (curve: ForecastCurve, intent: Intent, after: Date): readonly Chance[] => {
  const probabilities = intent === "borrow" ? curve.p_bike : curve.p_dock;
  return curve.horizons_min
    .map((minutes, i) =>
      makeChance({
        probability: probabilities[i] ?? 0,
        confidence: curve.confidence,
        arrival: addMinutes(toDate(curve.generated_at), minutes),
        basis: toDate(curve.base_observed_at),
      }),
    )
    .filter((point) => point.arrival > after);
};

/** 応答から棒を作る。**端末の時計が遅れていても、応答より前の棒は出さない。** */
const timelineOf = (
  response: Pick<StationDetailResponse, DetailFields>,
  intent: Intent,
  now: Date,
): Timeline | null => {
  const curve = response.forecast_curve;
  if (curve === null || !isReadable(curve)) return null;
  const points = pointsOf(curve, intent, latest([now, toDate(response.generated_at)]) ?? now);
  return points.length === 0 ? null : { points, basis: toDate(curve.base_observed_at) };
};

const barsOf = (detail: DetailState, isStale: boolean, intent: Intent, now: Date): Bars => {
  if (isStale) return { kind: "unavailable", reason: "stale_feed" };
  if (detail.kind !== "loaded") return detail;
  if (detail.response.feeds.some((feed) => feed.stale)) {
    return { kind: "unavailable", reason: "stale_feed" };
  }
  const timeline = timelineOf(detail.response, intent, now);
  return timeline === null
    ? { kind: "unavailable", reason: "no_forecast" }
    : { kind: "available", timeline };
};

// ── 大きな字 ────────────────────────────────────────────────────

/** いちばん近い棒。**同じ近さなら手前**（早く着くほうの見通しを言う）。 */
export const nearestPoint = (timeline: Timeline, at: Date): Chance | undefined => {
  const gap = (point: Chance): number => Math.abs(point.arrival.getTime() - at.getTime());
  return timeline.points.reduce<Chance | undefined>(
    (best, point) => (best === undefined || gap(point) < gap(best) ? point : best),
    undefined,
  );
};

/** 地図で選んだ時刻の見通し（地図の応答が持つ 1 点）。 */
export const mapChance = (
  station: StationCurrent,
  isStale: boolean,
  intent: Intent,
  arrival: Date | null,
): Chance | null => {
  const forecast = station.forecast;
  if (arrival === null || isStale || forecast === null) return null;
  return makeChance({
    probability: intent === "borrow" ? forecast.p_bike : forecast.p_dock,
    confidence: forecast.confidence,
    arrival,
    basis: toDate(forecast.base_observed_at),
  });
};

/** **押した棒 → 地図で選んだ時刻 → いちばん近い棒**の順に選ぶ。 */
const headlineOf = (
  timeline: Timeline | null,
  map: Chance | null,
  picked: Date | null,
): Headline | null => {
  const tapped = timeline !== null && picked !== null ? nearestPoint(timeline, picked) : undefined;
  if (tapped !== undefined) return { chance: tapped, is_map_arrival: false };
  if (map !== null) return { chance: map, is_map_arrival: true };
  const first = timeline?.points[0];
  return first === undefined ? null : { chance: first, is_map_arrival: false };
};

const markIndexOf = (
  timeline: Timeline | null,
  headline: Headline | null,
  arrival: Date | null,
): number | null => {
  const last = timeline?.points.at(-1);
  if (timeline === null || last === undefined || arrival === null) return null;
  if (headline?.is_map_arrival !== true || arrival >= last.arrival) return null;
  const index = timeline.points.findLastIndex((point) => point.arrival <= arrival);
  return index < 0 ? null : index;
};

// ── 食い違いの 1 行と、欄の下の注 ───────────────────────────────

/**
 * いまの台数と、いちばん近い棒が食い違って見えるか。**予測の基の観測より後に台数が変わった
 * ときだけ**言う（変わっていないのに 0 台と 75% が並ぶのは「着く頃には戻る」という予測そのもの）。
 */
const countHasChanged = (
  count: number | null,
  last_changed_at: Date,
  timeline: Timeline | null,
): boolean => {
  const nearest = timeline?.points[0];
  if (count === null || timeline === null || nearest === undefined) return false;
  if (last_changed_at <= timeline.basis) return false;
  return count === 0 ? nearest.band !== "low" : nearest.percent < EVEN_PERCENT;
};

const footnoteOf = (headline: Headline | null, timeline: Timeline | null): Footnote => {
  const headline_basis = headline?.chance.basis ?? null;
  const bars_basis = timeline?.basis ?? null;
  const isSame =
    bars_basis !== null &&
    (headline?.is_map_arrival !== true || headline_basis?.getTime() === bars_basis.getTime());
  return { headline_basis: isSame ? null : headline_basis, bars_basis };
};

// ── 組み立て ────────────────────────────────────────────────────

const explained = (bars: Bars, headline: Headline | null): Bars =>
  headline !== null && bars.kind === "unavailable"
    ? { kind: "unavailable", reason: "other_times" }
    : bars;

export const makeOutlook = (params: {
  /** 地図の行（60 秒ごとに新しくなる）。いまの台数と、地図で選んだ時刻の予測を持つ。 */
  readonly station: StationCurrent;
  readonly feed: FeedStatus | undefined;
  readonly arrival: Date | null;
  readonly detail: DetailState;
  readonly intent: Intent;
  readonly picked: Date | null;
  readonly now: Date;
}): Outlook => {
  const { station, feed, arrival, intent, now } = params;
  const isStale = feed?.stale === true;
  const bars = barsOf(params.detail, isStale, intent, now);
  const timeline = bars.kind === "available" ? bars.timeline : null;
  const headline = headlineOf(
    timeline,
    mapChance(station, isStale, intent, arrival),
    params.picked,
  );
  const changed_at = toDate(station.last_changed_at);
  const count = presentableCount(station, intent, freshnessOf(station, feed, now));
  const count_has_changed = countHasChanged(count, changed_at, timeline);
  const map_basis = station.forecast === null ? null : toDate(station.forecast.base_observed_at);
  return {
    bars: explained(bars, headline),
    headline,
    map_mark_index: markIndexOf(timeline, headline, arrival),
    count_has_changed,
    footnote: footnoteOf(headline, timeline),
    wanted_basis: latest([map_basis, count_has_changed ? changed_at : null]),
  };
};

/** 棒を押した後に選んでおく時刻。**同じ棒をもう一度押したら、はじめの時刻に戻す。** */
export const pickedAfterTap = (
  outlook: Outlook,
  bar: Chance,
  previous: Date | null,
): Date | null => {
  const shown = outlook.headline;
  const isSame =
    previous !== null &&
    shown !== null &&
    !shown.is_map_arrival &&
    shown.chance.arrival.getTime() === bar.arrival.getTime();
  return isSame ? null : bar.arrival;
};
