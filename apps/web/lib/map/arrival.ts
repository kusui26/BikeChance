/**
 * 着く時刻の選び方と、`/v1` に送る形（iPhone の `Arrival.swift` と同じ決まり）。
 *
 * **5 分の格子に丸めて、絶対の時刻で頼む。** 同じ時間帯の人が同じ URL を叩き、CDN の控えが効く。
 */
import { ARRIVAL_MAX_MIN, ARRIVAL_MIN_MIN, ARRIVAL_STEP_MIN } from "@bikechance/shared";
import { MS_PER_MINUTE } from "./clock";

/** 目盛り（分）。**「いま」は置かない**——いまの台数は、ポートの画面に出す（WEB-03）。 */
export const ARRIVAL_STOPS_MIN = [5, 15, 30, 60, 90, 120, 180] as const;
export type ArrivalStop = (typeof ARRIVAL_STOPS_MIN)[number];

/** 開いたときの目盛り。 */
export const DEFAULT_ARRIVAL_STOP: ArrivalStop = 30;

/** 行程チェックの出発の目盛り（iPhone の `TripModel.departureChoices` と同じ）。 */
export const DEPARTURE_STOPS_MIN = [5, 15, 30, 60, 120] as const;
export type DepartureStop = (typeof DEPARTURE_STOPS_MIN)[number];

const STEP_MS = ARRIVAL_STEP_MIN * MS_PER_MINUTE;

/**
 * 5 分の格子に丸め、サーバーが受ける範囲（5〜180 分先）に収める。
 *
 * **収めるときも格子の上に置く。** 端で格子を外すと、人ごとに URL がばらけて控えが効かない。
 */
export const griddedArrival = (target: Date, now: Date): Date => {
  const earliest = now.getTime() + ARRIVAL_MIN_MIN * MS_PER_MINUTE;
  const latest = now.getTime() + ARRIVAL_MAX_MIN * MS_PER_MINUTE;
  const nearest = Math.round(target.getTime() / STEP_MS) * STEP_MS;
  const notTooLate = nearest > latest ? nearest - STEP_MS : nearest;
  return new Date(notTooLate < earliest ? notTooLate + STEP_MS : notTooLate);
};

/** いまから `minutes` 分後に着くときの、頼む時刻。 */
export const arrivalAt = (minutes: number, now: Date): Date =>
  griddedArrival(new Date(now.getTime() + minutes * MS_PER_MINUTE), now);

export const isArrivalStop = (value: number): value is ArrivalStop =>
  ARRIVAL_STOPS_MIN.some((stop) => stop === value);
