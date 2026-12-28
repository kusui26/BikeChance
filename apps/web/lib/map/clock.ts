/**
 * 時刻の書き方。**どの国で開いても日本時間で出す**（ポートはすべて日本にある）。
 * 「約 30 分後」ではなく、応答が指している時刻そのものを書く——応答は CDN に最大 3 分留まるので、
 * 相対で書くと、読んだときには別の時刻の話になる（W4 プラン §12 の 114）。
 */
const JST = "Asia/Tokyo";
export const MS_PER_MINUTE = 60_000;

const CLOCK = new Intl.DateTimeFormat("ja-JP", {
  hour: "numeric",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: JST,
});

/** 「9:05」「23:50」。 */
export const clockText = (at: Date): string => CLOCK.format(at);

const DAY_KEY = new Intl.DateTimeFormat("en-CA", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: JST,
});

/** 日本の暦日（`YYYY-MM-DD`）。 */
export const dayKey = (at: Date): string => DAY_KEY.format(at);

const HOUR = new Intl.DateTimeFormat("en-US", {
  hour: "numeric",
  hourCycle: "h23",
  timeZone: JST,
});

/** 日本時間の時（0〜23）。 */
export const hourOf = (at: Date): number => Number(HOUR.format(at));

export const addMinutes = (at: Date, minutes: number): Date =>
  new Date(at.getTime() + minutes * MS_PER_MINUTE);

/** 過ぎた分（切り捨て。先の時刻なら 0）。 */
export const minutesSince = (at: Date, now: Date): number =>
  Math.max(0, Math.floor((now.getTime() - at.getTime()) / MS_PER_MINUTE));

/** 応答の ISO 8601 を読む（形は zod が確かめてある）。 */
export const toDate = (text: string): Date => new Date(text);
