/**
 * 月曜の当てはめ直しを起こす（開発プランの D-52、W15 プランの W15-06）。
 *
 * GitHub Actions の定時（月曜 10:30 JST）は 6 週続けて 15:00 までに来ず、来ても何時間も遅れる
 * （12/15 は火曜 01:16。所見 258）。**月曜 10:45 JST**（日次の枠の 10:35 の後）に、まだ済んでいなければ
 * `weekly-refit.yml` を `workflow_dispatch` で起こす。**入力は最終学習日（＝昨日の日曜）と
 * `trial: false`**——手で起こす回の既定（試しの形）にしない。日曜の枠（学習サンプル・プロファイル・
 * 日次評価）はワークフローの前提の門が自分で待つ（D-45）ので、ここでは見ない。
 * **昇格はしない**（記録の PR を人が読んでから。D-45、CLAUDE.md §6）。
 *
 * **起こさない**とき（どれも `ok` で記録する。同時に呼ばれた回だけ `skipped`）：
 *
 *   * 月曜でない（手で叩いた試しの回）
 *   * その日曜の `weekly_refit` が `ok`（定時か手で済んだ）・`failed`（**落ちた回をやり直さない**。
 *     人が `detail.phase` を読んでから起こす。W8-05）・走っている
 *   * 今日すでに起こした（`detail.dispatched`）・GitHub で回が走っている（定時が来ている）
 *
 * 後から来た定時の回は、既定の最終学習日（直近の日曜）の `ok` を見て何もしない（`--skip-if-done`）。
 */
import { jstDate, shiftDate } from "@bikechance/shared";
import type { DispatchParams } from "./daily-dispatch";
import { jstMidnight } from "./daily-dispatch";
import type { JobRunRecord } from "./dispatch-port";
import { failureOf, finishRun, startRun } from "./dispatch-record";
import type { JobFailure } from "./errors";
import { WEEKLY_REFIT_WORKFLOW } from "./github-dispatch";

export const WEEKLY_DISPATCH_JOB_NAME = "dispatch_weekly_refit";

/** 当てはめ直しそのものの `job_runs` の名前（`bikechance_ml.jobs.weekly_refit`）。 */
const REFIT_JOB = "weekly_refit";

/** 判断に読む `job_runs` の名前。 */
export const WEEKLY_WATCHED_JOBS = [REFIT_JOB, WEEKLY_DISPATCH_JOB_NAME] as const;

/** 走っている起こす回を「同時に呼ばれた回」とみなす時間。上限（60 秒）より十分長い。 */
const CONCURRENT_WINDOW_MS = 10 * 60 * 1000;

/** 走っている `weekly_refit` を「まだ走っている」とみなす時間。ワークフローの上限（240 分）。 */
const REFIT_RUNNING_WINDOW_MS = 240 * 60 * 1000;

/** `Date#getUTCDay` の日曜と月曜。 */
const SUNDAY = 0;
const MONDAY = 1;
const DAYS_PER_WEEK = 7;

/** 判断の材料（`job_runs` の行と時刻から）。 */
export type WeeklyState = {
  /** 直近の日曜（今日を含まない。JST）。月曜なら昨日。**起こすときの最終学習日** */
  readonly target_date: string;
  readonly monday: boolean;
  /** その日曜の `weekly_refit` の行（`ok`・`failed`・走っている） */
  readonly done: boolean;
  readonly failed: boolean;
  readonly running: boolean;
  /** 今日（JST）すでに起こしたか */
  readonly dispatched_today: boolean;
  /** 自分より前に始まって、まだ走っている起こす回があるか */
  readonly concurrent: boolean;
};

export type WeeklyNoneReason =
  | "concurrent"
  | "not_monday"
  | "already_done"
  | "already_failed"
  | "already_running"
  | "already_dispatched";

export type WeeklyDecision =
  { readonly kind: "dispatch" } | { readonly kind: "none"; readonly reason: WeeklyNoneReason };

/** JST の暦日の曜日（日曜 0〜土曜 6）。 */
const weekdayOf = (iso: string): number => new Date(`${iso}T00:00:00Z`).getUTCDay();

/** **直近の日曜（今日を含まない）**。`weekly_refit.last_sunday` と同じ決め方（所見 258）。 */
export const lastSunday = (today: string): string => {
  const days_back = (weekdayOf(today) - SUNDAY + DAYS_PER_WEEK) % DAYS_PER_WEEK || DAYS_PER_WEEK;
  return shiftDate(today, -days_back);
};

/** その日曜の `weekly_refit` で、状態が `status` の行があるか。 */
const hasRefit = (rows: readonly JobRunRecord[], status: string, target_date: string): boolean =>
  rows.some(
    (row) =>
      row.job_name === REFIT_JOB && row.status === status && row.detail?.["date"] === target_date,
  );

/** 上限の時間の内に始まって、まだ走っている `weekly_refit` があるか（日付は門を出るまで書かれない）。 */
const isRefitRunning = (rows: readonly JobRunRecord[], now: Date): boolean =>
  rows.some(
    (row) =>
      row.job_name === REFIT_JOB &&
      row.status === "running" &&
      now.getTime() - Date.parse(row.started_at) < REFIT_RUNNING_WINDOW_MS,
  );

/** 今日（JST）に起こした回（`ok` の行の `detail.dispatched`）があるか。 */
const dispatchedSince = (rows: readonly JobRunRecord[], since: Date): boolean =>
  rows.some(
    (row) =>
      row.job_name === WEEKLY_DISPATCH_JOB_NAME &&
      row.status === "ok" &&
      Date.parse(row.started_at) >= since.getTime() &&
      row.detail?.["dispatched"] === WEEKLY_REFIT_WORKFLOW,
  );

/** 自分より行 id の小さい、走っている起こす回があるか（同時に呼ばれた回）。 */
const isConcurrent = (rows: readonly JobRunRecord[], run_id: number, now: Date): boolean =>
  rows.some(
    (row) =>
      row.job_name === WEEKLY_DISPATCH_JOB_NAME &&
      row.status === "running" &&
      row.id < run_id &&
      now.getTime() - Date.parse(row.started_at) < CONCURRENT_WINDOW_MS,
  );

/** 読んだ行から、判断の材料を作る。 */
export const weeklyStateOf = (
  rows: readonly JobRunRecord[],
  params: { readonly now: Date; readonly run_id: number },
): WeeklyState => {
  const today = jstDate(params.now);
  const target_date = lastSunday(today);
  return {
    target_date,
    monday: weekdayOf(today) === MONDAY,
    done: hasRefit(rows, "ok", target_date),
    failed: hasRefit(rows, "failed", target_date),
    running: isRefitRunning(rows, params.now),
    dispatched_today: dispatchedSince(rows, jstMidnight(today)),
    concurrent: isConcurrent(rows, params.run_id, params.now),
  };
};

/** 起こさない理由を、見る順に並べたもの（最初に当たった理由で止める）。 */
const NONE_CHECKS: readonly (readonly [WeeklyNoneReason, (state: WeeklyState) => boolean])[] = [
  ["concurrent", (state) => state.concurrent],
  ["not_monday", (state) => !state.monday],
  ["already_done", (state) => state.done],
  ["already_failed", (state) => state.failed],
  ["already_running", (state) => state.running],
  ["already_dispatched", (state) => state.dispatched_today],
];

/** 起こすか（GitHub で走っている回を見る前）。 */
export const decideWeekly = (state: WeeklyState): WeeklyDecision => {
  const hit = NONE_CHECKS.find(([, applies]) => applies(state));
  return hit === undefined ? { kind: "dispatch" } : { kind: "none", reason: hit[0] };
};

export type WeeklyAction = "dispatched" | "none" | "skipped";

export type WeeklyDispatchSummary = {
  readonly ok: boolean;
  readonly action: WeeklyAction | null;
  readonly target_date: string | null;
  readonly reason: WeeklyNoneReason | null;
  readonly error: JobFailure | null;
};

/** 判断と結果（記録と応答の両方の素。**トークンは入らない**）。 */
type WeeklyOutcome = {
  readonly state: WeeklyState;
  readonly decision: WeeklyDecision;
  /** 起こす前に数えた、GitHub で走っている回（数えなかったら null） */
  readonly active_runs: number | null;
};

const reasonOf = (outcome: WeeklyOutcome): WeeklyNoneReason | null =>
  outcome.decision.kind === "none" ? outcome.decision.reason : null;

const actionOf = (outcome: WeeklyOutcome): WeeklyAction => {
  if (outcome.decision.kind === "dispatch") {
    return "dispatched";
  }
  return reasonOf(outcome) === "concurrent" ? "skipped" : "none";
};

/** 起こすときの入力：**最終学習日は日曜、試しの形にしない**（GitHub は入力を文字列で受ける）。 */
export const refitInputs = (target_date: string): Readonly<Record<string, string>> => ({
  to_date: target_date,
  trial: "false",
});

/** 走っている回があれば起こさない。無ければ起こす。 */
const act = async (params: DispatchParams, state: WeeklyState): Promise<WeeklyOutcome> => {
  const decision = decideWeekly(state);
  if (decision.kind === "none") {
    return { state, decision, active_runs: null };
  }
  const active_runs = await params.github.activeRuns(WEEKLY_REFIT_WORKFLOW);
  if (active_runs > 0) {
    return { state, decision: { kind: "none", reason: "already_running" }, active_runs };
  }
  await params.github.dispatch(WEEKLY_REFIT_WORKFLOW, refitInputs(state.target_date));
  return { state, decision, active_runs };
};

/** 記録の `detail`。**起こしたときだけ `dispatched` を書く**（同じ日に 2 度起こさない鍵）。 */
export const weeklyDetailOf = (outcome: WeeklyOutcome): Record<string, unknown> => ({
  action: actionOf(outcome),
  target_date: outcome.state.target_date,
  reason: reasonOf(outcome),
  ...(outcome.decision.kind === "dispatch" ? { dispatched: WEEKLY_REFIT_WORKFLOW } : {}),
  active_runs: outcome.active_runs,
  state: outcome.state,
});

const summaryOf = (outcome: WeeklyOutcome, error: JobFailure | null): WeeklyDispatchSummary => ({
  ok: error === null,
  action: actionOf(outcome),
  target_date: outcome.state.target_date,
  reason: reasonOf(outcome),
  error,
});

const failedSummary = (error: JobFailure): WeeklyDispatchSummary => ({
  ok: false,
  action: null,
  target_date: null,
  reason: null,
  error,
});

/** 読んで、決めて、（要れば）起こす。**読むのは日曜の 0 時から**（日曜の行と今日の行が入る）。 */
const decideAndAct = async (params: DispatchParams, run_id: number): Promise<WeeklyOutcome> => {
  const since = jstMidnight(lastSunday(jstDate(params.now)));
  const rows = await params.db.runsSince(WEEKLY_WATCHED_JOBS, since);
  return act(params, weeklyStateOf(rows, { now: params.now, run_id }));
};

const finishOk = async (
  params: DispatchParams,
  run_id: number,
  outcome: WeeklyOutcome,
): Promise<WeeklyDispatchSummary> => {
  const status = actionOf(outcome) === "skipped" ? "skipped" : "ok";
  return summaryOf(outcome, await finishRun(params, run_id, status, weeklyDetailOf(outcome)));
};

const finishFailed = async (
  params: DispatchParams,
  run_id: number,
  error: JobFailure,
): Promise<WeeklyDispatchSummary> => {
  await finishRun(params, run_id, "failed", { action: null, error });
  return failedSummary(error);
};

/**
 * 月曜の当てはめ直しを起こす本体。**記録を始められなければ起こさない**（`job_runs` が冪等の鍵）。
 */
export const dispatchWeeklyRefit = async (
  params: DispatchParams,
): Promise<WeeklyDispatchSummary> => {
  const started = await startRun(params, WEEKLY_DISPATCH_JOB_NAME);
  if (typeof started !== "number") {
    return failedSummary(started);
  }
  return decideAndAct(params, started).then(
    async (outcome) => finishOk(params, started, outcome),
    async (cause: unknown) => finishFailed(params, started, failureOf(params, cause)),
  );
};
