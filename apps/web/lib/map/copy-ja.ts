/**
 * 日本語の言葉（D-61）。**iPhone の文字列と同じ**。変えるときは iPhone と一緒に変え、
 * `fixtures/display/expected.json` を書き直す（`DisplayTableTests.swift`）。
 */
import type { Band, Intent } from "./chance";
import type { Copy } from "./copy";
import type { Footnote } from "./outlook";
import type { CalendarDay, OffMark, TrendRow, TrendRun } from "./trend";

const VERB: Readonly<Record<Intent, string>> = { borrow: "借りられる", return: "返せる" };
const BAND: Readonly<Record<Band, string>> = {
  high: "ほぼ大丈夫",
  medium: "余裕を持って",
  low: "別の手を",
};
const WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"] as const;
const UNKNOWN = "—";
const COLLECTING = "データを集めています";
const GAP_NOTE = "棒のない時刻は予測していません。";

const basis = (clock: string): string => `${clock} 時点の観測にもとづく予測`;

const footnote = (note: Footnote, clock: (at: Date) => string): string | null => {
  const [headline, bars] = [note.headline_basis, note.bars_basis];
  if (bars === null) return headline === null ? null : `${basis(clock(headline))}です。`;
  if (headline === null) return `${basis(clock(bars))}です。${GAP_NOTE}`;
  return `上の可能性は ${basis(clock(headline))}、棒は ${basis(clock(bars))}です。${GAP_NOTE}`;
};

const monthDay = (day: CalendarDay): string => `${day.month}月${day.day}日`;

/** サーバーの種別は年末年始とお盆も「日曜祝日」に入れる。**国民の祝日ではない日は「休」と書く。** */
const OFF_MARK: Readonly<Record<OffMark, string>> = { holiday: "・祝", seasonal_break: "・休" };

const weekday = (row: TrendRow): string =>
  `${WEEKDAYS[row.date.weekday] ?? ""}${row.off_mark === null ? "" : OFF_MARK[row.off_mark]}`;

const shortDate = (row: TrendRow): string => {
  if (row.days_ahead === 0) return "今日";
  return row.days_ahead === 1 ? "明日" : `${row.date.month}/${row.date.day}`;
};

const cellText = (row: TrendRow, hour: number, intent: Intent): string => {
  const cell = row.cells.find((one) => one.hour === hour);
  const hasValue = cell !== undefined && cell.percent !== null && cell.band !== null;
  const value = hasValue ? `${VERB[intent]} ${cell.percent}%（${BAND[cell.band]}）` : COLLECTING;
  return `${monthDay(row.date)}（${weekday(row)}）${hour}時台\u3000${value}`;
};

const hours = (run: TrendRun): string =>
  run.first === run.last ? `${run.first}時台` : `${run.first}〜${run.last}時台`;

const summary = (row: TrendRow, runs: readonly TrendRun[]): string => {
  const bands: readonly (Band | null)[] = ["high", "medium", "low", null];
  const parts = bands.flatMap((band) => {
    const found = runs.filter((run) => run.band === band).map(hours);
    return found.length === 0
      ? []
      : [`${band === null ? COLLECTING : BAND[band]} ${found.join("・")}`];
  });
  return [`${monthDay(row.date)}（${weekday(row)}）`, ...parts].join("、");
};

export const JA: Copy = {
  lang: "ja",
  service: ({ display_name }) => display_name,
  intent: { borrow: "借りる", return: "返す" },
  band: BAND,
  arrival: (clock) => `${clock} 到着`,
  departure: (clock) => `${clock} 出発`,
  chance: (intent, percent) => `${VERB[intent]}可能性 ${percent}%`,
  basis,
  footnote,
  reference: "参考値",
  bars: {
    stale_feed: "更新が滞っているため、いまは予測を出しません",
    no_forecast: "いまは予測できません",
    other_times: "ほかの時刻の予測は、いまは出せません。",
  },
  count_changed: "この予測のあとに台数が変わりました。数分で新しい予測に変わります。",
  freshness: (freshness) => {
    if (freshness.kind === "unknown") return "観測時刻が不明";
    const text = `${freshness.age_min} 分前の観測`;
    return freshness.kind === "stale" ? `${text}（更新が滞っています）` : text;
  },
  count_title: VERB,
  count: (count) => {
    if (count.kind === "count") return { value: `${count.value}`, unit: "台" };
    return { value: count.kind === "unbounded" ? "上限なし" : UNKNOWN, unit: null };
  },
  stopped: { borrow: "貸出停止中", return: "返却停止中" },
  unnamed: "（名称未取得）",
  trend: {
    title: (intent) => `ふだんの傾向（${VERB[intent]}確率）`,
    footnote: (profile_date) =>
      `${monthDay(profile_date)}までの 4 週の観測から作った、曜日と時間ごとの「ふだん」です。` +
      "いまの台数は見ていないので、予測ではありません。灰色の時間はデータを集めています。",
    unavailable: "ふだんの傾向は、まだ出せません。",
    date: shortDate,
    weekday,
    cell: cellText,
    summary,
  },
  trip: {
    outcome: (percent) => `両方うまくいく可能性 ${percent}%`,
    window: (departure, arrival) => `${departure} 出発 → ${arrival} 到着`,
    unavailable: "両端の確率がそろわないため、行程の見通しは出せません",
    ride: (minutes) => `自転車 ${minutes} 分`,
    ride_estimated:
      "直線距離からの概算です。実際の経路はこれより長く、到着は遅くなることがあります。",
    walk: (distance_m) => `${distance_m} m`,
    notice: (from_server) => from_server,
  },
};
