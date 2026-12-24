"use client";
/** 地図の印と一覧の行を押したときの動き。**開いている欄で変わる。** */
import { openPort, pickCandidate } from "@/lib/map/panels";
import { portIdOf } from "@/lib/map/station-view";
import type { MapView } from "./marker";
import { cellPlace } from "./marker-lists";
import type { Screen } from "./use-screen";

/** ポートの数の丸を押したとき、どれだけ寄るか（2 段で、ポートが 1 つずつ見える）。 */
const CELL_ZOOM_STEPS = 2;

export const useChoosePort = (
  { choice, data, playback, viewport }: Screen,
  view: MapView | null | undefined,
  rememberOpener: (port_id: string) => void,
) => {
  /** ポートを開く。行き先を選んでいる間は、候補にする。 */
  const choosePort = (id: string): void => {
    const station = data.stations.find((one) => portIdOf(one) === id);
    if (station === undefined) return;
    const { system_id, station_id } = station;
    playback.stop();
    if (choice.panel === null) rememberOpener(id);
    choice.changePanels((panels) =>
      choice.panel?.kind === "destination"
        ? pickCandidate(panels, station)
        : openPort(panels, { system_id, station_id }),
    );
  };

  const tapMarker = (id: string): void => {
    const cell = cellPlace(id);
    if (cell === null) choosePort(id);
    else view?.centerOn(cell, (viewport.position?.zoom ?? 0) + CELL_ZOOM_STEPS);
  };

  return { choosePort, tapMarker };
};
