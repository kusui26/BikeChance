/** 地図と一覧に何を出すか。**開いている欄で変わる**（確率 → いま返せるか → 行程の両端）。 */
import type { Intent } from "@/lib/map/chance";
import type { Texts } from "@/lib/map/copies";
import type { Panel } from "@/lib/map/panels";
import { nearestPins, returnPins, type ReturnPin } from "@/lib/map/pins";
import type { LngLat } from "@/lib/map/position";
import { portIdOf, type PortId } from "@/lib/map/station-view";
import type { TripPlan } from "@/lib/map/trip";
import { portRow, returnRow, type ListRow } from "./list-rows";
import type { MarkerList } from "./marker";
import {
  NO_MARKERS,
  cellMarkers,
  endMarkers,
  portMarkers,
  returnMarkers,
  tripMarkers,
} from "./marker-lists";
import type { MapData } from "./use-map-data";

export type SceneParams = {
  readonly data: MapData;
  readonly panel: Panel | null;
  readonly plan: TripPlan | null;
  readonly intent: Intent;
  readonly now: Date;
  readonly texts: Texts;
};

/** 一覧に出す数。**地図に出ている数は、別に言う。** */
const LIST_LIMIT = 40;

const destinationsOf = ({ data, panel, now }: SceneParams): readonly ReturnPin[] =>
  panel?.kind === "destination"
    ? returnPins({ stations: data.stations, feeds: data.feeds, origin: panel.origin, now })
    : [];

const openPortId = (panel: Panel | null): PortId | null =>
  panel?.kind === "port" ? portIdOf(panel.port) : null;

export const markersOf = (params: SceneParams): MarkerList => {
  const { data, panel, plan, texts } = params;
  if (panel?.kind === "trip") {
    return plan === null ? endMarkers(panel, texts) : tripMarkers(plan, texts);
  }
  if (data.cells.length > 0) return cellMarkers(data.cells);
  if (panel?.kind === "destination") {
    const { candidate } = panel;
    const chosen = candidate === null ? null : portIdOf(candidate);
    return returnMarkers(destinationsOf(params), chosen, texts);
  }
  return data.pins.length === 0 ? NO_MARKERS : portMarkers(data.pins, openPortId(panel));
};

export type SceneList = { readonly rows: readonly ListRow[]; readonly total: number };

/** 一覧の行。**見えている所の真ん中に近い順。** */
export const listOf = (params: SceneParams, center: LngLat | null): SceneList => {
  const { data, panel, intent, now, texts } = params;
  if (center === null) return { rows: [], total: 0 };
  const around = { feeds: data.feeds, now, texts };
  if (panel?.kind === "destination") {
    const pins = destinationsOf(params).filter((pin) => !pin.is_origin);
    const rows = nearestPins(pins, center, LIST_LIMIT).map((pin) => returnRow(pin, around));
    return { rows, total: pins.length };
  }
  const nearest = nearestPins(data.pins, center, LIST_LIMIT);
  return { rows: nearest.map((pin) => portRow(pin, intent, around)), total: data.pins.length };
};
