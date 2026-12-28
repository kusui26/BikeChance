import { describe, expect, it } from "vitest";
import { stationPath, stationsPath, tripPath } from "./v1-url";

const AT = new Date("2026-12-24T11:50:00.000Z");

describe("`/v1` の URL は、iPhone と 1 字も違わない（CDN の控えを分け合う）", () => {
  it("範囲と時刻は、区切りの `,` と `:` をそのまま書く", () => {
    expect(stationsPath({ west: 139.76, south: 35.67, east: 139.8, north: 35.7 }, AT)).toBe(
      "/v1/stations?bbox=139.76,35.67,139.8,35.7&at=2026-12-24T11:50:00Z",
    );
  });

  it("ポート", () => {
    expect(stationPath("docomo-cycle", "10023")).toBe("/v1/stations/docomo-cycle/10023");
  });

  it("行程は、所要を渡さない（サーバーが概算し、そう添える）", () => {
    const path = tripPath({
      system_id: "hellocycling",
      from_id: "17",
      to_id: "6339",
      depart_at: AT,
    });
    expect(path).toBe(
      "/v1/trip-check?system=hellocycling&from=17&to=6339&depart_at=2026-12-24T11:50:00Z",
    );
    expect(path).not.toContain("ride_min");
  });

  it("ID に道や条件の字が在っても、別の口を指さない", () => {
    expect(stationPath("docomo-cycle", "../meta?x=1")).toBe(
      "/v1/stations/docomo-cycle/..%2Fmeta%3Fx%3D1",
    );
  });
});
