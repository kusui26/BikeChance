import { describe, expect, it } from "vitest";
import { DEFAULT_URL_STATE, formatHash, parseHash, type UrlState } from "./url-state";

const FULL: UrlState = {
  intent: "return",
  stop_min: 60,
  port: { system_id: "docomo-cycle", station_id: "10023" },
};

describe("URL の `#` の後ろ", () => {
  it("書いたものを、そのまま読み戻せる", () => {
    expect(formatHash(FULL)).toBe("#port=docomo-cycle/10023&in=60&go=return");
    expect(parseHash(formatHash(FULL))).toEqual(FULL);
  });

  it("はじめの値は書かない", () => {
    expect(formatHash(DEFAULT_URL_STATE)).toBe("");
    expect(parseHash("")).toEqual(DEFAULT_URL_STATE);
  });

  it.each([
    ["知らない事業者", "#port=other/1"],
    ["道が深い", "#port=docomo-cycle/1/2"],
    ["ID が無い", "#port=docomo-cycle/"],
    ["ID に使えない字", "#port=docomo-cycle/%3Cscript%3E"],
    ["目盛りに無い時刻", "#in=45"],
    ["数でない時刻", "#in=soon"],
    ["知らない選び方", "#go=ride"],
    ["ただの字", "#hello"],
  ])("読めなければ、はじめの値にする：%s", (_name, hash) => {
    expect(parseHash(hash)).toEqual(DEFAULT_URL_STATE);
  });

  it("**地図の位置は書かない**（現在地が、人に送る URL に残らない）", () => {
    expect(formatHash(FULL)).not.toMatch(/\d+\.\d+/);
  });
});
