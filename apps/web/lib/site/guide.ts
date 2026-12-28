/**
 * 使い方のページ（`/guide`）の文。**文は利用者が読んで決める。**
 *
 * 画面の言葉は iOS の文字列と同じにする（`copy-matches-app.test.ts` が突き合わせる）。
 * 段階の境と、着く時刻の範囲は共有の定数から組む。
 */
import { ARRIVAL_MAX_MIN, PROBABILITY_BAND_THRESHOLDS } from "@bikechance/shared";
import { ARRIVAL_STOPS_MIN, DEFAULT_ARRIVAL_STOP } from "../map/arrival";
import { OFFICIAL_APP_SINCE } from "./app-store";
import { SHOTS, type Shot } from "./landing";
import { horizonText } from "./support";
import type { TextItem } from "./text";

export type GuideStep = {
  readonly heading: string;
  readonly paragraphs: readonly string[];
  readonly bands?: readonly Band[];
  readonly items?: readonly TextItem[];
  readonly shot?: Shot;
};

/** 確率の段階。色は地図のピンと同じ（名前と言葉を必ず添え、色だけで伝えない）。 */
export type Band = { readonly color: string; readonly name: string; readonly meaning: string };

const PERCENT = 100;
const highFrom = Math.round(PROBABILITY_BAND_THRESHOLDS.high_min * PERCENT);
const mediumFrom = Math.round(PROBABILITY_BAND_THRESHOLDS.medium_min * PERCENT);

export const BANDS: readonly Band[] = [
  { color: "#34c759", name: "緑", meaning: `ほぼ大丈夫（${highFrom}% 以上）` },
  { color: "#ffcc00", name: "黄", meaning: `余裕を持って（${mediumFrom}〜${highFrom - 1}%）` },
  { color: "#ff3b30", name: "赤", meaning: `別の手を（${mediumFrom}% 未満）` },
  { color: "#8e8e93", name: "灰", meaning: "いまは予測できません" },
];

export const GUIDE_LEAD = [
  "iPhone（iOS 26 以上）で使える、無料のアプリです。会員登録はいりません。開くと、東京駅のまわりの地図が出ます。",
] as const;

export const GUIDE_STEPS: readonly GuideStep[] = [
  {
    heading: "着く時刻を選ぶ",
    paragraphs: [
      `左上の時計のボタン（「いまの空き」）を押して、着く時刻を選びます。15 分後から ${horizonText(ARRIVAL_MAX_MIN)}後まで選べます。`,
      "ピンの色が、その時刻に借りられる確率に変わります。返せる確率を見るときは、右の「返す」を押します。",
    ],
    bands: BANDS,
    shot: SHOTS.map,
  },
  {
    heading: "ポートを押して、これからを見る",
    paragraphs: [
      "上から「いま」の台数、「これから 3 時間」の確率、「ふだんの傾向」が並びます。棒を押すと、その時刻の確率が大きく出ます。",
      "ふだんの傾向は、過去 4 週の曜日と時間ごとの割合です。明日や来週の目安になります。",
    ],
    shot: SHOTS.port,
  },
  {
    heading: "行き先で返せるかを調べる",
    paragraphs: [
      "「ここから行程をチェック」を押して、行き先を検索するか、地図のピンから選びます。",
      "出発で借りられる確率と、到着で返せる確率が並びます。近くのほかのポートの確率も出るので、難しいときの代わりが分かります。",
    ],
    shot: SHOTS.trip,
  },
  {
    heading: "公式アプリで予約・利用する",
    paragraphs: [
      `このアプリでは、予約や貸し出しはできません。「予約・利用は公式アプリで」（版 ${OFFICIAL_APP_SINCE} から）を押して、公式アプリへ進みます。`,
      "HELLO CYCLING は、そのポートが開きます。NOLL は、App Store のページが開きます。",
    ],
    shot: SHOTS.official,
  },
  {
    heading: "よく使うポートを登録する",
    paragraphs: [
      "ポートの画面の右上の星を押すと、20 か所まで登録できます。地図の右上の星から、まとめて見られます。",
      "通信できないときは、最後に取れた値を、何分前の値かを添えて出します。",
    ],
  },
];

/** ブラウザ版の使い方（D-61）。**アプリと違う所だけ**を書く。 */
export const GUIDE_WEB = {
  heading: "ブラウザで使うとき",
  paragraphs: [
    "iPhone 以外のスマートフォンやパソコンでは、ブラウザで使えます。入れるものはありません。",
    `開くと、${DEFAULT_ARRIVAL_STOP} 分後に着いたときの確率が、数字で地図に出ます。目盛りで、${ARRIVAL_STOPS_MIN[0]} 分後から ${horizonText(ARRIVAL_MAX_MIN)}後まで選べます。「再生」を押すと、近い時刻から順に出ます。`,
    "ポートを押した後の見方は、アプリと同じです。行き先は、地図のピンか「この範囲のポート」の一覧から選びます。公式アプリへの行は、NOLL では公式サイトが開きます。",
    "行程チェックの所要時間は、直線距離からの概算です。経路から計算するアプリとは、確率が少し違うことがあります。",
    "お気に入り、行き先の検索、通信できないときの控えは、iPhone アプリだけの機能です。",
  ],
} as const;

/** 英語の要約。**アプリの画面は日本語だけ**なので、どこを押すかを言葉で示す。 */
export const GUIDE_ENGLISH = {
  heading: "In English",
  paragraphs: [
    "BikeChance shows, like a chance of rain, the probability that you can rent or return a shared bike at the moment you arrive at a station. It covers HELLO CYCLING and docomo bike share (NOLL) across Japan. It is free, and no account is needed. The iPhone app is in Japanese only; the web version is available in English and runs in any recent browser.",
  ],
  /** iPhone アプリの手順（画面が日本語なので、押す字をそのまま示す）。 */
  app_heading: "Using the iPhone app",
  steps: [
    "Tap the clock at the top left and choose when you will arrive. Green means very likely, yellow means likely, and red means you should have a plan B.",
    "Tap a pin to see the next 3 hours. The switch near the top chooses renting (借りる) or returning (返す).",
    "Tap ここから行程をチェック to check a trip: pick a destination, and the app shows the chance to rent at the start and to return at the end.",
    `Tap 予約・利用は公式アプリで (from version ${OFFICIAL_APP_SINCE}) to open the official app, where you can reserve and unlock a bike.`,
  ],
} as const;
