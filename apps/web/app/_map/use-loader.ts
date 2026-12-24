"use client";
import {
  officialAppSchema,
  stationDetailResponseSchema,
  stationsEndpointResponseSchema,
  tripCheckResponseSchema,
} from "@bikechance/shared";
import { useEffect, useState, useSyncExternalStore } from "react";
import type { z } from "zod";
import { arrivalAt, type ArrivalStop } from "@/lib/map/arrival";
import { toDate } from "@/lib/map/clock";
import { createLoader, type Loader, type LoadState } from "@/lib/map/loader";
import type { Panel } from "@/lib/map/panels";
import type { PortRef } from "@/lib/map/url-state";
import { getV1 } from "@/lib/map/v1-fetch";
import { stationPath, stationsPath, tripPath } from "@/lib/map/v1-url";
import type { ViewportPlan } from "@/lib/map/viewport";
import { useEvery } from "./use-now";

/** 地図と行程を取り直す間隔。CDN の控え（60 秒）と同じで、短くしても新しい値は返らない。 */
const REFRESH_MS = 60_000;
/** ポートの画面を取り直す間隔。推論の周期（5 分）と同じ。 */
const DETAIL_REFRESH_MS = 300_000;

/** **公式アプリの欄が無くても、形が違っても、ポートの画面は出す**（行だけを出さない）。 */
const detailSchema = stationDetailResponseSchema.extend({
  official_app: officialAppSchema.nullish().catch(null),
});
export type StationDetail = z.infer<typeof detailSchema>;
export type StationsAnswer = z.infer<typeof stationsEndpointResponseSchema>;
export type TripAnswer = z.infer<typeof tripCheckResponseSchema>;

const useLoader = <T>(make: () => Loader<T>): readonly [LoadState<T>, Loader<T>] => {
  const [loader] = useState(make);
  const state = useSyncExternalStore(loader.subscribe, loader.snapshot, loader.snapshot);
  useEffect(() => () => loader.dispose(), [loader]);
  return [state, loader];
};

const now_ms = (): number => Date.now();

const makeStationsLoader = (): Loader<StationsAnswer> =>
  createLoader({
    read: (path, signal) => getV1(path, stationsEndpointResponseSchema, signal),
    now_ms,
    keeps_previous: true,
    made_at: (value) => value.generated_at,
  });

/** 読んでいるものと、「もう一度」。**頼む時刻は、頼む瞬間に決める**（5 分の格子）。 */
type Reading<T> = {
  readonly state: LoadState<T>;
  readonly loader: Loader<T>;
  readonly retry: () => void;
};

/** 地図の範囲と、着く時刻のポート。 */
export const useStations = (
  plan: ViewportPlan | null,
  stop_min: ArrivalStop,
): Reading<StationsAnswer> => {
  const [state, loader] = useLoader(makeStationsLoader);
  const bbox = plan === null || plan.kind === "too_wide" ? null : plan.bbox;
  const pathNow = () =>
    bbox === null ? null : stationsPath(bbox, arrivalAt(stop_min, new Date()));
  useEffect(() => {
    loader.show(pathNow());
    // 範囲か目盛りが変わったときだけ頼む（時計が進んだぶんは、下の取り直しが見る）
  }, [loader, bbox, stop_min]);
  useEvery(REFRESH_MS, () => loader.refresh(pathNow() ?? undefined));
  return { state, loader, retry: () => loader.retry(pathNow() ?? undefined) };
};

const makeDetailLoader = (): Loader<StationDetail> =>
  createLoader({
    read: (path, signal) => getV1(path, detailSchema, signal),
    now_ms,
    keeps_previous: false,
    made_at: (value) => value.generated_at,
  });

/**
 * 1 つのポートの詳細。`wanted` は、この時刻以降の観測に基づく予測がほしい、という目安
 * （`Outlook.wanted_basis`）。**届いた予測がそれより古ければ、60 秒ごとに取り直す**——新しい予測の
 * 直後は、CDN が 1 つ前の応答を最大 3 分返す。`is_alone` は、このポートが地図の応答に無いとき
 * （台数もここから出すので、地図と同じ間隔で取り直す）。
 */
export const useStationDetail = (port: PortRef | null, is_alone: boolean) => {
  const [state, loader] = useLoader(makeDetailLoader);
  const [wanted, setWanted] = useState<Date | null>(null);
  const path = port === null ? null : stationPath(port.system_id, port.station_id);
  const basis = state.value?.forecast_curve?.base_observed_at;
  const isBehind = wanted !== null && basis !== undefined && toDate(basis) < wanted;
  const wanted_ms = wanted?.getTime() ?? null;
  useEffect(() => loader.show(path), [loader, path]);
  useEffect(() => {
    if (isBehind) loader.refresh();
    // 新しい観測がほしくなった瞬間に 1 度だけ
  }, [loader, wanted_ms]);
  useEvery(isBehind || is_alone ? REFRESH_MS : DETAIL_REFRESH_MS, () => loader.refresh());
  return { state, loader, setWanted };
};

const makeTripLoader = (): Loader<TripAnswer> =>
  createLoader({
    read: (path, signal) => getV1(path, tripCheckResponseSchema, signal),
    now_ms,
    keeps_previous: false,
    made_at: (value) => value.generated_at,
  });

/** 行程。**開いたまま置かれたら、出発の時刻を進めて取り直す。** */
export const useTrip = (panel: Panel | null): Reading<TripAnswer> => {
  const [state, loader] = useLoader(makeTripLoader);
  const trip = panel?.kind === "trip" ? panel : null;
  const pathNow = () =>
    trip === null
      ? null
      : tripPath({
          system_id: trip.origin.system_id,
          from_id: trip.origin.station_id,
          to_id: trip.destination.station_id,
          depart_at: arrivalAt(trip.departure_min, new Date()),
        });
  useEffect(() => {
    loader.show(pathNow());
  }, [loader, trip?.origin, trip?.destination, trip?.departure_min]);
  useEvery(REFRESH_MS, () => loader.refresh(pathNow() ?? undefined));
  return { state, loader, retry: () => loader.retry(pathNow() ?? undefined) };
};
