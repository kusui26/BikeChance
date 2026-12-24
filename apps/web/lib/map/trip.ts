/**
 * 行程チェックの答え（iPhone の `TripCheck.swift` と同じ決まり。W4-24・D-61）。
 *
 *   * **掛けた数を出すのは、両端の確率を両方出しているときだけ**（契約 10）
 *   * **掛けた数には、独立とみなした注記を必ず添える**（注記が空の応答は、型の検査で落ちる）
 *   * **別の事業者の代わりは出さない**（借りた自転車は、同じ事業者にしか返せない）
 *   * 代わりの並びは変えない（サーバーが確率の高い順に決めている）
 */
import type { FeedStatus, StationCurrent, TripCheckResponse } from "@bikechance/shared";
import { bandOf, percentOf, type Band, type Chance, type Intent } from "./chance";
import { addMinutes, toDate } from "./clock";
import { mapChance } from "./outlook";
import { countView, feedOf, freshnessOf, type CountView, type Freshness } from "./station-view";

/** 出せないときは、理由の種類だけを持つ。 */
export type ChanceOrReason = Chance | "stale_feed" | "no_forecast";

export type TripAlternative = {
  readonly station: StationCurrent;
  readonly distance_m: number;
  readonly chance: ChanceOrReason;
};

export type TripEndpoint = {
  readonly station: StationCurrent;
  readonly intent: Intent;
  readonly at: Date;
  readonly chance: ChanceOrReason;
  readonly count: CountView;
  readonly freshness: Freshness;
  readonly alternatives: readonly TripAlternative[];
};

export type TripOutcome = {
  readonly percent: number;
  readonly band: Band;
  readonly notice: string;
  readonly is_reference: boolean;
};

export type TripPlan = {
  readonly from: TripEndpoint;
  readonly to: TripEndpoint;
  readonly ride: { readonly minutes: number; readonly is_estimated: boolean };
  /** 両端の確率がそろわなければ null。 */
  readonly outcome: TripOutcome | null;
  /** 両端のうち、古いほうの観測。 */
  readonly basis: Date | null;
};

const REFERENCE_CONFIDENCE = 1;

const chanceOf = (
  station: StationCurrent,
  feed: FeedStatus | undefined,
  intent: Intent,
  at: Date,
): ChanceOrReason => {
  if (feed?.stale === true) return "stale_feed";
  return mapChance(station, false, intent, at) ?? "no_forecast";
};

const endpointOf = (
  response: TripCheckResponse,
  side: "from" | "to",
  at: Date,
  now: Date,
): TripEndpoint => {
  const station = response[side];
  const intent: Intent = side === "from" ? "borrow" : "return";
  const feed = feedOf(response.feeds, response.system_id);
  const freshness = freshnessOf(station, feed, now);
  return {
    station,
    intent,
    at,
    chance: chanceOf(station, feed, intent, at),
    count: countView(station, intent, freshness),
    freshness,
    alternatives: response.alternatives[side]
      .filter((one) => one.station.system_id === response.system_id)
      .map((one) => ({ ...one, chance: chanceOf(one.station, feed, intent, at) })),
  };
};

const outcomeOf = (
  trip: TripCheckResponse["trip"],
  from: ChanceOrReason,
  to: ChanceOrReason,
): TripOutcome | null => {
  if (typeof from === "string" || typeof to === "string") return null;
  if (trip === null) return null;
  const percent = percentOf(trip.p_trip);
  return {
    percent,
    band: bandOf(percent),
    notice: trip.notice,
    is_reference: trip.confidence <= REFERENCE_CONFIDENCE,
  };
};

const oldestBasis = (response: TripCheckResponse): Date | null => {
  const times = [response.from.forecast, response.to.forecast].flatMap((forecast) =>
    forecast === null ? [] : [toDate(forecast.base_observed_at).getTime()],
  );
  return times.length === 0 ? null : new Date(Math.min(...times));
};

export const makeTrip = (response: TripCheckResponse, now: Date): TripPlan => {
  const made = toDate(response.generated_at);
  const from = endpointOf(response, "from", addMinutes(made, response.depart_in_min), now);
  const to = endpointOf(response, "to", addMinutes(made, response.arrive_in_min), now);
  return {
    from,
    to,
    ride: { minutes: response.ride_min, is_estimated: response.ride_min_estimated },
    outcome: outcomeOf(response.trip, from.chance, to.chance),
    basis: oldestBasis(response),
  };
};
