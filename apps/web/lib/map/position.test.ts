import { describe, expect, it } from "vitest";
import { positionAround, START, START_ZOOM } from "./position";
import { planViewport } from "./viewport";

const PHONE = { width_px: 390, height_px: 664 } as const;

describe("positionAround", () => {
  it("真ん中と縮尺は、渡したまま", () => {
    const at = positionAround(START, START_ZOOM, PHONE);
    expect(at.center).toEqual(START);
    expect(at.zoom).toBe(START_ZOOM);
  });

  it("**MapLibre が返す範囲と同じ**（6.23.1 の `getBounds()` を 2026-12-24 に測った値）", () => {
    const { bbox } = positionAround(START, START_ZOOM, PHONE);
    expect(bbox.west).toBeCloseTo(139.7623185634298, 9);
    expect(bbox.south).toBeCloseTo(35.67458866381084, 9);
    expect(bbox.east).toBeCloseTo(139.7719314365699, 9);
    expect(bbox.north).toBeCloseTo(35.68788278244823, 9);
  });

  it("縮尺が 1 上がると、範囲は半分になる", () => {
    const [near, far] = [16, 15].map((zoom) => positionAround(START, zoom, PHONE).bbox);
    const span = (at: typeof near) => (at === undefined ? 0 : at.east - at.west);
    expect(span(far) / span(near)).toBeCloseTo(2, 6);
  });

  it("開いたときの範囲では、スマートフォンでもパソコンでもポートが 1 つずつ返る", () => {
    const desktop = { width_px: 1520, height_px: 1000 };
    [PHONE, desktop].forEach((size) => {
      expect(planViewport(positionAround(START, START_ZOOM, size).bbox).kind).toBe("ports");
    });
  });
});
