/**
 * **表示の表**（`fixtures/display/`）：同じ応答から、iPhone と Web が同じ数と言葉を出すか（D-61）。
 *
 * 答え（`expected.json`・`percent.json`）は iPhone の Swift が書き出したもの
 * （`DisplayTableTests.swift`）。どちらかだけを直すと、ここか向こうの試験が落ちる。
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  officialAppSchema,
  stationDetailResponseSchema,
  tripCheckResponseSchema,
  type StationDetailResponse,
} from "@bikechance/shared";
import { describe, expect, it } from "vitest";
import { z } from "zod";
import { bandOf, percentOf, type Chance, type Intent } from "./chance";
import { clockText } from "./clock";
import { JA } from "./copy-ja";
import { makeOutlook, type Bars } from "./outlook";
import { capacityOf, countView, freshnessOf, type CountView } from "./station-view";
import { makeTrend, runsOf, type TrendRow } from "./trend";
import { makeTrip, type ChanceOrReason, type TripEndpoint } from "./trip";

const read = (relative: string): unknown =>
  JSON.parse(readFileSync(fileURLToPath(new URL(relative, import.meta.url)), "utf8"));

const TABLE = "../../../../fixtures/display";
const API = "../../../ios/BikeChanceCore/Tests/BikeChanceCoreTests/Fixtures";

const patchSchema = z.object({
  path: z.array(z.union([z.string(), z.number()])),
  value: z.unknown(),
});
const caseSchema = z.object({
  name: z.string(),
  response: z.string(),
  patches: z.array(patchSchema),
  now: z.iso.datetime(),
  intent: z.enum(["borrow", "return"]).default("borrow"),
  arrival: z.iso.datetime().nullish(),
  picked: z.iso.datetime().nullish(),
});
type Case = z.infer<typeof caseSchema>;

const cases = z
  .object({ ports: z.array(caseSchema), trips: z.array(caseSchema), trends: z.array(caseSchema) })
  .parse(read(`${TABLE}/cases.json`));
const answer = z.record(z.string(), z.unknown());
const expected = z
  .object({ ports: z.array(answer), trips: z.array(answer), trends: z.array(answer) })
  .parse(read(`${TABLE}/expected.json`));

const isRecord = (node: unknown): node is Record<string, unknown> =>
  typeof node === "object" && node !== null && !Array.isArray(node);

/** 道をたどって 1 か所だけを置き換える。 */
const replaced = (node: unknown, path: readonly (string | number)[], value: unknown): unknown => {
  const [key, ...rest] = path;
  if (key === undefined) return value;
  if (Array.isArray(node)) {
    return node.map((one: unknown, i) => (i === key ? replaced(one, rest, value) : one));
  }
  return isRecord(node) ? { ...node, [key]: replaced(node[key], rest, value) } : node;
};

/** 古い実応答に無い欄を、いまのサーバーが返す形で補う（iPhone は省略可で読む）。 */
const NEWER_FIELDS = { capacity_unbounded: false, capacity_est: null, capacity_days: null };
const withNewerFields = (node: unknown): unknown => {
  if (Array.isArray(node)) return node.map(withNewerFields);
  if (!isRecord(node)) return node;
  const inner = Object.fromEntries(
    Object.entries(node).map(([key, value]) => [key, withNewerFields(value)]),
  );
  return "station_id" in inner ? { ...NEWER_FIELDS, ...inner } : inner;
};

const bodyOf = (item: Case): unknown => {
  const patched = item.patches.reduce(
    (body, patch) => replaced(body, patch.path, patch.value),
    read(`${API}/${item.response}.json`),
  );
  const newer = { attribution_preface: "前置き", trend: null };
  return isRecord(patched) ? { ...newer, ...isRecordOf(withNewerFields(patched)) } : patched;
};
const isRecordOf = (node: unknown): Record<string, unknown> => (isRecord(node) ? node : {});

const detailSchema = stationDetailResponseSchema.extend({
  official_app: officialAppSchema.nullish(),
});
type Detail = Omit<StationDetailResponse, "official_app">;
const detailOf = (item: Case): Detail => detailSchema.parse(bodyOf(item));

const dateOf = (text: string | null | undefined): Date | null =>
  text === null || text === undefined ? null : new Date(text);

// ── 答えを、iPhone が書き出した形に並べる ─────────────────────────

const countAnswer = (view: CountView) => ({
  title: JA.count_title[view.intent],
  ...JA.count(view.count),
  caution: view.is_stopped ? JA.stopped[view.intent] : null,
});

const chanceAnswer = (chance: Chance, intent: Intent) => ({
  arrival: JA.arrival(clockText(chance.arrival)),
  headline: JA.chance(intent, chance.percent),
  percent: chance.percent,
  band: JA.band[chance.band],
  basis: JA.basis(clockText(chance.basis)),
  is_reference: chance.is_reference,
});

const forecastAnswer = (chance: ChanceOrReason, intent: Intent) =>
  typeof chance === "string" ? { message: JA.bars[chance] } : chanceAnswer(chance, intent);

const barsAnswer = (bars: Bars) => {
  if (bars.kind === "available") {
    const points = bars.timeline.points.map((point) => ({
      clock: clockText(point.arrival),
      percent: point.percent,
      band: JA.band[point.band],
    }));
    return { kind: bars.kind, points };
  }
  return bars.kind === "unavailable"
    ? { kind: bars.kind, message: JA.bars[bars.reason] }
    : { kind: bars.kind };
};

const portAnswer = (item: Case) => {
  const response = detailOf(item);
  const [now, station, feed] = [new Date(item.now), response.station, response.feeds[0]];
  const freshness = freshnessOf(station, feed, now);
  const outlook = makeOutlook({
    station,
    feed,
    arrival: dateOf(item.arrival),
    detail: { kind: "loaded", response },
    intent: item.intent,
    picked: dateOf(item.picked),
    now,
  });
  return {
    case: item.name,
    name: station.name ?? JA.unnamed,
    system_name: feed?.display_name,
    freshness: JA.freshness(freshness),
    counts: [countView(station, "borrow", freshness), countView(station, "return", freshness)].map(
      countAnswer,
    ),
    capacity: JA.count(capacityOf(station, feed)).value,
    headline:
      outlook.headline === null
        ? null
        : {
            ...chanceAnswer(outlook.headline.chance, item.intent),
            is_map_arrival: outlook.headline.is_map_arrival,
          },
    bars: barsAnswer(outlook.bars),
    map_mark_index: outlook.map_mark_index,
    changed_note: outlook.count_has_changed ? JA.count_changed : null,
    footnote: JA.footnote(outlook.footnote, clockText),
  };
};

const endpointAnswer = (endpoint: TripEndpoint, clock: string) => ({
  name: endpoint.station.name ?? JA.unnamed,
  clock,
  forecast: forecastAnswer(endpoint.chance, endpoint.intent),
  count: countAnswer(endpoint.count),
  freshness: JA.freshness(endpoint.freshness),
  alternatives: endpoint.alternatives.map((one) => ({
    name: one.station.name ?? JA.unnamed,
    distance: JA.trip.walk(one.distance_m),
    forecast: forecastAnswer(one.chance, endpoint.intent),
  })),
});

const tripAnswer = (item: Case) => {
  const plan = makeTrip(tripCheckResponseSchema.parse(bodyOf(item)), new Date(item.now));
  const [departure, arrival] = [clockText(plan.from.at), clockText(plan.to.at)];
  return {
    case: item.name,
    from: endpointAnswer(plan.from, JA.departure(departure)),
    to: endpointAnswer(plan.to, JA.arrival(arrival)),
    ride: {
      label: JA.trip.ride(plan.ride.minutes),
      note: plan.ride.is_estimated ? JA.trip.ride_estimated : null,
    },
    outcome:
      plan.outcome === null
        ? { message: JA.trip.unavailable }
        : {
            window: JA.trip.window(departure, arrival),
            headline: JA.trip.outcome(plan.outcome.percent),
            percent: plan.outcome.percent,
            band: JA.band[plan.outcome.band],
            notice: JA.trip.notice(plan.outcome.notice),
            is_reference: plan.outcome.is_reference,
          },
    basis: plan.basis === null ? null : JA.basis(clockText(plan.basis)),
  };
};

const rowAnswer = (row: TrendRow, intent: Intent) => ({
  date: row.date.key,
  date_text: JA.trend.date(row),
  weekday_text: JA.trend.weekday(row),
  kind: row.kind,
  percents: row.cells.map((cell) => cell.percent),
  past: row.cells.filter((cell) => cell.is_past).length,
  summary: JA.trend.summary(row, runsOf(row.cells)),
  first_cell: JA.trend.cell(row, 0, intent),
});

const trendAnswer = (item: Case) => {
  const view = makeTrend(detailOf(item).trend, item.intent, new Date(item.now));
  if (view === null) return { case: item.name, unavailable: JA.trend.unavailable };
  return {
    case: item.name,
    title: JA.trend.title(view.intent),
    footnote: JA.trend.footnote(view.profile_date),
    current: view.current,
    rows: view.rows.map((row) => rowAnswer(row, view.intent)),
  };
};

// ── 突き合わせ ──────────────────────────────────────────────────

const percentRuns = z
  .object({
    runs: z.array(
      z.object({ from: z.number(), to: z.number(), percent: z.number(), band: z.string() }),
    ),
  })
  .parse(read(`${TABLE}/percent.json`)).runs;

describe("iPhone と同じ数と言葉を出す（fixtures/display）", () => {
  it("確率の 1,001 通りで、% と段が同じ", () => {
    const all = percentRuns.flatMap((run) =>
      Array.from({ length: run.to - run.from + 1 }, (_, i) => ({
        probability_x1000: run.from + i,
        percent: run.percent,
        band: run.band,
      })),
    );
    expect(all.map((one) => one.probability_x1000)).toEqual(
      Array.from({ length: 1001 }, (_, i) => i),
    );
    for (const one of all) {
      const percent = percentOf(one.probability_x1000 / 1000);
      expect([one.probability_x1000, percent, JA.band[bandOf(percent)]]).toEqual([
        one.probability_x1000,
        one.percent,
        one.band,
      ]);
    }
  });

  it.each(cases.ports.map((item, i) => [item.name, item, i] as const))(
    "ポート：%s",
    (_n, item, i) => {
      expect(portAnswer(item)).toEqual(expected.ports[i]);
    },
  );

  it.each(cases.trips.map((item, i) => [item.name, item, i] as const))(
    "行程：%s",
    (_n, item, i) => {
      expect(tripAnswer(item)).toEqual(expected.trips[i]);
    },
  );

  it.each(cases.trends.map((item, i) => [item.name, item, i] as const))(
    "傾向：%s",
    (_n, item, i) => {
      expect(trendAnswer(item)).toEqual(expected.trends[i]);
    },
  );

  it("表の場面の数と、答えの数が同じ", () => {
    expect([cases.ports, cases.trips, cases.trends].map((list) => list.length)).toEqual(
      [expected.ports, expected.trips, expected.trends].map((list) => list.length),
    );
  });
});
