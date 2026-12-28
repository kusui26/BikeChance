/**
 * 最初のページ（`/`）の文。**文は利用者が読んで決める。**
 *
 * 数字は共有の定数から組む。ポートの数だけは台帳の実数（2026-12-24 に 22,324）を丸めて書く——
 * 毎日少しずつ増えるので、桁が変わったら直す。
 */
import { ARRIVAL_MAX_MIN, GRID_INTERVAL_MIN, HORIZONS_MIN } from "@bikechance/shared";
import { SYSTEM_NAMES_TEXT, horizonText, joinJa } from "./support";

export type Shot = {
  readonly src: string;
  readonly alt: string;
  readonly width: number;
  readonly height: number;
};

export type Feature = {
  readonly heading: string;
  readonly text: string;
  readonly shot: Shot;
};

export type Fact = { readonly value: string; readonly note: string };

/** 画面ぜんぶの写し。 */
const PHONE = { width: 560, height: 1218 } as const;
/** 読ませたい所だけの写し（小さく並べても数字が読める）。 */
const CLOSE_UP = { width: 680, height: 550 } as const;

export const SHOTS = {
  map: { ...PHONE, src: "/app/map.webp", alt: "地図の画面。ポートが確率の色で並ぶ" },
  port: { ...PHONE, src: "/app/port.webp", alt: "ポートの画面。これから 3 時間の確率が棒で並ぶ" },
  trip: { ...PHONE, src: "/app/trip.webp", alt: "行程チェックの画面。借りる・返すの確率が並ぶ" },
  mapCloseUp: {
    ...CLOSE_UP,
    src: "/app/feature-map.webp",
    alt: "同じ場所の地図を、着く時刻を変えて並べたもの。遅く着くほど、赤いポートが増える",
  },
  hoursCloseUp: { ...CLOSE_UP, src: "/app/feature-hours.webp", alt: "これから 3 時間の確率の棒" },
  tripCloseUp: {
    ...CLOSE_UP,
    src: "/app/feature-trip.webp",
    alt: "行程チェックの答え。到着で返せる確率と、近くの代わりのポート",
  },
  official: { width: 560, height: 214, src: "/app/official.webp", alt: "公式アプリへ進む行" },
  web: {
    width: 1040,
    height: 650,
    src: "/app/web.webp",
    alt: "ブラウザの画面。着く時刻と、確率の数字が並ぶ地図",
  },
  /** 狭い画面で、上の代わりに出す（パソコンの画面を縮めると、字が読めない）。 */
  webPhone: { width: 680, height: 760, src: "/app/web-phone.webp", alt: "" },
} as const satisfies Record<string, Shot>;

export const HERO = {
  title: "シェアサイクルに、降水確率を。",
  lead: "ポートに着いたとき、自転車を借りられるか、返せるか。その確率を前もって知らせます。iPhone アプリのほか、ブラウザでもそのまま使えます。",
} as const;

const furthest = horizonText(ARRIVAL_MAX_MIN);

export const FEATURES: readonly Feature[] = [
  {
    heading: "着く時刻を選ぶと、地図の色が変わる",
    text: `15 分後から ${furthest}後まで。その時刻に借りられる確率・返せる確率で、ポートを色分けします。`,
    shot: SHOTS.mapCloseUp,
  },
  {
    heading: `これから ${furthest}を、ひと目で`,
    text: "ポートを押すと、時刻ごとの確率が並びます。いまの台数と、曜日・時間ごとのふだんの傾向も分かります。",
    shot: SHOTS.hoursCloseUp,
  },
  {
    heading: "行き先で返せるかまで、まとめて",
    text: "行き先を選ぶと、出発で借りられる確率と、到着で返せる確率を並べます。近くの代わりのポートも、距離つきで出します。",
    shot: SHOTS.tripCloseUp,
  },
];

/** ブラウザ版の案内（D-61）。**主役は iPhone アプリ**なので、できることの後に置く。 */
export const WEB_BAND = {
  heading: "アプリを入れずに、ブラウザでも",
  text: "同じ予報を、ほかのスマートフォンやパソコンでも見られます。「再生」を押すと、これから先の変わり方が、地図に順に出ます。英語の画面もあります。",
} as const;

export const FACTS: readonly Fact[] = [
  { value: "約 2 万 2 千", note: joinJa(SYSTEM_NAMES_TEXT, "の、全国のポート") },
  { value: `${GRID_INTERVAL_MIN} 分ごと`, note: "すべてのポートの予報を作り直します" },
  { value: `${furthest}先まで`, note: `5 分先から、${HORIZONS_MIN.length} の時点で` },
];

export const NOT_OFFICIAL =
  "BikeChance は、各事業者の公式アプリではありません。予約や、借りる・返す手続きは、各事業者のアプリをお使いください。";
