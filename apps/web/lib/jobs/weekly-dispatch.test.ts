import { describe, expect, it } from "vitest";
import type { DispatchParams } from "./daily-dispatch";
import type { DispatchPort, JobRunRecord } from "./dispatch-port";
import { JobError } from "./errors";
import type { GitHubPort, Workflow, WorkflowInputs } from "./github-dispatch";
import {
  WEEKLY_DISPATCH_JOB_NAME,
  WEEKLY_WATCHED_JOBS,
  decideWeekly,
  dispatchWeeklyRefit,
  lastSunday,
  refitInputs,
  weeklyStateOf,
  type WeeklyState,
} from "./weekly-dispatch";

/** 2026-12-21（月）10:45:20 JST。直近の日曜は 12-20 */
const NOW = new Date("2026-12-21T01:45:20.000Z");
const SUNDAY = "2026-12-20";
const RUN_ID = 700;
const TOKEN = "test-dispatch-token-value-0123456789";

const row = (
  id: number,
  job_name: string,
  status: string,
  started_at: string,
  detail: Record<string, unknown> | null = null,
): JobRunRecord => ({ id, job_name, status, started_at, detail });

const stateOf = (rows: readonly JobRunRecord[], now: Date = NOW): WeeklyState =>
  weeklyStateOf(rows, { now, run_id: RUN_ID });

/** 起こす条件がそろった状態（月曜・まだ何も無い）。 */
const base: WeeklyState = stateOf([]);

describe("直近の日曜（今日を含まない。weekly_refit.last_sunday と同じ）", () => {
  it.each([
    ["2026-12-21", "2026-12-20"], // 月曜 → 昨日
    ["2026-12-22", "2026-12-20"], // 火曜（所見 258 の遅れた定時の日）
    ["2026-12-26", "2026-12-20"], // 土曜
    ["2026-12-20", "2026-12-13"], // 日曜 → 1 週前（今日の分はまだ無い）
    ["2027-01-04", "2027-01-03"], // 年をまたぐ
  ])("%s → %s", (today, sunday) => {
    expect(lastSunday(today)).toBe(sunday);
  });

  it("**JST で数える**（UTC では日曜の 15:00 でも、JST では月曜 00:00）", () => {
    const state = stateOf([], new Date("2026-12-20T15:00:00Z"));
    expect(state).toMatchObject({ monday: true, target_date: SUNDAY });
  });

  it("判断に読むのは当てはめ直しと、自分の記録", () => {
    expect(WEEKLY_WATCHED_JOBS).toEqual(["weekly_refit", WEEKLY_DISPATCH_JOB_NAME]);
  });
});

describe("読んだ行から、判断の材料を作る", () => {
  it("**その日曜の行だけ**を済んだ・落ちたと見る（前の週の行は見ない）", () => {
    const rows = [
      row(1, "weekly_refit", "failed", "2026-12-15T04:07:27+09:00", { date: "2026-12-14" }),
      row(2, "weekly_refit", "ok", "2026-12-14T12:55:00+09:00", { date: "2026-12-13" }),
    ];
    expect(stateOf(rows)).toMatchObject({ done: false, failed: false });
    const today = [row(3, "weekly_refit", "ok", "2026-12-21T10:40:00+09:00", { date: SUNDAY })];
    expect(stateOf(today).done).toBe(true);
    const failed = [
      row(4, "weekly_refit", "failed", "2026-12-21T10:40:00+09:00", { date: SUNDAY }),
    ];
    expect(stateOf(failed).failed).toBe(true);
  });

  it("走っている当てはめ直しは、上限（240 分）の内に始まったものだけ", () => {
    const fresh = row(5, "weekly_refit", "running", "2026-12-21T10:30:00+09:00");
    const stale = row(6, "weekly_refit", "running", "2026-12-21T06:30:00+09:00");
    expect(stateOf([fresh]).running).toBe(true);
    expect(stateOf([stale]).running).toBe(false);
  });

  it("今日起こしたか：**`ok` で `dispatched` のある今日の行だけ**", () => {
    const today = { dispatched: "weekly-refit.yml" };
    expect(
      stateOf([row(7, WEEKLY_DISPATCH_JOB_NAME, "ok", "2026-12-21T10:45:20+09:00", today)]),
    ).toMatchObject({ dispatched_today: true });
    const none = row(8, WEEKLY_DISPATCH_JOB_NAME, "ok", "2026-12-21T10:45:00+09:00", {});
    const failed = row(9, WEEKLY_DISPATCH_JOB_NAME, "failed", "2026-12-21T10:45:00+09:00", today);
    const sunday = row(10, WEEKLY_DISPATCH_JOB_NAME, "ok", "2026-12-20T23:59:00+09:00", today);
    expect(stateOf([none, failed, sunday]).dispatched_today).toBe(false);
  });

  it("同時に呼ばれた回：自分より id が小さく、10 分の内に始まった走っている回", () => {
    const earlier = row(RUN_ID - 1, WEEKLY_DISPATCH_JOB_NAME, "running", "2026-12-21T01:45:19Z");
    const later = row(RUN_ID + 1, WEEKLY_DISPATCH_JOB_NAME, "running", "2026-12-21T01:45:21Z");
    const stale = row(RUN_ID - 2, WEEKLY_DISPATCH_JOB_NAME, "running", "2026-12-21T01:00:00Z");
    expect(stateOf([earlier]).concurrent).toBe(true);
    expect(stateOf([later, stale]).concurrent).toBe(false);
  });
});

describe("起こすか", () => {
  it("**月曜で、その日曜の回が何も無ければ起こす**", () => {
    expect(base).toMatchObject({ monday: true, target_date: SUNDAY });
    expect(decideWeekly(base)).toEqual({ kind: "dispatch" });
  });

  it.each([
    ["not_monday", { monday: false }],
    ["already_done", { done: true }],
    ["already_failed", { failed: true }],
    ["already_running", { running: true }],
    ["already_dispatched", { dispatched_today: true }],
    ["concurrent", { concurrent: true }],
  ] as const)("%s なら起こさない", (reason, change) => {
    expect(decideWeekly({ ...base, ...change })).toEqual({ kind: "none", reason });
  });

  it("**同時に呼ばれた回は、月曜でなくても skipped の理由**（最初に見る）", () => {
    expect(decideWeekly({ ...base, monday: false, concurrent: true })).toEqual({
      kind: "none",
      reason: "concurrent",
    });
  });

  it("**入力は最終学習日（日曜）と、試しの形にしないこと**（GitHub は文字列で受ける）", () => {
    expect(refitInputs(SUNDAY)).toEqual({ to_date: SUNDAY, trial: "false" });
  });
});

// ── 本体（DB と GitHub は代役）──────────────────────────────────
type Dispatched = { readonly workflow: Workflow; readonly inputs: WorkflowInputs | undefined };

type Fake = {
  readonly params: DispatchParams;
  readonly finished: { status: string; detail: Record<string, unknown> }[];
  readonly dispatched: Dispatched[];
  readonly asked: Workflow[];
  readonly read: { names: readonly string[]; since: Date }[];
};

const fake = (
  rows: readonly JobRunRecord[],
  overrides: {
    readonly now?: Date;
    readonly active?: number;
    readonly dispatchThrows?: Error;
    readonly startThrows?: Error;
    readonly finishThrows?: Error;
  } = {},
): Fake => {
  const finished: Fake["finished"] = [];
  const dispatched: Dispatched[] = [];
  const asked: Workflow[] = [];
  const read: Fake["read"] = [];
  const db: DispatchPort = {
    jobStarted: async () => {
      if (overrides.startThrows) throw overrides.startThrows;
      return RUN_ID;
    },
    jobFinished: async (_id, status, detail) => {
      if (overrides.finishThrows) throw overrides.finishThrows;
      finished.push({ status, detail: { ...detail } });
    },
    runsSince: async (names, since) => {
      read.push({ names, since });
      return rows;
    },
  };
  const github: GitHubPort = {
    activeRuns: async (workflow) => {
      asked.push(workflow);
      return overrides.active ?? 0;
    },
    dispatch: async (workflow, inputs) => {
      if (overrides.dispatchThrows) throw overrides.dispatchThrows;
      dispatched.push({ workflow, inputs });
    },
  };
  const now = overrides.now ?? NOW;
  return { params: { db, github, now, secrets: [TOKEN] }, finished, dispatched, asked, read };
};

describe("月曜の当てはめ直しを起こす本体", () => {
  it("**月曜で何も無ければ、日曜・試しでない形で起こし、`dispatched` を残す**", async () => {
    const run = fake([]);
    const summary = await dispatchWeeklyRefit(run.params);
    expect(summary).toMatchObject({ ok: true, action: "dispatched", target_date: SUNDAY });
    expect(run.dispatched).toEqual([
      { workflow: "weekly-refit.yml", inputs: { to_date: SUNDAY, trial: "false" } },
    ]);
    expect(run.finished).toHaveLength(1);
    expect(run.finished[0]?.status).toBe("ok");
    expect(run.finished[0]?.detail).toMatchObject({
      action: "dispatched",
      dispatched: "weekly-refit.yml",
      target_date: SUNDAY,
      active_runs: 0,
    });
  });

  it("**日曜の 0 時（JST）から**読む（日曜の行と今日の行が入る）", async () => {
    const run = fake([]);
    await dispatchWeeklyRefit(run.params);
    expect(run.read[0]?.since.toISOString()).toBe("2026-12-19T15:00:00.000Z");
    expect(run.read[0]?.names).toEqual(WEEKLY_WATCHED_JOBS);
  });

  it("**月曜でなければ GitHub に聞きもしない**（試しの回。ok で記録する）", async () => {
    const run = fake([], { now: new Date("2026-12-17T01:00:00Z") }); // 木曜 10:00 JST
    const summary = await dispatchWeeklyRefit(run.params);
    expect(summary).toMatchObject({
      ok: true,
      action: "none",
      reason: "not_monday",
      target_date: "2026-12-13",
    });
    expect(run.asked).toEqual([]);
    expect(run.dispatched).toEqual([]);
    expect(run.finished[0]?.status).toBe("ok");
    expect(run.finished[0]?.detail).not.toHaveProperty("dispatched");
  });

  it("**定時か手で済んでいれば起こさない**", async () => {
    const done = row(1, "weekly_refit", "ok", "2026-12-21T10:40:00+09:00", { date: SUNDAY });
    const run = fake([done]);
    expect(await dispatchWeeklyRefit(run.params)).toMatchObject({ reason: "already_done" });
    expect(run.asked).toEqual([]);
  });

  it("**落ちた回をやり直さない**（人が detail.phase を読んでから起こす）", async () => {
    const failed = row(1, "weekly_refit", "failed", "2026-12-21T10:40:00+09:00", { date: SUNDAY });
    const run = fake([failed]);
    expect(await dispatchWeeklyRefit(run.params)).toMatchObject({ reason: "already_failed" });
    expect(run.dispatched).toEqual([]);
  });

  it("**GitHub で走っている回があれば起こさない**（門で待っている定時の回に任せる）", async () => {
    const run = fake([], { active: 1 });
    const summary = await dispatchWeeklyRefit(run.params);
    expect(summary).toMatchObject({ ok: true, action: "none", reason: "already_running" });
    expect(run.asked).toEqual(["weekly-refit.yml"]);
    expect(run.dispatched).toEqual([]);
    expect(run.finished[0]?.detail).toMatchObject({ active_runs: 1 });
  });

  it("**同時に呼ばれた回は skipped**（GitHub に聞かず、起こさない）", async () => {
    const earlier = row(RUN_ID - 1, WEEKLY_DISPATCH_JOB_NAME, "running", "2026-12-21T01:45:19Z");
    const run = fake([earlier]);
    const summary = await dispatchWeeklyRefit(run.params);
    expect(summary).toMatchObject({ ok: true, action: "skipped", reason: "concurrent" });
    expect(run.asked).toEqual([]);
    expect(run.finished[0]?.status).toBe("skipped");
  });

  it("**記録を始められなければ起こさない**（記録が冪等の鍵）", async () => {
    const run = fake([], { startThrows: new Error("db down") });
    expect((await dispatchWeeklyRefit(run.params)).ok).toBe(false);
    expect(run.asked).toEqual([]);
    expect(run.dispatched).toEqual([]);
  });

  it("**起こせなければ failed で記録して 500 の形**（トークンは記録にも応答にも出ない）", async () => {
    const failure = new JobError({
      phase: "fetch",
      error_name: "UnexpectedHttpStatus",
      http_status: 403,
      message: "GitHub の API（weekly-refit.yml の workflow_dispatch）",
    });
    const run = fake([], { dispatchThrows: failure });
    const summary = await dispatchWeeklyRefit(run.params);
    expect(summary).toMatchObject({ ok: false, error: { http_status: 403 } });
    expect(run.finished[0]?.status).toBe("failed");
    expect(JSON.stringify([summary, run.finished])).not.toContain(TOKEN);
  });

  it("**思わぬ例外のトークンも伏せる**", async () => {
    const run = fake([], { dispatchThrows: new Error(`boom ${TOKEN}`) });
    const summary = await dispatchWeeklyRefit(run.params);
    expect(summary.ok).toBe(false);
    expect(JSON.stringify([summary, run.finished])).not.toContain(TOKEN);
  });

  it("**起こした後に記録できなければ ok にしない**（次の回が二重に起こしうるので 500）", async () => {
    const run = fake([], { finishThrows: new Error("db down") });
    const summary = await dispatchWeeklyRefit(run.params);
    expect(run.dispatched).toHaveLength(1);
    expect(summary).toMatchObject({ ok: false, action: "dispatched" });
  });
});
