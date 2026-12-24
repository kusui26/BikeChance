"use client";
/** 画面の状態をまとめて持つ：選んでいるもの・地図の範囲・応答・再生・地図と一覧に出すもの。 */
import type { Bbox } from "@bikechance/shared";
import { useMemo, useState } from "react";
import type { ArrivalStop } from "@/lib/map/arrival";
import { minutesSince } from "@/lib/map/clock";
import type { Texts } from "@/lib/map/copies";
import type { Panel, Panels } from "@/lib/map/panels";
import { makeTrip } from "@/lib/map/trip";
import type { PortRef } from "@/lib/map/url-state";
import type { ViewportPlan } from "@/lib/map/viewport";
import { listOf, markersOf, type SceneParams } from "./scene";
import { useChoice } from "./use-choice";
import { useStations, useTrip } from "./use-loader";
import { useMapData, useOpenPort, useViewport } from "./use-map-data";
import { usePlayback } from "./use-playback";

const bboxOf = (plan: ViewportPlan | null): Bbox | null =>
  plan === null || plan.kind === "too_wide" ? null : plan.bbox;

/** 詳細を読むポート。**行き先を選ぶ間も読んでおく**（「戻る」で、すぐ出る）。 */
const portOf = (panels: Panels): PortRef | null => {
  const [first] = panels;
  return first?.kind === "port" ? first.port : null;
};

/**
 * 押した棒の時刻。**地図で選んだ時刻が変わるか、ポートを開き直したら忘れる**（`port` は開くたびに
 * 新しく作られるので、同じポートでも別のものになる）。
 */
const usePicked = (port: PortRef | null, stop_min: ArrivalStop) => {
  const [held, setHeld] = useState<{
    readonly port: PortRef | null;
    readonly stop_min: ArrivalStop;
    readonly at: Date | null;
  }>({ port, stop_min, at: null });
  const isSame = held.port === port && held.stop_min === stop_min;
  return {
    at: isSame ? held.at : null,
    pick: (next: Date | null) => setHeld({ port, stop_min, at: next }),
  };
};

const useTripPlan = (panel: Panel | null, now: Date) => {
  const { state: answer, retry } = useTrip(panel);
  const plan = useMemo(
    () => (answer.value === null ? null : makeTrip(answer.value, now)),
    [answer.value, now],
  );
  return { answer, plan, retry };
};

/** これより古い予測は、「30 分後」がもう合わない（取り直しは 1 分ごと。3 回続けて失敗したころ）。 */
const OLD_ANSWER_MIN = 3;

/**
 * 出している予測の古さ。`is_old` なら「○分後」と言わない（裏に置いて戻った直後も）。
 * `old_min` は、取り直せずにいるときだけの、何分前のものか。
 */
const ageOf = (is_behind: boolean, made_at: Date | null, now: Date) => {
  const age_min = made_at === null ? 0 : minutesSince(made_at, now);
  const is_old = age_min >= OLD_ANSWER_MIN;
  return { is_old, old_min: is_behind && is_old ? age_min : null };
};

export const useScreen = (texts: Texts, now: Date, notify: (text: string) => void) => {
  const choice = useChoice();
  const viewport = useViewport();
  const { panel, intent, stop_min } = choice;
  const { state: answer, loader, retry } = useStations(viewport.plan, stop_min);
  const data = useMapData(answer.value, intent);
  const port = portOf(choice.panels);
  const picked = usePicked(port, stop_min);
  const open = useOpenPort({ port, data, intent, picked: picked.at, now, texts });
  const trip = useTripPlan(panel, now);
  const playback = usePlayback({
    bbox: bboxOf(viewport.plan),
    loader,
    showStop: (stop) => choice.change({ stop_min: stop }),
    onFail: () => notify(texts.ui.play_failed),
  });
  const { plan } = trip;
  const scene = useMemo<SceneParams>(
    () => ({ data, panel, plan, intent, now, texts }),
    [data, panel, plan, intent, now, texts],
  );
  const markers = useMemo(() => markersOf(scene), [scene]);
  const center = viewport.position?.center ?? null;
  const list = useMemo(() => listOf(scene, center), [scene, center]);
  return {
    choice,
    viewport,
    answer,
    retry,
    data,
    picked,
    open,
    trip,
    playback,
    markers,
    list,
    ...ageOf(answer.is_behind, data.made_at, now),
  };
};

export type Screen = ReturnType<typeof useScreen>;
