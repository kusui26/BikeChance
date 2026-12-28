/**
 * 開いている欄の重なり（ポート → 行き先を選ぶ → 行程）。**判断だけ**で、画面も履歴も触らない。
 *
 * **ブラウザの「戻る」で 1 つずつ閉じる**ので、重なりの深さと履歴の深さをそろえる。
 */
import type { StationCurrent } from "@bikechance/shared";
import type { DepartureStop } from "./arrival";
import type { PortRef } from "./url-state";

export type Panel =
  | { readonly kind: "port"; readonly port: PortRef }
  | {
      readonly kind: "destination";
      readonly origin: StationCurrent;
      readonly candidate: StationCurrent | null;
    }
  | {
      readonly kind: "trip";
      readonly origin: StationCurrent;
      readonly destination: StationCurrent;
      readonly departure_min: DepartureStop;
    };

export type Panels = readonly Panel[];

export const DEFAULT_DEPARTURE: DepartureStop = 5;

export const topPanel = (panels: Panels): Panel | null => panels.at(-1) ?? null;

const replaceTop = (panels: Panels, panel: Panel): Panels => [...panels.slice(0, -1), panel];

/** ポートを開く。**別のポートを開いていれば、差し替える**（戻るたびに前のポートが出ない）。 */
export const openPort = (panels: Panels, port: PortRef): Panels =>
  topPanel(panels)?.kind === "port"
    ? replaceTop(panels, { kind: "port", port })
    : [{ kind: "port", port }];

export const chooseDestination = (panels: Panels, origin: StationCurrent): Panels => [
  ...panels,
  { kind: "destination", origin, candidate: null },
];

/** 行き先の候補。**出発のポートは選べない。** */
export const pickCandidate = (panels: Panels, station: StationCurrent): Panels => {
  const top = topPanel(panels);
  if (top?.kind !== "destination") return panels;
  const isOrigin =
    station.system_id === top.origin.system_id && station.station_id === top.origin.station_id;
  if (isOrigin || station.system_id !== top.origin.system_id) return panels;
  return replaceTop(panels, { ...top, candidate: station });
};

/** 行き先を決める。**選ぶ欄と差し替える**（戻ると、ポートの画面に帰る）。 */
export const decideDestination = (panels: Panels): Panels => {
  const top = topPanel(panels);
  if (top?.kind !== "destination" || top.candidate === null) return panels;
  return replaceTop(panels, {
    kind: "trip",
    origin: top.origin,
    destination: top.candidate,
    departure_min: DEFAULT_DEPARTURE,
  });
};

export const changeDestination = (panels: Panels): Panels => {
  const top = topPanel(panels);
  return top?.kind === "trip"
    ? replaceTop(panels, { kind: "destination", origin: top.origin, candidate: null })
    : panels;
};

export const changeDeparture = (panels: Panels, departure_min: DepartureStop): Panels => {
  const top = topPanel(panels);
  return top?.kind === "trip" ? replaceTop(panels, { ...top, departure_min }) : panels;
};

/** 履歴の深さに合わせる（「戻る」のとき）。 */
export const trimTo = (panels: Panels, depth: number): Panels =>
  panels.slice(0, Math.max(0, depth));
