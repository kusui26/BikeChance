/**
 * `/v1` の URL を組む。**iPhone（`V1Client.swift`）と 1 字も違わない形にする**——同じ URL なら、
 * CDN の控えを iPhone と分け合える。`URLSearchParams` は `,` と `:` を `%2C`・`%3A` に変えて
 * しまい、別の URL になるので使わない。
 */
import { formatBbox, type Bbox, type SystemId } from "@bikechance/shared";

/** 秒までの ISO 8601（`2026-12-24T11:30:00Z`）。格子の時刻なので、ミリ秒は無い。 */
const timestamp = (at: Date): string => `${at.toISOString().slice(0, 19)}Z`;

export type V1Path = `/v1/${string}`;

export const stationsPath = (bbox: Bbox, at: Date): V1Path =>
  `/v1/stations?bbox=${formatBbox(bbox)}&at=${timestamp(at)}`;

export const stationPath = (system_id: SystemId, station_id: string): V1Path =>
  `/v1/stations/${system_id}/${encodeURIComponent(station_id)}`;

/** 所要（`ride_min`）は渡さない。**サーバーが直線距離から概算し、画面がそう添える。** */
export const tripPath = (params: {
  readonly system_id: SystemId;
  readonly from_id: string;
  readonly to_id: string;
  readonly depart_at: Date;
}): V1Path =>
  // 1 つの字にまとめて書く（足し算にすると、型が `/v1/…` だと分からなくなる）
  `/v1/trip-check?system=${params.system_id}&from=${encodeURIComponent(params.from_id)}&to=${encodeURIComponent(params.to_id)}&depart_at=${timestamp(params.depart_at)}`;
