/**
 * ページの文が引く**アプリの画面の言葉**が、iOS の文字列に在るか（W10-07、使い方は D-60）。
 *
 * ページは「読み上げでは『現在地へ移動』」「『参考値』と添えます」のように画面の言葉をそのまま書く。
 * アプリの言葉だけが変わると、ページは**黙って画面と違うことを案内する**ので、ここで突き合わせる。
 */
import { describe, expect, it } from "vitest";
import { UI } from "../map/ui-copy";
import { APP_STORE_URL, MIN_IOS_MAJOR } from "./app-store";
import { BANDS, GUIDE_ENGLISH, GUIDE_STEPS, GUIDE_WEB } from "./guide";
import { WEB_BAND } from "./landing";
import { PRIVACY_POLICY_SECTIONS } from "./privacy-policy";
import { GUIDE_FAQ, SUPPORT_FAQ } from "./support";
import { iosFile, swiftSources } from "./swift-sources";
import type { TextSection } from "./text";

const textOf = (sections: readonly TextSection[]): string =>
  sections
    .flatMap((section) => [
      ...(section.paragraphs ?? []),
      ...(section.items ?? []).map((item) => `${item.term ?? ""}${item.text}`),
    ])
    .join("\n");

const guideText = (): string =>
  [...GUIDE_STEPS.flatMap((step) => step.paragraphs), textOf(GUIDE_FAQ)].join("\n");

/** サポートとプライバシーポリシーが「」で引くアプリの言葉。 */
const APP_LABELS = ["現在地へ移動", "行程をチェック", "参考値", "更新が滞っています"] as const;

describe("ページが引くアプリの言葉は、iOS の文字列に在る", () => {
  it.each(APP_LABELS)("「%s」", (label) => {
    expect(textOf([...PRIVACY_POLICY_SECTIONS, ...SUPPORT_FAQ])).toContain(label);
    expect(swiftSources()).toContain(`"${label}"`);
  });
});

/** 使い方が「」で引く言葉。ボタンと見出しの、画面に出るとおりの字。 */
const GUIDE_LABELS = [
  "いまの空き",
  "返す",
  "いま",
  "ここから行程をチェック",
  "予約・利用は公式アプリで",
] as const;

/** 使い方の「ブラウザで使うとき」が「」で引く言葉。 */
describe("ブラウザ版の案内は、Web アプリの画面の言葉と決まりのとおり（D-61）", () => {
  const webText = GUIDE_WEB.paragraphs.join("\n");

  it("ボタンと見出しの字", () => {
    expect(webText).toContain(`「${UI.ja.play}」`);
    expect(webText).toContain(`「${UI.ja.list_title}」`);
    expect(WEB_BAND.text).toContain(`「${UI.ja.play}」`);
  });

  it("開いたときの時刻と、選べる範囲", () => {
    expect(webText).toContain("開くと、30 分後に着いたときの確率が");
    expect(webText).toContain("5 分後から 3 時間後まで選べます");
  });

  it("**iPhone アプリだけの機能は、使い方とサポートで同じに書く**", () => {
    const only =
      "お気に入り、行き先の検索、通信できないときの控えは、iPhone アプリだけの機能です。";
    expect(webText).toContain(only);
    expect(textOf(SUPPORT_FAQ)).toContain(only);
  });

  it("**サポートとプライバシーのページに、ほかの会社の OS の名前を書かない**（App Store の審査でも読まれる）", () => {
    expect(textOf([...PRIVACY_POLICY_SECTIONS, ...SUPPORT_FAQ])).not.toMatch(/Android|Windows/);
  });
});

describe("使い方のページは、画面の言葉と決まりのとおりに書く（D-60）", () => {
  it.each(GUIDE_LABELS)("「%s」", (label) => {
    expect(guideText()).toContain(`「${label}」`);
    expect(swiftSources()).toContain(`"${label}"`);
  });

  it("変数を含む見出し（これから 3 時間・ふだんの傾向）も、アプリの組み立てと同じ", () => {
    expect(guideText()).toContain("「これから 3 時間」");
    expect(swiftSources()).toContain('"これから \\(Arrival.maxMinutes / 60) 時間"');
    expect(guideText()).toContain("「ふだんの傾向」");
    expect(swiftSources()).toContain('"ふだんの傾向（\\(intent.verb)確率）"');
  });

  it("段の言葉は、アプリの段の言葉と同じ", () => {
    const [high, medium, low, none] = BANDS.map((band) => band.meaning);
    expect(high).toBe("ほぼ大丈夫（85% 以上）");
    expect(medium).toBe("余裕を持って（60〜84%）");
    expect(low).toBe("別の手を（60% 未満）");
    for (const label of ["ほぼ大丈夫", "余裕を持って", "別の手を"]) {
      expect(iosFile("BikeChanceCore/Sources/BikeChanceCore/Forecast.swift")).toContain(
        `"${label}"`,
      );
    }
    expect(swiftSources()).toContain(`"${none}"`);
  });

  it("着く時刻の選べる範囲（15 分後〜3 時間後）は、アプリの選択肢と同じ", () => {
    const choices = iosFile("BikeChanceCore/Sources/BikeChanceCore/Arrival.swift").match(
      /static let choices[^\]]*\][^\]]*\]/,
    )?.[0];
    const minutes = [...(choices ?? "").matchAll(/minutes: (\d+)/g)].map((hit) => Number(hit[1]));
    expect([Math.min(...minutes), Math.max(...minutes)]).toEqual([15, 180]);
    expect(guideText()).toContain("15 分後から 3 時間後まで選べます");
  });

  it("登録できる数は、アプリの上限と同じ", () => {
    const limit = iosFile("BikeChanceCore/Sources/BikeChanceCore/Favorites.swift").match(
      /static let limit = (\d+)/,
    )?.[1];
    expect(guideText()).toContain(`${limit} か所まで登録できます`);
  });

  it("動く iOS の版は、アプリの最小の版と同じ", () => {
    const targets = [
      ...iosFile("BikeChance.xcodeproj/project.pbxproj").matchAll(
        /IPHONEOS_DEPLOYMENT_TARGET = (\d+)/g,
      ),
    ].map((hit) => Number(hit[1]));
    expect(new Set(targets)).toEqual(new Set([MIN_IOS_MAJOR]));
  });

  it("英語の要約が引くボタンの名前も、画面のとおり", () => {
    const english = GUIDE_ENGLISH.steps.join("\n");
    for (const label of ["ここから行程をチェック", "予約・利用は公式アプリで", "借りる", "返す"]) {
      expect(english).toContain(label);
      expect(swiftSources()).toContain(`"${label}"`);
    }
  });

  it("App Store の住所は、国と番号だけの短い形", () => {
    expect(APP_STORE_URL).toMatch(/^https:\/\/apps\.apple\.com\/jp\/app\/id\d+$/);
  });
});
