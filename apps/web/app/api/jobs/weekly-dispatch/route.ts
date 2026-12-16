/**
 * GET /api/jobs/weekly-dispatch — 月曜の当てはめ直し（`weekly-refit.yml`）が済んでいなければ、
 * `workflow_dispatch` で起こす（開発プランの D-52、W15 プランの W15-06）。月曜 10:45 JST の Vercel Cron。
 *
 * 起こすかどうか（月曜だけ、その日曜の回が済んでも落ちても走ってもいなければ、1 日 1 度）は
 * `lib/jobs/weekly-dispatch.ts` にある。依存（DB・GitHub の口・トークン）は日次の枠と同じ。
 *
 * ステータスコードの方針は日次の枠と同じ：
 *   200 起こした・何もしなかった   401 CRON_SECRET 不一致   500 起こせなかった・確かめられなかった
 * Cron はリダイレクトを追わないので 3xx は返さない（CLAUDE.md §3）。
 */
import { isAuthorizedCronRequest } from "@/lib/jobs/auth";
import { dailyDispatchParams } from "@/lib/jobs/daily-dispatch-job";
import { isJobError, toJobFailure } from "@/lib/jobs/errors";
import { dispatchWeeklyRefit, type WeeklyDispatchSummary } from "@/lib/jobs/weekly-dispatch";

/**
 * `maxDuration` は**静的なリテラルでなければならない**（Next.js がビルド時に読む）。
 * 値は `WEEKLY_DISPATCH_MAX_DURATION_S` と同じで、一致は route.test.ts で検証する。
 */
export const maxDuration = 60;

const NO_STORE = { "Cache-Control": "no-store" } as const;

const problem = (status: number, title: string, detail: string): Response =>
  Response.json({ ok: false, title, detail }, { status, headers: NO_STORE });

const summaryResponse = (summary: WeeklyDispatchSummary): Response =>
  Response.json(summary, { status: summary.ok ? 200 : 500, headers: NO_STORE });

export const GET = async (request: Request): Promise<Response> => {
  // 1. 認証。DB にもログにも何も書かずに弾く
  if (!isAuthorizedCronRequest(request.headers.get("authorization"), process.env.CRON_SECRET)) {
    return problem(401, "unauthorized", "CRON_SECRET が一致しません。");
  }

  // 2. 環境変数 → 日曜と今日の行を読む → （要れば）起こす → 記録
  try {
    return summaryResponse(await dispatchWeeklyRefit(dailyDispatchParams(process.env, new Date())));
  } catch (cause) {
    const failure = isJobError(cause) ? cause.failure : toJobFailure({ phase: "validate", cause });
    return Response.json({ ok: false, error: failure }, { status: 500, headers: NO_STORE });
  }
};
