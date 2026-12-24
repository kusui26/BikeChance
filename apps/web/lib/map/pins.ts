/**
 * 地図のピン（D-61）。**数字は選んだ時刻の確率**で、台数ではない。
 *
 * **同じ場所に 2 つの事業者のポートが在る所**（12/24 に 502 か所）は、左右に少しずらして
 * 両方の数字を見せる。iPhone は 1 つの印にまとめて一覧を出すが、数字のピンに「2」と出すと
 * 確率と読み違える。
 */
import type { FeedStatus, StationCurrent, StationCellsResponse } from "@bikechance/shared";
import type { Chance, Intent } from "./chance";
import { mapChance } from "./outlook";
import type { LngLat } from "./position";
import { canReturnNow, feedOf, portIdOf, type PortId } from "./station-view";

/** ずらす向き。-1 が左、1 が右、0 はそのまま。 */
export type Shift = -1 | 0 | 1;

export type PortPin = {
  readonly id: PortId;
  readonly station: StationCurrent;
  readonly chance: Chance | null;
  readonly shift: Shift;
};

/** 同じ場所とみなす刻み（度）。約 1 m で、iPhone の `MarkerGrouping` と同じ。 */
const SAME_PLACE_DEG = 0.00001;

const placeKey = (station: StationCurrent): string =>
  [station.lat, station.lon].map((value) => Math.round(value / SAME_PLACE_DEG)).join(",");

const placesOf = (stations: readonly StationCurrent[]): ReadonlyMap<string, readonly PortId[]> =>
  stations.reduce<Map<string, readonly PortId[]>>((places, station) => {
    const key = placeKey(station);
    return places.set(key, [...(places.get(key) ?? []), portIdOf(station)]);
  }, new Map());

const shiftOf = (id: PortId, together: readonly PortId[]): Shift => {
  if (together.length < 2) return 0;
  return together.indexOf(id) % 2 === 0 ? -1 : 1;
};

export const portPins = (params: {
  readonly stations: readonly StationCurrent[];
  readonly feeds: readonly FeedStatus[];
  readonly intent: Intent;
  readonly arrival: Date;
}): readonly PortPin[] => {
  const places = placesOf(params.stations);
  return params.stations.map((station) => {
    const id = portIdOf(station);
    const isStale = feedOf(params.feeds, station.system_id)?.stale === true;
    return {
      id,
      station,
      chance: mapChance(station, isStale, params.intent, params.arrival),
      shift: shiftOf(id, places.get(placeKey(station)) ?? []),
    };
  });
};

/** 行き先を選ぶ地図の印。**確率は塗らない**（着く時刻は、選んだポートで変わる。D-58）。 */
export type ReturnPin = {
  readonly id: PortId;
  readonly station: StationCurrent;
  readonly can_return: boolean | null;
  readonly is_origin: boolean;
};

export const returnPins = (params: {
  readonly stations: readonly StationCurrent[];
  readonly feeds: readonly FeedStatus[];
  readonly origin: StationCurrent;
  readonly now: Date;
}): readonly ReturnPin[] =>
  params.stations
    .filter((station) => station.system_id === params.origin.system_id)
    .map((station) => ({
      id: portIdOf(station),
      station,
      can_return: canReturnNow(station, feedOf(params.feeds, station.system_id), params.now),
      is_origin: portIdOf(station) === portIdOf(params.origin),
    }));

/** 広く見たときの、格子ごとのポートの数。 */
export type CellPin = { readonly lat: number; readonly lon: number; readonly count: number };

export const cellPins = (cells: StationCellsResponse["cells"]): readonly CellPin[] =>
  cells.map(({ cell, n_stations }) => ({
    lat: (cell.south + cell.north) / 2,
    lon: (cell.west + cell.east) / 2,
    count: n_stations,
  }));

/** 緯度経度の二乗距離（並べるためだけ。経度の縮みを補正する）。 */
const squaredDistance = (station: StationCurrent, lat: number, lon: number): number => {
  const dLat = station.lat - lat;
  const dLon = (station.lon - lon) * Math.cos((lat * Math.PI) / 180);
  return dLat * dLat + dLon * dLon;
};

/** 一覧に出すポート。**真ん中に近い順**（同じ距離なら ID の順で、並びを揺らさない）。 */
export const nearestPins = <Pin extends Pick<PortPin, "id" | "station">>(
  pins: readonly Pin[],
  center: LngLat,
  limit: number,
): readonly Pin[] =>
  pins
    .map((pin) => ({ pin, distance: squaredDistance(pin.station, center.lat, center.lon) }))
    .sort((a, b) => a.distance - b.distance || a.pin.id.localeCompare(b.pin.id))
    .slice(0, limit)
    .map(({ pin }) => pin);

/** 出している予測のうち、いちばん古い基の観測（地図の下に 1 つだけ書く時刻）。 */
export const oldestBasis = (pins: readonly PortPin[]): Date | null =>
  pins.reduce<Date | null>((oldest, { chance }) => {
    if (chance === null) return oldest;
    return oldest === null || chance.basis < oldest ? chance.basis : oldest;
  }, null);
