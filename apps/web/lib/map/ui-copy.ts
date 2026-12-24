/**
 * Web アプリだけの言葉（D-61）。iPhone と共通の言葉は `copy-ja.ts`・`copy-en.ts` にある。
 */
import type { ArrivalStop, DepartureStop } from "./arrival";
import type { FailureKind, Lang } from "./copy";

type Stop = ArrivalStop | DepartureStop;

export type UiCopy = {
  readonly page_title: string;
  readonly when: (clock: string) => string;
  /** 着く時刻がまだ決まらないとき（読み込み中・失敗・広すぎる）の見出し。 */
  readonly when_unknown: (minutes: Stop) => string;
  /** 「30 分後」。**目盛りの値とは限らない**（サーバーは 5 分きざみに丸めるので、10 分や 175 分もある）。 */
  readonly in_minutes: (minutes: number) => string;
  /** 目盛りの下の短い字。 */
  readonly stop: (minutes: Stop) => string;
  readonly choose_arrival: string;
  readonly choose_intent: string;
  readonly play: string;
  readonly pause: string;
  readonly play_hint: string;
  readonly no_forecast: string;
  readonly numbers_note: string;
  readonly about: string;
  readonly list: string;
  readonly list_title: string;
  readonly list_empty: string;
  readonly list_more: (shown: number, total: number) => string;
  readonly locate: string;
  readonly locate_denied: string;
  readonly locate_failed: string;
  readonly other_lang: string;
  readonly close: string;
  readonly back: string;
  readonly loading: string;
  readonly retry: string;
  readonly now: string;
  readonly outlook_title: string;
  readonly map_arrival: string;
  readonly bars_label: string;
  readonly check_trip: string;
  readonly check_trip_note: string;
  readonly official_app: string;
  readonly official_app_note: (service: string, opens_port: boolean) => string;
  readonly port_unavailable: string;
  readonly station_facts: string;
  readonly capacity: string;
  /** 「上限なし」と出している理由（iPhone と同じ文）。 */
  readonly unbounded_note: string;
  readonly credit_title: string;
  readonly choose_destination: string;
  readonly choose_destination_note: (service: string) => string;
  readonly can_return: string;
  readonly cannot_return: string;
  readonly unknown_return: string;
  readonly origin: string;
  readonly destination: string;
  readonly return_here: string;
  readonly change_destination: string;
  readonly trip_title: string;
  readonly choose_departure: string;
  readonly alternatives: string;
  readonly walk: string;
  readonly zoom_in: string;
  /** 広く見たとき。何を選ぶ地図かで、拡大すると出るものが違う。 */
  readonly cells_note: Readonly<Record<"ports" | "destination", string>>;
  readonly no_ports: string;
  readonly feeds_stale: (services: readonly string[]) => string;
  readonly map_label: string;
  readonly map_unavailable: string;
  /** 取り直しに失敗し続けているとき。 */
  readonly old_answer: (minutes: number) => string;
  readonly needs_script: string;
  /** 10 秒たっても動き始めないとき。 */
  readonly slow_start: string;
  readonly play_failed: string;
  readonly zoom_in_button: string;
  readonly zoom_out_button: string;
  readonly map_credit: string;
  readonly trend_hint: string;
  readonly trend_keys: string;
  readonly failure: Readonly<Record<FailureKind, string>>;
  /** 断られた理由のうち、利用者が直せるもの（サーバーの `code` ごと）。 */
  readonly refusal: Readonly<Record<string, string>>;
};

const MINUTES_PER_HOUR = 60;

const inMinutesJa = (minutes: number): string => {
  const [hours, rest] = [Math.floor(minutes / MINUTES_PER_HOUR), minutes % MINUTES_PER_HOUR];
  if (hours === 0) return `${rest} 分後`;
  return rest === 0 ? `${hours} 時間後` : `${hours} 時間 ${rest} 分後`;
};

const stopJa = (minutes: Stop): string => {
  if (minutes < MINUTES_PER_HOUR) return `${minutes}分`;
  const hours = Math.floor(minutes / MINUTES_PER_HOUR);
  return minutes % MINUTES_PER_HOUR === 0 ? `${hours}時間` : `${hours}時間半`;
};

const hoursEn = (minutes: number): string => {
  const [hours, rest] = [Math.floor(minutes / MINUTES_PER_HOUR), minutes % MINUTES_PER_HOUR];
  if (hours === 0) return `${rest} min`;
  if (rest === 0) return `${hours} h`;
  return rest === MINUTES_PER_HOUR / 2 ? `${hours}.5 h` : `${hours} h ${rest} min`;
};

/** 名前の後ろの空き。**英数字で終わる名前だけ空ける**（「NOLL（…）のポート」は空けない）。 */
const spaced = (name: string): string => (/[A-Za-z0-9]$/.test(name) ? `${name} ` : name);

const UI_JA: UiCopy = {
  page_title: "シェアサイクルの予報地図",
  when: (clock) => `${clock} に着いたら`,
  when_unknown: (minutes) => `${inMinutesJa(minutes)}に着いたら`,
  in_minutes: inMinutesJa,
  stop: stopJa,
  choose_arrival: "着く時刻",
  choose_intent: "したいこと",
  play: "再生",
  pause: "止める",
  play_hint: "これから 3 時間の変わり方を、順に見る",
  no_forecast: "予測なし",
  numbers_note: "数字は確率（%）",
  about: "データについて",
  list: "一覧",
  list_title: "この範囲のポート",
  list_empty: "この範囲にはポートがありません。",
  list_more: (shown, total) => `${total} か所のうち、真ん中に近い ${shown} か所`,
  locate: "現在地へ移動",
  locate_denied: "位置情報が許可されていません。ブラウザの設定で許可すると使えます。",
  locate_failed: "現在地を取得できませんでした。",
  other_lang: "English",
  close: "閉じる",
  back: "戻る",
  loading: "読み込み中…",
  retry: "もう一度読み込む",
  now: "いま",
  outlook_title: "これから 3 時間",
  map_arrival: "地図で選んだ時刻",
  bars_label: "時刻ごとの可能性。押すと、その時刻の話になります",
  check_trip: "ここから行程をチェック",
  check_trip_note: "行き先で返せる可能性も、あわせて調べます",
  official_app: "予約・利用は公式アプリで",
  official_app_note: (service, opens_port) =>
    opens_port ? `${service} で、このポートを開きます` : `${service} の公式サイトを開きます`,
  port_unavailable: "ポートを開けませんでした",
  station_facts: "このポートについて",
  capacity: "容量",
  unbounded_note:
    "事業者がこのポートについて、ラック数とは考えにくい大きな数を報告しています。返せる台数に上限が無いとみられるため、数の代わりに「上限なし」と表示しています。",
  credit_title: "データの出典",
  choose_destination: "行き先のポートを押してください",
  choose_destination_note: (service) =>
    `${spaced(service)}のポートだけを出しています。返せるのは、借りたのと同じ事業者のポートだけです。`,
  can_return: "いま返せる",
  cannot_return: "返せない",
  unknown_return: "不明",
  origin: "出発",
  destination: "到着",
  return_here: "このポートに返す",
  change_destination: "行き先を選び直す",
  trip_title: "行程をチェック",
  choose_departure: "いつ出発しますか",
  alternatives: "近くの代わり",
  walk: "徒歩",
  zoom_in: "地図を拡大すると、この範囲のポートを表示します。",
  cells_note: {
    ports: "数字はポートの数です。拡大すると、確率が出ます。",
    destination: "数字はポートの数です。拡大すると、行き先を選べます。",
  },
  no_ports: "この範囲にはポートがありません。",
  feeds_stale: (services) => `${spaced(services.join("・"))}のデータの更新が滞っています。`,
  map_label: "ポートの地図。同じ中身は一覧でも見られます",
  map_unavailable: "地図を出せません。一覧からポートを選べます。",
  old_answer: (minutes) => `新しい予測を取れていません。${minutes} 分前のものを出しています。`,
  needs_script: "この画面を使うには、ブラウザの JavaScript を有効にしてください。",
  slow_start:
    "時間がかかっています。ブラウザが古いと動かないことがあります（Safari 16.4 以上、Chrome・Edge 111 以上で動きます）。",
  play_failed: "予測がそろわず、再生できませんでした。少し待ってから、もう一度お試しください。",
  zoom_in_button: "拡大",
  zoom_out_button: "縮小",
  map_credit: "地図の出典",
  trend_hint: "マスを押すと、その時間のふだんの確率が出ます。",
  trend_keys: "曜日と時間ごとの、ふだんの確率。矢印のキーで選ぶと、下に出ます",
  failure: {
    offline: "通信に失敗しました。",
    rate_limited: "混み合っています。少し待ってから、もう一度お試しください。",
    malformed: "応答を読み取れませんでした。",
    server: "通信に失敗しました。",
  },
  refusal: {},
};

const UI_EN: UiCopy = {
  page_title: "Bike share forecast map",
  when: (clock) => `Arriving at ${clock}`,
  when_unknown: (minutes) => `Arriving in ${hoursEn(minutes)}`,
  in_minutes: (minutes) => `in ${hoursEn(minutes)}`,
  stop: hoursEn,
  choose_arrival: "Arrival time",
  choose_intent: "What you want to do",
  play: "Play",
  pause: "Stop",
  play_hint: "Step through the next 3 hours",
  no_forecast: "No forecast",
  numbers_note: "Numbers: chance in %",
  about: "About the data",
  list: "List",
  list_title: "Stations in view",
  list_empty: "There are no stations in this area.",
  list_more: (shown, total) => `${shown} of ${total}, nearest to the center`,
  locate: "Go to my location",
  locate_denied: "Location is not allowed. You can allow it in your browser settings.",
  locate_failed: "Could not get your location.",
  other_lang: "日本語",
  close: "Close",
  back: "Back",
  loading: "Loading…",
  retry: "Try again",
  now: "Now",
  outlook_title: "Next 3 hours",
  map_arrival: "time chosen on the map",
  bars_label: "Chance at each time. Tap a bar to read that time",
  check_trip: "Check a trip from here",
  check_trip_note: "Also shows the chance to return at your destination",
  official_app: "Reserve or unlock in the official app",
  official_app_note: (service, opens_port) =>
    opens_port ? `Opens this station in ${service}` : `Opens the official site of ${service}`,
  port_unavailable: "Could not open this station",
  station_facts: "About this station",
  capacity: "Capacity",
  unbounded_note:
    "The operator reports a number too large to be real parking spaces. There seems to be no limit on returns here, so we show “No limit” instead of the number.",
  credit_title: "Data source",
  choose_destination: "Tap the station where you will return the bike",
  choose_destination_note: (service) =>
    `Only ${service} stations are shown. You can return a bike only to the same operator.`,
  can_return: "Can return now",
  cannot_return: "Cannot return now",
  unknown_return: "Unknown",
  origin: "Start",
  destination: "End",
  return_here: "Return here",
  change_destination: "Choose another destination",
  trip_title: "Check a trip",
  choose_departure: "When will you leave?",
  alternatives: "Nearby alternatives",
  walk: "Walk",
  zoom_in: "Zoom in to see the stations in this area.",
  cells_note: {
    ports: "Numbers are station counts. Zoom in to see the chances.",
    destination: "Numbers are station counts. Zoom in to choose a station.",
  },
  no_ports: "There are no stations in this area.",
  feeds_stale: (services) => `Updates from ${services.join(" and ")} are delayed.`,
  map_label: "Map of stations. The same content is in the list",
  map_unavailable: "The map cannot be shown. You can choose a station from the list.",
  old_answer: (minutes) => `Could not update. These forecasts are from ${minutes} min ago.`,
  needs_script: "Please enable JavaScript in your browser to use this page.",
  slow_start:
    "This is taking a while. Older browsers may not work (you need Safari 16.4 or later, or Chrome or Edge 111 or later).",
  play_failed: "Could not get all the forecasts to play. Please wait a moment and try again.",
  zoom_in_button: "Zoom in",
  zoom_out_button: "Zoom out",
  map_credit: "Map sources",
  trend_hint: "Tap a square to read the usual chance at that hour.",
  trend_keys: "Usual chance by day and hour. Choose with the arrow keys to read it below",
  failure: {
    offline: "Could not connect.",
    rate_limited: "It is busy right now. Please wait a moment and try again.",
    malformed: "Could not read the response.",
    server: "Could not get the data.",
  },
  refusal: {
    arrival_out_of_range:
      "Forecasts cover 5 minutes to 3 hours from now. Please choose a time, or a trip that ends, within that range.",
    station_not_found: "This station was not found.",
  },
};

export const UI: Readonly<Record<Lang, UiCopy>> = { ja: UI_JA, en: UI_EN };
