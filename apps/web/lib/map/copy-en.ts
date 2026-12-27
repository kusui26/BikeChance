/**
 * 英語の言葉（D-61）。日本語（`copy-ja.ts`）と同じ中身を言う。**断定しない**のも同じ。
 * 時刻は日本時間で、基の観測の時刻には JST と添える（海外から開く人のため）。
 */
import type { SystemId } from "@bikechance/shared";
import type { Band, Intent } from "./chance";
import type { Copy } from "./copy";
import type { Footnote } from "./outlook";
import type { CalendarDay, TrendRow, TrendRun } from "./trend";

/** 「借りられる」は自転車が 1 台以上、「返せる」は空きが 1 つ以上。 */
const THING: Readonly<Record<Intent, string>> = { borrow: "a bike", return: "a free space" };
const BAND: Readonly<Record<Band, string>> = {
  high: "Very likely",
  medium: "Likely",
  low: "Have a plan B",
};
const SERVICES: Readonly<Record<SystemId, string>> = {
  hellocycling: "HELLO CYCLING",
  "docomo-cycle": "NOLL (docomo bike share)",
};
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;
const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;
const UNKNOWN = "—";
const COLLECTING = "still collecting data";
const GAP_NOTE = "There is no forecast for times without a bar.";

const basis = (clock: string): string => `Forecast from data observed at ${clock} JST`;

const footnote = (note: Footnote, clock: (at: Date) => string): string | null => {
  const [headline, bars] = [note.headline_basis, note.bars_basis];
  if (bars === null) return headline === null ? null : `${basis(clock(headline))}.`;
  if (headline === null) return `${basis(clock(bars))}. ${GAP_NOTE}`;
  return (
    `The chance above uses data observed at ${clock(headline)}, ` +
    `and the bars use ${clock(bars)} (JST). ${GAP_NOTE}`
  );
};

const monthDay = (day: CalendarDay): string => `${MONTHS[day.month - 1] ?? ""} ${day.day}`;

const weekday = (row: TrendRow): string =>
  `${WEEKDAYS[row.date.weekday] ?? ""}${row.off_mark === null ? "" : " (holiday)"}`;

const shortDate = (row: TrendRow): string => (row.days_ahead === 0 ? "Today" : monthDay(row.date));

const cellText = (row: TrendRow, hour: number, intent: Intent): string => {
  const cell = row.cells.find((one) => one.hour === hour);
  const hasValue = cell !== undefined && cell.percent !== null && cell.band !== null;
  const value = hasValue
    ? `${cell.percent}% chance of ${THING[intent]} (${BAND[cell.band]})`
    : COLLECTING;
  return `${weekday(row)}, ${monthDay(row.date)}, ${hour}:00–${hour}:59: ${value}`;
};

const hours = (run: TrendRun): string => `${run.first}:00–${run.last}:59`;

const summary = (row: TrendRow, runs: readonly TrendRun[]): string => {
  const bands: readonly (Band | null)[] = ["high", "medium", "low", null];
  const parts = bands.flatMap((band) => {
    const found = runs.filter((run) => run.band === band).map(hours);
    return found.length === 0
      ? []
      : [`${band === null ? COLLECTING : BAND[band]} ${found.join(", ")}`];
  });
  return [`${weekday(row)}, ${monthDay(row.date)}`, ...parts].join("; ");
};

export const EN: Copy = {
  lang: "en",
  service: ({ system_id }) => SERVICES[system_id],
  intent: { borrow: "Rent", return: "Return" },
  band: BAND,
  arrival: (clock) => `Arriving at ${clock}`,
  departure: (clock) => `Leaving at ${clock}`,
  chance: (intent, percent) => `${percent}% chance of ${THING[intent]}`,
  basis,
  footnote,
  reference: "Rough estimate",
  bars: {
    stale_feed: "The operator's data is delayed, so there is no forecast right now.",
    no_forecast: "No forecast right now",
    other_times: "There is no forecast for other times right now.",
  },
  count_changed:
    "The count changed after this forecast was made. A new one comes in a few minutes.",
  freshness: (freshness) => {
    if (freshness.kind === "unknown") return "Observation time unknown";
    const text = `Seen ${freshness.age_min} min ago`;
    return freshness.kind === "stale" ? `${text} (updates are delayed)` : text;
  },
  count_title: { borrow: "Bikes", return: "Free spaces" },
  count: (count) => {
    if (count.kind === "count") return { value: `${count.value}`, unit: null };
    return { value: count.kind === "unbounded" ? "No limit" : UNKNOWN, unit: null };
  },
  stopped: { borrow: "Renting is stopped", return: "Returning is stopped" },
  unnamed: "(name not available)",
  trend: {
    title: (intent) => `Usual pattern: chance of ${THING[intent]}`,
    footnote: (profile_date) =>
      `Made from the 4 weeks up to ${monthDay(profile_date)}, by day type and hour. ` +
      "It does not look at the current count, so it is not a forecast. Gray hours are still collecting data.",
    unavailable: "The usual pattern is not available yet.",
    date: shortDate,
    weekday,
    cell: cellText,
    summary,
  },
  trip: {
    outcome: (percent) => `${percent}% chance you can rent and return`,
    window: (departure, arrival) => `Leave ${departure} → arrive ${arrival}`,
    unavailable: "There is no forecast for one of the two stations, so the trip cannot be checked.",
    ride: (minutes) => `${minutes} min by bike`,
    ride_estimated:
      "Estimated from the straight-line distance. The real route is longer, so you may arrive later.",
    walk: (distance_m) => `${distance_m} m`,
    notice: () =>
      "This multiplies the chance of a bike at the start by the chance of a free space at the end, " +
      "as if they did not affect each other. The same weather and time of day affect both, " +
      "so the real chance can differ.",
  },
};
