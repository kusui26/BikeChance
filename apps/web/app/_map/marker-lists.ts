/** 地図に置く印の並びを作る（確率のピン・行き先を選ぶ丸・行程の両端・ポートの数）。 */
import type { StationCurrent } from "@bikechance/shared";
import type { Chance } from "@/lib/map/chance";
import type { Texts } from "@/lib/map/copies";
import type { CellPin, PortPin, ReturnPin } from "@/lib/map/pins";
import type { LngLat } from "@/lib/map/position";
import { portIdOf, type PortId } from "@/lib/map/station-view";
import type { TripAlternative, TripEndpoint, TripPlan } from "@/lib/map/trip";
import type { Marker, MarkerList } from "./marker";
import {
  countShape,
  dotPin,
  endShape,
  numberPin,
  returnDot,
  returnShape,
  selectedPin,
  type NamedShape,
} from "./pin-shapes";

export const NO_MARKERS: MarkerList = { markers: [], selected: null };

/** 行程の両端は、ほかの印より上に描く。 */
const END_ORDER = 1_000;

/** 南のものほど上に描く（手前にあるように見える）。 */
const markerAt = (station: StationCurrent, near: NamedShape): Marker => ({
  id: portIdOf(station),
  lon: station.lon,
  lat: station.lat,
  near,
  shift: 0,
  order: -station.lat,
  is_tappable: true,
});

// ── 確率のピン ──────────────────────────────────────────────────

const portMarker = (pin: PortPin): Marker => ({
  ...markerAt(pin.station, numberPin(pin.chance)),
  far: dotPin(pin.chance),
  shift: pin.shift,
});

export const portMarkers = (pins: readonly PortPin[], selected: PortId | null): MarkerList => {
  const chosen = pins.find((pin) => pin.id === selected);
  return {
    markers: pins.map(portMarker),
    selected:
      chosen === undefined
        ? null
        : { ...markerAt(chosen.station, selectedPin(chosen.chance)), shift: chosen.shift },
  };
};

// ── 行き先を選ぶ ────────────────────────────────────────────────

const endMarker = (station: StationCurrent, label: string): Marker => ({
  ...markerAt(station, endShape(label)),
  order: END_ORDER,
  is_tappable: false,
});

const returnMarker = (pin: ReturnPin, texts: Texts): Marker =>
  pin.is_origin
    ? endMarker(pin.station, texts.ui.origin)
    : { ...markerAt(pin.station, returnShape(pin, false)), far: returnDot(pin) };

export const returnMarkers = (
  pins: readonly ReturnPin[],
  candidate: PortId | null,
  texts: Texts,
): MarkerList => {
  const chosen = pins.find((pin) => pin.id === candidate);
  return {
    markers: pins.map((pin) => returnMarker(pin, texts)),
    selected: chosen === undefined ? null : markerAt(chosen.station, returnShape(chosen, true)),
  };
};

// ── 行程 ────────────────────────────────────────────────────────

const chanceOrNull = (chance: TripAlternative["chance"]): Chance | null =>
  typeof chance === "string" ? null : chance;

const alternativeMarkers = (endpoint: TripEndpoint): readonly Marker[] =>
  endpoint.alternatives.map(({ station, chance }) => ({
    ...markerAt(station, numberPin(chanceOrNull(chance))),
    is_tappable: false,
  }));

type Ends = { readonly origin: StationCurrent; readonly destination: StationCurrent };

/** 行程の両端だけ（答えが届くまで）。 */
export const endMarkers = ({ origin, destination }: Ends, texts: Texts): MarkerList => ({
  markers: [endMarker(origin, texts.ui.origin), endMarker(destination, texts.ui.destination)],
  selected: null,
});

/** 両端と、近くの代わり。**代わりの数字は、出発側が借りられる・到着側が返せる確率。** */
export const tripMarkers = ({ from, to }: TripPlan, texts: Texts): MarkerList => ({
  markers: [
    ...alternativeMarkers(from),
    ...alternativeMarkers(to),
    ...endMarkers({ origin: from.station, destination: to.station }, texts).markers,
  ],
  selected: null,
});

// ── 広く見たとき ────────────────────────────────────────────────

/** 押すと、そこへ寄る。ID に場所を入れておく。 */
const CELL_PREFIX = "cell:";

export const cellMarkers = (cells: readonly CellPin[]): MarkerList => ({
  markers: cells.map((cell) => ({
    id: `${CELL_PREFIX}${cell.lon},${cell.lat}`,
    lon: cell.lon,
    lat: cell.lat,
    near: countShape(cell.count),
    shift: 0,
    order: cell.count,
    is_tappable: true,
  })),
  selected: null,
});

/** 押した格子の場所。ポートの印なら null。 */
export const cellPlace = (id: string): LngLat | null => {
  if (!id.startsWith(CELL_PREFIX)) return null;
  const [lon, lat] = id.slice(CELL_PREFIX.length).split(",").map(Number);
  return lon === undefined || lat === undefined ? null : { lon, lat };
};
