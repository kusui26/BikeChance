"use client";
/** 地図を動かす所：開いたポートを見せる・行程の両端を収める・現在地へ移る。 */
import type { StationCurrent } from "@bikechance/shared";
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import type { UiCopy } from "@/lib/map/ui-copy";
import type { Panel } from "@/lib/map/panels";
import {
  START,
  START_ZOOM,
  positionAround,
  type LngLat,
  type MapPosition,
} from "@/lib/map/position";
import { portIdOf } from "@/lib/map/station-view";
import type { MapView } from "./marker";
import { useLocate } from "./use-locate";
import type { Screen } from "./use-screen";

const HERE_ZOOM = 15.5;
/** 開いた欄が、画面の高さのうち覆う割合（`.sheet` の `max-height` と同じ）。 */
const PANEL_COVER = 0.7;

/** 欄が地図の左に並んでいるか（決めるのは CSS。狭い画面では、地図の下の側を覆う）。 */
const isBeside = (sheet: HTMLElement): boolean =>
  getComputedStyle(sheet).getPropertyValue("--layout").trim() === "side";

/** 欄が覆う高さ（px）。**中身が届くと伸びる欄は、伸びた後の高さで数える。** */
const coveredPx = (sheet: HTMLElement | null, panel: Panel | null): number => {
  if (sheet === null || isBeside(sheet)) return 0;
  const willGrow = panel?.kind === "port" || panel?.kind === "trip";
  return Math.max(sheet.offsetHeight, willGrow ? window.innerHeight * PANEL_COVER : 0);
};

const sizeOf = (box: HTMLElement) => ({
  width_px: box.clientWidth,
  height_px: box.clientHeight,
});

type Params = {
  readonly ui: UiCopy;
  readonly screen: Screen;
  readonly sheet: RefObject<HTMLDivElement | null>;
  readonly map_box: RefObject<HTMLDivElement | null>;
  readonly notify: (text: string) => void;
};

export const useMapControl = ({ ui, screen, sheet, map_box, notify }: Params) => {
  /** 地図ができる前は undefined、描けない端末では null。 */
  const [view, setView] = useState<MapView | null | undefined>(undefined);
  const { panel } = screen.choice;
  const { onMove } = screen.viewport;

  // 地図の部品が届く前に、同じ範囲の予測を頼んでおく
  useEffect(() => {
    if (map_box.current === null) return;
    onMove(positionAround(START, START_ZOOM, sizeOf(map_box.current)));
  }, [map_box, onMove]);

  // 許可の返事が来たときの地図を使う（押してから、許可するまでの間に地図ができることがある）
  const latest_view = useRef(view);
  useEffect(() => {
    latest_view.current = view;
  }, [view]);
  const goHere = useCallback(
    (here: LngLat) => {
      if (latest_view.current) latest_view.current.centerOn(here, HERE_ZOOM);
      else if (map_box.current !== null)
        onMove(positionAround(here, HERE_ZOOM, sizeOf(map_box.current)));
    },
    [map_box, onMove],
  );
  const location = useLocate({ ui, onFound: goHere, onFail: notify });

  useReveal(view, screen);
  return {
    view,
    setView,
    location,
    onMove: (position: MapPosition) => onMove(position),
    startAt: () => screen.viewport.position,
    coveredPx: () => coveredPx(sheet.current, panel),
  };
};

/** 見せたいポート：開いたポートか、行き先の候補。 */
const focusOf = ({ choice, open }: Screen): StationCurrent | null => {
  const { panel } = choice;
  if (panel?.kind === "destination") return panel.candidate;
  return panel?.kind === "port" ? open.station : null;
};

/** 開いたポートと行程の両端が、欄に隠れないようにする。 */
const useReveal = (view: MapView | null | undefined, screen: Screen): void => {
  const focus = focusOf(screen);
  const focus_id = focus === null ? null : portIdOf(focus);
  useEffect(() => {
    if (view && focus !== null) view.reveal(focus);
    // ポートを替えたときだけ。取り直して値が変わっても、地図は動かさない
  }, [view, focus_id]);

  const { panel } = screen.choice;
  const trip = panel?.kind === "trip" ? panel : null;
  useEffect(() => {
    // 行程を離れたら、選んでいたときの見え方に戻す
    if (view && trip !== null) return view.fit([trip.origin, trip.destination]);
  }, [view, trip?.origin, trip?.destination]);
};
