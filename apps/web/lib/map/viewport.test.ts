import { CELL_STATION_MAX_SPAN_DEG } from "@bikechance/shared";
import { describe, expect, it } from "vitest";
import { iosFile } from "../site/swift-sources";
import { isSameBbox, planViewport } from "./viewport";

const box = (west: number, south: number, width: number, height = width) => ({
  west,
  south,
  east: west + width,
  north: south + height,
});

describe("範囲から、頼むものを決める", () => {
  it("**外側へ 0.01 度に丸める**（細かい位置を送らない）", () => {
    expect(planViewport(box(139.7613, 35.6751, 0.0081, 0.0104))).toEqual({
      kind: "ports",
      bbox: { west: 139.76, south: 35.67, east: 139.77, north: 35.69 },
    });
  });

  it("丸めた後の長い辺が 8 格子まではポート、9 格子からは格子ごとの数", () => {
    expect(planViewport(box(139.76, 35.67, 0.08)).kind).toBe("ports");
    expect(planViewport(box(139.7601, 35.67, 0.08)).kind).toBe("cells");
    expect(planViewport(box(139.76, 35.67, 0.02, 0.09)).kind).toBe("cells");
  });

  it("0.5 度を超えたら頼まない", () => {
    expect(planViewport(box(139.5, 35.5, 0.5)).kind).toBe("cells");
    expect(planViewport(box(139.505, 35.5, 0.5)).kind).toBe("too_wide");
    expect(planViewport(box(130, 30, 12)).kind).toBe("too_wide");
  });

  it("面積の無い範囲（地図の初期化中）は頼まない", () => {
    expect(planViewport(box(139.76, 35.67, 0)).kind).toBe("too_wide");
  });

  it("ポートで返る上限は、iPhone と同じ", () => {
    const swift = iosFile("BikeChanceCore/Sources/BikeChanceCore/Bbox.swift");
    expect(swift).toContain(`static let requestMaxSpanDegrees = ${CELL_STATION_MAX_SPAN_DEG}`);
  });

  it("同じ範囲かどうかは、4 辺で比べる", () => {
    expect(isSameBbox(box(1, 2, 3), box(1, 2, 3))).toBe(true);
    expect(isSameBbox(box(1, 2, 3), box(1, 2, 3, 4))).toBe(false);
  });
});
