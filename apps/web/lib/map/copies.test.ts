import { describe, expect, it } from "vitest";
import { swiftSources } from "../site/swift-sources";
import { ARRIVAL_STOPS_MIN, DEPARTURE_STOPS_MIN } from "./arrival";
import { MAP_CREDITS, baseMapOrder, isCoarseLabelLayer, isDistractingLayer } from "./base-map";
import { LANGS } from "./copy";
import { textsOf } from "./copies";

const strings = (node: unknown): readonly string[] => {
  if (typeof node === "string") return [node];
  return typeof node === "object" && node !== null ? Object.values(node).flatMap(strings) : [];
};

describe("言葉", () => {
  it("Web だけの言葉のうち、iPhone にも在るものは同じ字にする", () => {
    const { ui } = textsOf("ja");
    const shared = [
      ui.check_trip,
      ui.check_trip_note,
      ui.official_app,
      ui.map_arrival,
      ui.retry,
      ui.loading,
      ui.zoom_in,
      ui.now,
      ui.trip_title,
      ui.choose_departure,
      ui.return_here,
      ui.locate,
      ui.about,
      ui.station_facts,
      ui.credit_title,
      ui.trend_hint,
      ui.unbounded_note,
      ui.failure.offline,
      ui.failure.malformed,
    ];
    const swift = swiftSources();
    for (const text of shared) expect(swift).toContain(`"${text}"`);
  });

  it("公式アプリの行の文も、iPhone の組み立てと同じ", () => {
    const note = textsOf("ja").ui.official_app_note("HELLO CYCLING", true);
    expect(note).toBe("HELLO CYCLING で、このポートを開きます");
    expect(swiftSources()).toContain('"\\(name) で、このポートを開きます"');
  });

  it("**英語の画面に、日本語の字を残さない**（言語を替えるボタンだけは相手の言葉）", () => {
    const { copy, ui } = textsOf("en");
    const { other_lang, ...rest } = ui;
    const texts = [
      ...strings(copy),
      ...strings(rest),
      ...ARRIVAL_STOPS_MIN.flatMap((stop) => [ui.in_minutes(stop), ui.stop(stop)]),
      ui.when("20:50"),
      copy.basis("20:13"),
      copy.chance("borrow", 55),
      copy.trip.notice("日本語の注記"),
      ui.choose_destination_note("NOLL"),
    ];
    for (const text of texts) expect(text).not.toMatch(/[぀-ヿ一-鿿]/);
    expect(other_lang).toBe("日本語");
  });

  it("「何分後」は、目盛りに無い値でも言える", () => {
    const minutes = [10, 60, 90, 175];
    expect(minutes.map(textsOf("ja").ui.in_minutes)).toEqual([
      "10 分後",
      "1 時間後",
      "1 時間 30 分後",
      "2 時間 55 分後",
    ]);
    expect(minutes.map(textsOf("en").ui.in_minutes)).toEqual([
      "in 10 min",
      "in 1 h",
      "in 1.5 h",
      "in 2 h 55 min",
    ]);
  });

  it("目盛りの言い方", () => {
    const { ui } = textsOf("ja");
    expect(ARRIVAL_STOPS_MIN.map(ui.stop)).toEqual([
      "5分",
      "15分",
      "30分",
      "1時間",
      "1時間半",
      "2時間",
      "3時間",
    ]);
    expect(DEPARTURE_STOPS_MIN.map(ui.in_minutes)).toEqual([
      "5 分後",
      "15 分後",
      "30 分後",
      "1 時間後",
      "2 時間後",
    ]);
    expect(ui.in_minutes(90)).toBe("1 時間 30 分後");
    expect(ARRIVAL_STOPS_MIN.map(textsOf("en").ui.stop)).toEqual([
      "5 min",
      "15 min",
      "30 min",
      "1 h",
      "1.5 h",
      "2 h",
      "3 h",
    ]);
  });

  it("**断定しない**（どちらの言葉でも）", () => {
    for (const lang of LANGS) {
      const { copy, ui } = textsOf(lang);
      expect([...strings(copy), ...strings(ui)].join("\n")).not.toMatch(
        /必ず|絶対|guarantee|definitely|100%/i,
      );
    }
  });
});

describe("下に敷く地図", () => {
  it("日本語は国土地理院、英語は OpenFreeMap を先に使い、もう片方を予備にする", () => {
    expect(baseMapOrder("ja")).toEqual(["gsi", "openfreemap"]);
    expect(baseMapOrder("en")).toEqual(["openfreemap", "gsi"]);
  });

  it("出典は https のリンクつきで出す", () => {
    for (const credit of Object.values(MAP_CREDITS).flat()) {
      expect(credit.url).toMatch(/^https:\/\//);
    }
    expect(MAP_CREDITS.gsi[0]?.label).toContain("国土地理院最適化ベクトルタイル");
  });

  it("道路番号などの印だけを消す（道の名前と駅は残す）", () => {
    expect(isDistractingLayer("road_shield_us")).toBe(true);
    expect(isDistractingLayer("highway-name-major")).toBe(false);
    expect(isDistractingLayer("label_town")).toBe(false);
  });

  it("市や国の大きな名前は、近くで見るときに消す（町と村の名前は残す）", () => {
    expect(["label_city", "label_city_capital", "label_country_1"].map(isCoarseLabelLayer)).toEqual(
      [true, true, true],
    );
    expect(["label_town", "label_village", "label_other"].some(isCoarseLabelLayer)).toBe(false);
  });
});
