/**
 * 地図の位置と、見えている範囲（Web メルカトル）。**地図の部品が届く前にも、同じ範囲を計算できる**
 * ——ポートの予測を先に頼んでおける。地図を描けない端末でも、一覧の範囲をこれで決める。
 */
import type { Bbox } from "@bikechance/shared";

export type LngLat = { readonly lon: number; readonly lat: number };
export type MapPosition = { readonly bbox: Bbox; readonly center: LngLat; readonly zoom: number };
export type SizePx = { readonly width_px: number; readonly height_px: number };

/** 東京駅のまわり（iPhone と同じ所から始める）。 */
export const START: LngLat = { lon: 139.767125, lat: 35.681236 };
export const START_ZOOM = 14.8;

/** 縮尺 0 の地図の幅（MapLibre と同じ）。 */
const WORLD_PX = 512;
const FULL_CIRCLE_DEG = 360;
const DEG_TO_RAD = Math.PI / 180;

/** 緯度を、北の端 0・南の端 1 の縦の位置にする。 */
const yOf = (lat: number): number =>
  (1 - Math.log(Math.tan(Math.PI / 4 + (lat * DEG_TO_RAD) / 2)) / Math.PI) / 2;

const latOf = (y: number): number => Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) / DEG_TO_RAD;

export const positionAround = (center: LngLat, zoom: number, size: SizePx): MapPosition => {
  const world_px = WORLD_PX * 2 ** zoom;
  const half_lon = (size.width_px / 2 / world_px) * FULL_CIRCLE_DEG;
  const half_y = size.height_px / 2 / world_px;
  const y = yOf(center.lat);
  return {
    bbox: {
      west: center.lon - half_lon,
      south: latOf(y + half_y),
      east: center.lon + half_lon,
      north: latOf(y - half_y),
    },
    center,
    zoom,
  };
};
