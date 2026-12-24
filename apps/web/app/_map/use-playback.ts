"use client";
import type { Bbox } from "@bikechance/shared";
import { useEffect, useRef, useState } from "react";
import { ARRIVAL_STOPS_MIN, arrivalAt, type ArrivalStop } from "@/lib/map/arrival";
import type { Loader } from "@/lib/map/loader";
import { stationsPath, type V1Path } from "@/lib/map/v1-url";
import type { StationsAnswer } from "./use-loader";

/** 1 つの時刻を見せておく長さ。 */
const FRAME_MS = 1_100;

/** 待つ。**やめたら、すぐ終わる。** */
const wait = (ms: number, signal: AbortSignal): Promise<void> =>
  new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      resolve();
    });
  });

/** 手前から順に 1 つずつ見せて、最後の時刻で止まる。 */
const showInOrder = (show: (stop: ArrivalStop) => void, signal: AbortSignal): Promise<void> =>
  ARRIVAL_STOPS_MIN.reduce(async (previous, stop) => {
    await previous;
    if (signal.aborted) return;
    show(stop);
    await wait(FRAME_MS, signal);
  }, Promise.resolve());

const pathsOf = (bbox: Bbox, now: Date): readonly V1Path[] =>
  ARRIVAL_STOPS_MIN.map((stop) => stationsPath(bbox, arrivalAt(stop, now)));

type Params = {
  readonly bbox: Bbox | null;
  readonly loader: Loader<StationsAnswer>;
  readonly showStop: (stop: ArrivalStop) => void;
  /** 予測がそろわず、始められなかったとき。 */
  readonly onFail: () => void;
};

/** `preparing` は、7 つの時刻の予測をそろえている間。 */
type Phase = "stopped" | "preparing" | "playing";
/** 始めたときの範囲も持つ。**地図が動いて範囲が変わったら、その瞬間に止まっている。** */
type State = { readonly phase: Phase; readonly bbox: Bbox | null };
const STOPPED: State = { phase: "stopped", bbox: null };

/**
 * 「再生」：7 つの時刻を順に見せる（D-61）。
 *
 * **間の時刻は作らない**（棒を線でつながないのと同じ決まり）。先に 7 つとも取っておき、待たせずに
 * 替える。そろわなければ始めない。地図を動かすか、時刻を選ぶと止まる。
 */
export const usePlayback = ({ bbox, loader, showStop, onFail }: Params) => {
  const [held, setHeld] = useState<State>(STOPPED);
  const phase = held.bbox === bbox ? held.phase : "stopped";
  const is_active = phase !== "stopped";
  const latest = useRef({ showStop, onFail });
  useEffect(() => {
    latest.current = { showStop, onFail };
  }, [showStop, onFail]);

  useEffect(() => {
    if (!is_active || bbox === null) return;
    const controller = new AbortController();
    const { signal } = controller;
    const run = async (): Promise<void> => {
      const isReady = await loader.prefetch(pathsOf(bbox, new Date()), signal);
      if (signal.aborted) return;
      setHeld(isReady ? { phase: "playing", bbox } : STOPPED);
      if (!isReady) return latest.current.onFail();
      await showInOrder((stop) => latest.current.showStop(stop), signal);
      if (!signal.aborted) setHeld(STOPPED);
    };
    void run();
    return () => controller.abort();
  }, [is_active, bbox, loader]);

  return {
    is_playing: is_active,
    is_preparing: phase === "preparing",
    toggle: () => setHeld(is_active ? STOPPED : { phase: "preparing", bbox }),
    stop: () => setHeld(STOPPED),
  };
};
