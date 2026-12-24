import { describe, expect, it } from "vitest";
import { ERRORS_BEFORE_SWAP, createBaseMapSwitch, type MapTrouble } from "./base-map-switch";

const TILE: MapTrouble = { source_id: "gsi", is_tile: true };
const BACKUP_TILE: MapTrouble = { source_id: "openmaptiles", is_tile: true };
const WHOLE: MapTrouble = { source_id: "gsi", is_tile: false };
const STYLE: MapTrouble = { source_id: null, is_tile: false };

const setup = () => {
  const map = createBaseMapSwitch(["gsi", "openfreemap"]);
  map.onStyleLoaded();
  return map;
};

describe("下に敷く地図の切り替え", () => {
  it("地図そのものが読めなければ、すぐ予備に替える", () => {
    const map = setup();
    expect(map.onTrouble(WHOLE, true)).toBe("openfreemap");
    expect(map.current()).toBe("openfreemap");
  });

  it("1 枚の取りこぼしでは替えない。続いたら替える。1 度描けたら、数え直す", () => {
    const map = setup();
    const lose = () => map.onTrouble(TILE, true);
    expect(Array.from({ length: ERRORS_BEFORE_SWAP - 1 }, lose)).toEqual([undefined, undefined]);
    map.onDrawn();
    expect(lose()).toBeUndefined();
    expect(lose()).toBeUndefined();
    expect(lose()).toBe("openfreemap");
  });

  it("**替えている間に遅れて届いた、前の地図の失敗で、予備まで捨てない**", () => {
    const map = setup();
    map.onTrouble(WHOLE, true);
    const late = Array.from({ length: 8 }, () => map.onTrouble(TILE, true));
    expect(late.every((next) => next === undefined)).toBe(true);
    expect(map.current()).toBe("openfreemap");
  });

  it("予備の見た目も読めなければ、無地にする。通信が戻ったら、はじめからやり直す", () => {
    const map = setup();
    map.onTrouble(WHOLE, true);
    expect(map.onTrouble(STYLE, true)).toBeNull();
    expect(map.current()).toBeNull();
    expect(map.onTrouble(BACKUP_TILE, true)).toBeUndefined();
    expect(map.restart()).toBe("gsi");
  });

  it("**端末の通信が切れているだけなら、替えない**", () => {
    const map = setup();
    const lost = Array.from({ length: 10 }, () => map.onTrouble(TILE, false));
    expect(lost.every((next) => next === undefined)).toBe(true);
    expect(map.current()).toBe("gsi");
  });

  it("見た目を読み終えた後の、印の絵の失敗は数えない", () => {
    const map = setup();
    expect(map.onTrouble(STYLE, true)).toBeUndefined();
    expect(map.current()).toBe("gsi");
  });
});
