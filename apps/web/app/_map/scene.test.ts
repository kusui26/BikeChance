import { describe, expect, it } from "vitest";
import { addMinutes } from "@/lib/map/clock";
import { textsOf } from "@/lib/map/copies";
import type { Panel } from "@/lib/map/panels";
import { portPins } from "@/lib/map/pins";
import { TEST_NOW, testFeed, testStation, testTrip } from "@/lib/map/test-data";
import { makeTrip } from "@/lib/map/trip";
import { cellPlace } from "./marker-lists";
import { listOf, markersOf, type SceneParams } from "./scene";

const HERE = testStation({ station_id: "1", name: "ここ" });
const NEAR = testStation({ station_id: "2", name: "近く", lon: 139.7605, docks: 0 });
const FAR = testStation({ station_id: "3", name: "遠く", lon: 139.78, forecast: null });
const OTHER = testStation({ system_id: "hellocycling", station_id: "9", lon: 139.761 });
const STATIONS = [FAR, OTHER, NEAR, HERE];
const FEEDS = [testFeed("docomo-cycle"), testFeed("hellocycling")];
const CENTER = { lon: HERE.lon, lat: HERE.lat };
const ARRIVAL = addMinutes(TEST_NOW, 30);

const params = (overrides: Partial<SceneParams> = {}): SceneParams => ({
  data: {
    stations: STATIONS,
    feeds: FEEDS,
    pins: portPins({ stations: STATIONS, feeds: FEEDS, intent: "borrow", arrival: ARRIVAL }),
    cells: [],
    arrival: ARRIVAL,
    in_min: 30,
    basis: null,
    made_at: TEST_NOW,
  },
  panel: null,
  plan: null,
  intent: "borrow",
  now: TEST_NOW,
  texts: textsOf("ja"),
  ...overrides,
});

const labels = (scene: SceneParams) =>
  markersOf(scene).markers.map((marker) => [marker.id, marker.near.shape.label]);

describe("地図に出す印", () => {
  it("はじめは、選んだ時刻の確率。予測の無いポートは「–」", () => {
    expect(labels(params())).toEqual([
      ["docomo-cycle/3", "–"],
      ["hellocycling/9", "90"],
      ["docomo-cycle/2", "90"],
      ["docomo-cycle/1", "90"],
    ]);
    expect(markersOf(params()).selected).toBeNull();
  });

  it("開いたポートは、大きく縁をつけて出す", () => {
    const port = { system_id: "docomo-cycle", station_id: "2" } as const;
    const { selected } = markersOf(params({ panel: { kind: "port", port } }));
    expect(selected).toMatchObject({
      id: "docomo-cycle/2",
      near: { shape: { is_selected: true } },
    });
  });

  it("**行き先を選ぶ間は、同じ事業者のポートだけを、いま返せるかで出す**（確率は出さない）", () => {
    const panel: Panel = { kind: "destination", origin: HERE, candidate: null };
    const scene = markersOf(params({ panel }));
    expect(labels(params({ panel }))).toEqual([
      ["docomo-cycle/3", "✓"],
      ["docomo-cycle/2", "×"],
      ["docomo-cycle/1", "出発"],
    ]);
    // 出発のポートは押せない（同じポートへは返しに行かない）
    expect(scene.markers.map((marker) => marker.is_tappable)).toEqual([true, true, false]);
  });

  it("行程では、両端と、近くの代わりだけを出す（どれも押せない）", () => {
    const panel: Panel = { kind: "trip", origin: HERE, destination: FAR, departure_min: 5 };
    expect(labels(params({ panel }))).toEqual([
      ["docomo-cycle/1", "出発"],
      ["docomo-cycle/3", "到着"],
    ]);
    const plan = makeTrip(testTrip(), TEST_NOW);
    const scene = params({ panel, plan });
    // 代わりの数字は、到着の側なので「返せる」確率
    expect(labels(scene)).toEqual([
      ["docomo-cycle/3", "20"],
      ["docomo-cycle/1", "出発"],
      ["docomo-cycle/2", "到着"],
    ]);
    expect(markersOf(scene).markers.every((marker) => !marker.is_tappable)).toBe(true);
  });

  it("広く見たときは、ポートの数。押すと、その場所が分かる", () => {
    const { data } = params();
    const cells = [{ lat: 35.7, lon: 139.7, count: 12 }];
    const scene = markersOf(params({ data: { ...data, stations: [], pins: [], cells } }));
    expect(scene.markers.map((marker) => marker.near.shape.label)).toEqual(["12"]);
    expect(cellPlace(scene.markers[0]?.id ?? "")).toEqual({ lon: 139.7, lat: 35.7 });
    expect(cellPlace("docomo-cycle/1")).toBeNull();
  });

  it("**同じ名前の絵は、同じ形**（地図は、同じ名前の絵を 1 度しか描かない）", () => {
    const scenes = [
      params(),
      params({ panel: { kind: "destination", origin: HERE, candidate: NEAR } }),
      params({ panel: { kind: "port", port: { system_id: "docomo-cycle", station_id: "1" } } }),
    ];
    const shapes = scenes
      .map(markersOf)
      .flatMap(({ markers, selected }) => (selected === null ? markers : [...markers, selected]))
      .flatMap((marker) => (marker.far === undefined ? [marker.near] : [marker.near, marker.far]));
    const byName = new Map(shapes.map(({ name, shape }) => [name, JSON.stringify(shape)]));
    for (const { name, shape } of shapes) {
      expect(JSON.stringify(shape)).toBe(byName.get(name));
    }
  });
});

describe("一覧に出す行", () => {
  it("見えている所の真ん中に近い順", () => {
    const { rows, total } = listOf(params(), CENTER);
    expect(rows.map((row) => row.name)).toEqual(["ここ", "近く", "テスト", "遠く"]);
    expect(total).toBe(4);
  });

  it("行き先を選ぶ間は、返せるかどうか。出発のポートは入れない", () => {
    const panel: Panel = { kind: "destination", origin: HERE, candidate: null };
    const { rows } = listOf(params({ panel }), CENTER);
    expect(rows.map((row) => [row.name, row.badge.text, row.badge.spoken])).toEqual([
      ["近く", "×", "返せない"],
      ["遠く", "✓", "いま返せる"],
    ]);
  });

  it("地図の位置がまだ分からなければ、空", () => {
    expect(listOf(params(), null)).toEqual({ rows: [], total: 0 });
  });
});
