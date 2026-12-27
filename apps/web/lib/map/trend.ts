/**
 * ふだんの傾向（iPhone の `TrendHeatmap.swift` と同じ決まり。D-47・D-61）。
 *
 * **予測ではない。** いまの台数を見ない過去 4 週の統計なので、版の日付と「予測ではない」を必ず添える。
 * 色の段と丸めは地図と同じ。**出せない時間は null**（0% と読ませない）。時刻は日本時間で数える。
 */
import { isNewYear, isObon, type StationDetailResponse } from "@bikechance/shared";
import { bandOf, percentOf, type Band, type Intent } from "./chance";
import { dayKey, hourOf } from "./clock";

type Trend = NonNullable<StationDetailResponse["trend"]>;
type TrendDay = Trend["days"][number];

export type TrendCell = {
  readonly hour: number;
  readonly percent: number | null;
  readonly band: Band | null;
  /** その時間が終わっている（今日の、いまより前）。薄く描く。 */
  readonly is_past: boolean;
};

export type DayKind = "weekday" | "saturday" | "sunday_or_holiday";

/** 暦の 1 日。**0 時（日本時間）を持つ**。 */
export type CalendarDay = {
  readonly key: string;
  readonly month: number;
  readonly day: number;
  /** 0 が日曜。 */
  readonly weekday: number;
};

/** 日曜でない休みの日の印。**年末年始とお盆は、国民の祝日ではない**（元日は祝日）。 */
export type OffMark = "holiday" | "seasonal_break";

export type TrendRow = {
  readonly date: CalendarDay;
  readonly kind: DayKind;
  readonly off_mark: OffMark | null;
  /** 今日が 0、明日が 1。 */
  readonly days_ahead: number;
  readonly cells: readonly TrendCell[];
};

export type TrendCellId = { readonly date: string; readonly hour: number };

export type TrendView = {
  readonly intent: Intent;
  readonly profile_date: CalendarDay;
  readonly rows: readonly TrendRow[];
  /** 今日のいまの時間。今日の行が無ければ null。 */
  readonly current: TrendCellId | null;
};

/** 同じ段が続く時間のまとまり（読み上げの範囲）。 */
export type TrendRun = {
  readonly band: Band | null;
  readonly first: number;
  readonly last: number;
};

export const HOUR_MARKS = [0, 6, 12, 18] as const;

const JST_OFFSET_H = 9;
const MS_PER_HOUR = 3_600_000;
const MS_PER_DAY = 24 * MS_PER_HOUR;
const SUNDAY = 0;

/** `YYYY-MM-DD` を読む。**読めなければ null**（形の崩れた日を別の日として描かない）。 */
export const calendarDay = (key: string): CalendarDay | null => {
  const utc = new Date(`${key}T00:00:00Z`);
  if (Number.isNaN(utc.getTime()) || utc.toISOString().slice(0, 10) !== key) return null;
  return {
    key,
    month: utc.getUTCMonth() + 1,
    day: utc.getUTCDate(),
    weekday: utc.getUTCDay(),
  };
};

/** その日の 0 時（日本時間）のミリ秒。 */
const startOf = (day: CalendarDay): number =>
  Date.parse(`${day.key}T00:00:00Z`) - JST_OFFSET_H * MS_PER_HOUR;

const kindOf = (dow_type: TrendDay["dow_type"]): DayKind => {
  if (dow_type === "sat") return "saturday";
  return dow_type === "sun_holiday" ? "sunday_or_holiday" : "weekday";
};

/** 印は「日曜祝日の種別で、日曜でない日」に付ける。元日は、年末年始の中でも祝日。 */
const offMark = (date: CalendarDay, kind: DayKind): OffMark | null => {
  if (kind !== "sunday_or_holiday" || date.weekday === SUNDAY) return null;
  const is_new_years_day = date.month === 1 && date.day === 1;
  const is_break = isNewYear(date.key) || isObon(date.key);
  return is_break && !is_new_years_day ? "seasonal_break" : "holiday";
};

const cellOf = (probability: number | null, hour: number, start: number, now: Date): TrendCell => {
  const percent = probability === null ? null : percentOf(probability);
  return {
    hour,
    percent,
    band: percent === null ? null : bandOf(percent),
    is_past: start + (hour + 1) * MS_PER_HOUR <= now.getTime(),
  };
};

const rowOf = (day: TrendDay, intent: Intent, now: Date): TrendRow | null => {
  const date = calendarDay(day.date);
  const today = calendarDay(dayKey(now));
  if (date === null || today === null) return null;
  const kind = kindOf(day.dow_type);
  const values = intent === "borrow" ? day.p_bike : day.p_dock;
  return {
    date,
    kind,
    off_mark: offMark(date, kind),
    days_ahead: Math.round((startOf(date) - startOf(today)) / MS_PER_DAY),
    cells: values.map((value, hour) => cellOf(value, hour, startOf(date), now)),
  };
};

const currentOf = (rows: readonly TrendRow[], now: Date): TrendCellId | null => {
  const [date, hour] = [dayKey(now), hourOf(now)];
  const row = rows.find((one) => one.date.key === date);
  return row?.cells.some((cell) => cell.hour === hour) === true ? { date, hour } : null;
};

/** **その意図で出せる時間が 1 つも無ければ null**（欄ごと「まだ出せません」）。 */
export const makeTrend = (trend: Trend | null, intent: Intent, now: Date): TrendView | null => {
  const profile_date = trend === null ? null : calendarDay(trend.profile_date);
  if (trend === null || profile_date === null) return null;
  const rows = trend.days
    .map((day) => rowOf(day, intent, now))
    .filter((row): row is TrendRow => row !== null);
  const hasValue = rows.some((row) => row.cells.some((cell) => cell.percent !== null));
  return hasValue ? { intent, profile_date, rows, current: currentOf(rows, now) } : null;
};

/** 隣り合う時間で段が同じものを 1 つにまとめる（168 個を 1 つずつ読ませない）。 */
export const runsOf = (cells: readonly TrendCell[]): readonly TrendRun[] =>
  cells.reduce<readonly TrendRun[]>((runs, cell) => {
    const previous = runs.at(-1);
    const continues = previous?.band === cell.band && previous.last === cell.hour - 1;
    return previous !== undefined && continues
      ? [...runs.slice(0, -1), { ...previous, last: cell.hour }]
      : [...runs, { band: cell.band, first: cell.hour, last: cell.hour }];
  }, []);

const LAST_HOUR = 23;
/** 矢印のキーで動く向き（日, 時間）。 */
const STEPS: Readonly<Record<string, readonly [number, number]>> = {
  ArrowLeft: [0, -1],
  ArrowRight: [0, 1],
  ArrowUp: [-1, 0],
  ArrowDown: [1, 0],
};

const clamp = (value: number, max: number): number => Math.min(max, Math.max(0, value));

/** 矢印のキーを押した後のマス。**端では止まる**（反対側へ回らない）。矢印でなければ null。 */
export const movedCell = (
  view: TrendView,
  from: TrendCellId | null,
  key: string,
): TrendCellId | null => {
  const step = STEPS[key];
  if (step === undefined) return null;
  const at = Math.max(
    0,
    view.rows.findIndex((row) => row.date.key === from?.date),
  );
  const row = view.rows[clamp(at + step[0], view.rows.length - 1)];
  if (row === undefined) return null;
  return { date: row.date.key, hour: clamp((from?.hour ?? 0) + step[1], LAST_HOUR) };
};
