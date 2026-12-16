/**
 * 起こす仕事（日次の枠 D-50・月曜の当てはめ直し D-52）に共通の、記録の始まりと終わり。
 *
 * **`job_runs` が冪等の鍵**（起こしたことを次の回が読む）なので、記録を始められなければ起こさず、
 * 起こした後に記録できなければ失敗として返す（ルートが 500 を返す）。失敗は
 * `{ phase, http_status, error_name }` に詰め替え、文字列は秘密（GitHub のトークン）を伏せる。
 */
import type { DispatchPort } from "./dispatch-port";
import { isJobError, toJobFailure, type JobFailure } from "./errors";

/** 記録に使うもの（DB の入り口と、伏せる秘密）。 */
export type RecordDeps = {
  readonly db: DispatchPort;
  readonly secrets: readonly string[];
};

export type RunStatus = "ok" | "failed" | "skipped";

/** 捕まえた失敗を記録の形にする。**秘密は伏せる**。 */
export const failureOf = (deps: RecordDeps, cause: unknown): JobFailure =>
  isJobError(cause)
    ? cause.failure
    : toJobFailure({ phase: "unknown", cause, secrets: deps.secrets });

/** 記録を始める。行 id か、始められなかった失敗を返す（投げない）。 */
export const startRun = async (deps: RecordDeps, job_name: string): Promise<number | JobFailure> =>
  deps.db.jobStarted(job_name).catch((cause: unknown) => failureOf(deps, cause));

/** 記録を終える。**失敗は返す**（投げない）。 */
export const finishRun = async (
  deps: RecordDeps,
  run_id: number,
  status: RunStatus,
  detail: Record<string, unknown>,
): Promise<JobFailure | null> =>
  deps.db.jobFinished(run_id, status, detail).then(
    () => null,
    (cause: unknown) => failureOf(deps, cause),
  );
