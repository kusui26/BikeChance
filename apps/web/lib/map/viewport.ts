/**
 * 地図の範囲から、`/v1/stations` に何を頼むかを決める（iPhone の `Bbox.swift` と同じ丸め）。
 *
 * **範囲は 0.01 度の格子に丸めてから送る。** 細かい位置を送らず、近い要求が同じ URL になる。
 * 広く見たときは、サーバーがポートの代わりに格子ごとの数を返す（`planCells`）。
 */
import {
  BBOX_MAX_SPAN_DEG,
  BBOX_QUANTUM_DEG,
  bboxSpans,
  planCells,
  quantizeBbox,
  type Bbox,
} from "@bikechance/shared";

export type ViewportPlan =
  /** ポートが 1 つずつ返る。 */
  | { readonly kind: "ports"; readonly bbox: Bbox }
  /** 格子ごとの数が返る（確率は出さない）。 */
  | { readonly kind: "cells"; readonly bbox: Bbox }
  /** 広すぎて頼めない。 */
  | { readonly kind: "too_wide" };

const inQuanta = (degrees: number): number => Math.round(degrees / BBOX_QUANTUM_DEG);

const isRequestable = (bbox: Bbox): boolean => {
  const spans = bboxSpans(bbox);
  const longest = Math.max(inQuanta(spans.lat), inQuanta(spans.lon));
  return spans.lat > 0 && spans.lon > 0 && longest <= inQuanta(BBOX_MAX_SPAN_DEG);
};

export const planViewport = (visible: Bbox): ViewportPlan => {
  const bbox = quantizeBbox(visible);
  if (!isRequestable(bbox)) return { kind: "too_wide" };
  return { kind: planCells(bbox).aggregation === "station" ? "ports" : "cells", bbox };
};

export const isSameBbox = (left: Bbox, right: Bbox): boolean =>
  left.west === right.west &&
  left.south === right.south &&
  left.east === right.east &&
  left.north === right.north;
