import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { stationCellsResponseSchema } from "@bikechance/shared";
import { describe, expect, it } from "vitest";
import { BAND_COLORS, BAND_TEXT_COLORS, NO_FORECAST_COLOR, contrastRatio } from "./pin-images";
import { cellPins, nearestPins, portPins, returnPins } from "./pins";
import { TEST_NOW as NOW, testFeed, testStation } from "./test-data";

const ARRIVAL = new Date("2026-12-24T11:50:00Z");

const FEEDS = [testFeed("docomo-cycle"), testFeed("hellocycling")];

describe("数字のピン", () => {
  it("借りる・返すで、別の確率を出す", () => {
    const pins = (intent: "borrow" | "return") =>
      portPins({ stations: [testStation({})], feeds: FEEDS, intent, arrival: ARRIVAL });
    expect(pins("borrow")[0]?.chance?.percent).toBe(90);
    expect(pins("return")[0]?.chance?.percent).toBe(20);
  });

  it("予測が無い・事業者の更新が止まっているときは、数字を出さない", () => {
    const pins = portPins({
      stations: [testStation({ forecast: null }), testStation({ station_id: "2" })],
      feeds: [testFeed("docomo-cycle", true)],
      intent: "borrow",
      arrival: ARRIVAL,
    });
    expect(pins.map((pin) => pin.chance)).toEqual([null, null]);
  });

  it("**同じ場所の 2 つの事業者は、左右にずらして両方見せる**", () => {
    const pins = portPins({
      stations: [
        testStation({}),
        testStation({ station_id: "9", lat: 35.7 }),
        testStation({ system_id: "hellocycling", station_id: "5", lon: 139.760004 }),
      ],
      feeds: FEEDS,
      intent: "borrow",
      arrival: ARRIVAL,
    });
    expect(pins.map((pin) => [pin.id, pin.shift])).toEqual([
      ["docomo-cycle/1", -1],
      ["docomo-cycle/9", 0],
      ["hellocycling/5", 1],
    ]);
  });

  it("一覧は、真ん中に近い順。同じ距離なら ID の順", () => {
    const pins = portPins({
      stations: [
        testStation({ station_id: "far", lat: 35.7 }),
        testStation({ station_id: "b", lat: 35.681 }),
        testStation({ station_id: "a", lat: 35.679 }),
        testStation({ station_id: "here" }),
      ],
      feeds: FEEDS,
      intent: "borrow",
      arrival: ARRIVAL,
    });
    const ids = (limit: number) =>
      nearestPins(pins, { lat: 35.68, lon: 139.76 }, limit).map((pin) => pin.station.station_id);
    expect(ids(10)).toEqual(["here", "a", "b", "far"]);
    expect(ids(2)).toEqual(["here", "a"]);
  });
});

describe("行き先を選ぶ地図", () => {
  const origin = testStation({});
  const pins = returnPins({
    stations: [
      origin,
      testStation({ station_id: "full", docks: 0 }),
      testStation({ station_id: "stopped", is_returning: false }),
      testStation({ station_id: "old", observed_at: "2026-12-24T10:00:00.000Z" }),
      testStation({ system_id: "hellocycling", station_id: "5" }),
    ],
    feeds: FEEDS,
    origin,
    now: NOW,
  });

  it("**同じ事業者のポートだけ**を出す（借りた自転車は、よそに返せない）", () => {
    expect(pins.map((pin) => pin.station.system_id)).not.toContain("hellocycling");
  });

  it("色は「いま返せるか」だけ。古い値は、分からないにする", () => {
    expect(pins.map((pin) => [pin.station.station_id, pin.can_return])).toEqual([
      ["1", true],
      ["full", false],
      ["stopped", false],
      ["old", null],
    ]);
    expect(pins.filter((pin) => pin.is_origin).map((pin) => pin.station.station_id)).toEqual(["1"]);
  });
});

describe("広く見たとき", () => {
  it("本番のセルの応答から、格子の真ん中に数を置く", () => {
    const file =
      "../../../ios/BikeChanceCore/Tests/BikeChanceCoreTests/Fixtures/stations_cells.json";
    const raw: unknown = JSON.parse(
      readFileSync(fileURLToPath(new URL(file, import.meta.url)), "utf8"),
    );
    // 2026-09-27 の応答には、前置きが無い
    const response = stationCellsResponseSchema.omit({ attribution_preface: true }).parse(raw);
    const pins = cellPins(response.cells);
    expect(pins).toHaveLength(response.count);
    const first = response.cells[0]?.cell;
    expect(pins[0]?.lat).toBeCloseTo(((first?.south ?? 0) + (first?.north ?? 0)) / 2, 9);
    expect(pins.every((pin) => pin.count > 0)).toBe(true);
  });
});

describe("色", () => {
  const MIN_RATIO = 4.5;

  it("ピンの数字は、どの色の上でも読める濃さ", () => {
    for (const color of [...Object.values(BAND_COLORS), NO_FORECAST_COLOR]) {
      expect(contrastRatio(color.fill, color.ink)).toBeGreaterThanOrEqual(MIN_RATIO);
    }
  });

  it("段の色の字は、白い地と薄い灰の地の上で読める濃さ", () => {
    for (const color of Object.values(BAND_TEXT_COLORS)) {
      expect(contrastRatio(color, "#ffffff")).toBeGreaterThanOrEqual(MIN_RATIO);
      expect(contrastRatio(color, "#f4f6f8")).toBeGreaterThanOrEqual(MIN_RATIO);
    }
  });
});
