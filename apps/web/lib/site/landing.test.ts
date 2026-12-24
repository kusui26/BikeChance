import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { GUIDE_STEPS } from "./guide";
import { FACTS, FEATURES, HERO, NOT_OFFICIAL, SHOTS, type Shot } from "./landing";

const fileOf = (shot: Shot): string =>
  fileURLToPath(new URL(`../../public${shot.src}`, import.meta.url));

/** WebP（VP8。透過なし）の大きさ。`RIFF` の 26〜29 バイト目に 14 ビットずつ入っている。 */
const webpSize = (bytes: Buffer): readonly [number, number] => {
  expect(bytes.toString("ascii", 0, 4)).toBe("RIFF");
  expect(bytes.toString("ascii", 12, 16)).toBe("VP8 ");
  return [bytes.readUInt16LE(26) & 0x3fff, bytes.readUInt16LE(28) & 0x3fff];
};

const MAX_IMAGE_BYTES = 150 * 1024;

describe("画面の写し", () => {
  it.each(Object.entries(SHOTS))("%s は在り、書いた大きさと同じで、重すぎない", (_name, shot) => {
    expect(existsSync(fileOf(shot))).toBe(true);
    const bytes = readFileSync(fileOf(shot));
    // 大きさが違うと、読み込んだときに画面がずれる
    expect(webpSize(bytes)).toEqual([shot.width, shot.height]);
    expect(bytes.length).toBeLessThan(MAX_IMAGE_BYTES);
    // 狭い画面の写しは、広い画面の写しの説明をそのまま使う（`<picture>`）
    expect(shot.alt === "").toBe(shot === SHOTS.webPhone);
  });

  it("使っていない写しを置かない", () => {
    const used = [...FEATURES, ...GUIDE_STEPS].flatMap((item) =>
      item.shot === undefined ? [] : [item.shot.src],
    );
    const browser = [SHOTS.web.src, SHOTS.webPhone.src];
    const hero = [SHOTS.map.src, SHOTS.port.src, ...browser];
    expect(new Set([...used, ...hero])).toEqual(
      new Set(Object.values(SHOTS).map((shot) => shot.src)),
    );
  });
});

describe("最初のページの文（D-60）", () => {
  const allText = (): string =>
    [
      HERO.title,
      HERO.lead,
      NOT_OFFICIAL,
      ...FEATURES.flatMap((feature) => [feature.heading, feature.text]),
      ...FACTS.flatMap((fact) => [fact.value, fact.note]),
    ].join("\n");

  it("公開中のアプリとして書く（「開発中」「予定」と書かない）", () => {
    expect(allText()).not.toMatch(/開発中|公開予定|準備中/);
  });

  it("数字は、動いている作りの定数から組む", () => {
    expect(FACTS.map((fact) => fact.value)).toEqual(["約 2 万 2 千", "5 分ごと", "3 時間先まで"]);
    expect(FACTS[0]?.note).toBe("HELLO CYCLING と NOLL（ドコモ・バイクシェア）の、全国のポート");
    expect(FACTS[2]?.note).toBe("5 分先から、10 の時点で");
  });

  it("**断定しない・公式ではないと書く**（CLAUDE.md §2 の 7）", () => {
    expect(allText()).not.toMatch(/必ず|絶対|保証します/);
    expect(NOT_OFFICIAL).toContain("公式アプリではありません");
  });
});
