"use client";
/** 地図の応答から、画面に出すもの（ピン・選んでいるポート）を組み立てる。 */
import type { FeedStatus, StationCurrent } from "@bikechance/shared";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Intent } from "@/lib/map/chance";
import { addMinutes, toDate } from "@/lib/map/clock";
import { failureText, type Texts } from "@/lib/map/copies";
import type { LoadState } from "@/lib/map/loader";
import { makeOutlook, type DetailState } from "@/lib/map/outlook";
import { cellPins, oldestBasis, portPins, type CellPin, type PortPin } from "@/lib/map/pins";
import type { MapPosition } from "@/lib/map/position";
import { feedOf, portIdOf } from "@/lib/map/station-view";
import type { PortRef } from "@/lib/map/url-state";
import { isSameBbox, planViewport, type ViewportPlan } from "@/lib/map/viewport";
import { useStationDetail, type StationDetail, type StationsAnswer } from "./use-loader";

const isSamePlan = (left: ViewportPlan, right: ViewportPlan): boolean => {
  if (left.kind === "too_wide" || right.kind === "too_wide") return left.kind === right.kind;
  return left.kind === right.kind && isSameBbox(left.bbox, right.bbox);
};

/** 地図の範囲。**丸めた範囲が同じなら、同じ値を持ち続ける**（少し動かしただけでは頼み直さない）。 */
export const useViewport = () => {
  const [position, setPosition] = useState<MapPosition | null>(null);
  const [plan, setPlan] = useState<ViewportPlan | null>(null);
  const onMove = useCallback((next: MapPosition) => {
    const planned = planViewport(next.bbox);
    setPosition(next);
    setPlan((held) => (held !== null && isSamePlan(held, planned) ? held : planned));
  }, []);
  return { position, plan, onMove };
};

export type MapData = {
  readonly pins: readonly PortPin[];
  readonly cells: readonly CellPin[];
  readonly stations: readonly StationCurrent[];
  readonly feeds: readonly FeedStatus[];
  /** 数字が指している時刻（応答が言う時刻。端末の時計から数え直さない）。 */
  readonly arrival: Date | null;
  /** それが、応答を作った時刻から何分先か。 */
  readonly in_min: number | null;
  readonly basis: Date | null;
  /** 応答が作られた時刻。 */
  readonly made_at: Date | null;
};

const NO_DATA: MapData = {
  pins: [],
  cells: [],
  stations: [],
  feeds: [],
  arrival: null,
  in_min: null,
  basis: null,
  made_at: null,
};

const dataOf = (answer: StationsAnswer | null, intent: Intent): MapData => {
  const in_min = answer?.forecast_in_min ?? null;
  if (answer === null || in_min === null) return NO_DATA;
  const made_at = toDate(answer.generated_at);
  const arrival = addMinutes(made_at, in_min);
  const shared = { ...NO_DATA, feeds: answer.feeds, arrival, in_min, made_at };
  if (answer.aggregation === "cell") return { ...shared, cells: cellPins(answer.cells) };
  const { stations, feeds } = answer;
  const pins = portPins({ stations, feeds, intent, arrival });
  return { ...shared, stations, pins, basis: oldestBasis(pins) };
};

export const useMapData = (answer: StationsAnswer | null, intent: Intent): MapData =>
  useMemo(() => dataOf(answer, intent), [answer, intent]);

// ── 開いているポート ────────────────────────────────────────────

/** 地図の行（60 秒ごとに新しい）と、それが指す時刻。 */
type Seen = { readonly station: StationCurrent; readonly arrival: Date | null };

const seenIn = (data: MapData, id: string | null): Seen | null => {
  const station = data.stations.find((one) => portIdOf(one) === id);
  return station === undefined ? null : { station, arrival: data.arrival };
};

/** 最後に地図に出ていたときの行（詳細が届くまでのつなぎ）。 */
const useLastSeen = (port: PortRef | null, in_view: Seen | null): Seen | null => {
  const [held, setHeld] = useState<Seen | null>(null);
  if (in_view !== null && in_view.station !== held?.station) setHeld(in_view);
  const isSame = port !== null && held !== null && portIdOf(held.station) === portIdOf(port);
  return isSame ? held : null;
};

const detailStateOf = (detail: LoadState<StationDetail>, texts: Texts): DetailState => {
  if (detail.value !== null) return { kind: "loaded", response: detail.value };
  return detail.failure === null
    ? { kind: "loading" }
    : { kind: "failed", message: failureText(detail.failure, texts) };
};

type OpenPortParams = {
  readonly port: PortRef | null;
  readonly data: MapData;
  readonly intent: Intent;
  /** 押した棒の時刻。 */
  readonly picked: Date | null;
  readonly now: Date;
  readonly texts: Texts;
};

/**
 * 台数と見通しのもとにする行。**地図に出ていれば、その行**（60 秒ごとに新しい）。地図を動かして
 * 出ていなければ、詳細の行。どちらも無いあいだだけ、最後に見た行でつなぐ。
 */
const rowOf = (in_view: Seen | null, detail: StationDetail | null, held: Seen | null) =>
  in_view ?? (detail === null ? held : { station: detail.station, arrival: null });

/** 開いているポートの、台数・見通し・詳細。 */
export const useOpenPort = (params: OpenPortParams) => {
  const { port, data, intent, now, texts } = params;
  const in_view = seenIn(data, port === null ? null : portIdOf(port));
  const { state: detail, loader, setWanted } = useStationDetail(port, in_view === null);
  const held = useLastSeen(port, in_view);
  const row = rowOf(in_view, detail.value, held);
  const [station, arrival] = [row?.station ?? null, row?.arrival ?? null];
  // 地図に無いポートは、選んだ時刻の数字を持っていない。いちばん近い棒で答える
  const picked = params.picked ?? (in_view === null ? data.arrival : null);
  const feeds = data.feeds.length > 0 ? data.feeds : (detail.value?.feeds ?? []);
  const feed = station === null ? undefined : feedOf(feeds, station.system_id);
  const outlook = useMemo(() => {
    if (station === null) return null;
    const state = detailStateOf(detail, texts);
    return makeOutlook({ station, feed, arrival, detail: state, intent, picked, now });
  }, [station, feed, arrival, detail, texts, intent, picked, now]);
  const wanted_ms = outlook?.wanted_basis?.getTime() ?? null;
  useEffect(
    () => setWanted(wanted_ms === null ? null : new Date(wanted_ms)),
    [setWanted, wanted_ms],
  );
  return { station, feed, detail, outlook, retry: () => loader.retry() };
};
