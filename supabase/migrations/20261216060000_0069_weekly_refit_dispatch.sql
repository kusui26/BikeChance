-- ────────────────────────────────────────────────────────────────
-- 0069 — 月曜の当てはめ直しを起こす仕事（`/api/jobs/weekly-dispatch`）を見張りに入れる
--        （開発プランの D-52、W15 プランの W15-06・所見 258）
-- ────────────────────────────────────────────────────────────────
-- GitHub Actions の `weekly-refit.yml` の定時（月曜 10:30 JST）は 6 週続けて 15:00 までに来ず、
-- 何時間も遅れて来る（12/15 は火曜 01:16）。**月曜 10:45 JST の Vercel Cron** が、その日曜の
-- `weekly_refit` が済んでも落ちても走ってもいなければ、最終学習日＝日曜・試しでない形で
-- `workflow_dispatch` で起こし、`job_runs` に `dispatch_weekly_refit` として残す。起こしたときは
-- `detail.dispatched` に `weekly-refit.yml` を書く——**同じ日に 2 度起こさない鍵**。
--
--   * **起こしても起こさなくても `ok`**（0065 の `dispatch_daily` と同じ）。同時に呼ばれた回だけが
--     `skipped`
--   * **見張りは週 1 回の仕事として**：`expected_every = 7 日`、`missing_after = 8 日`。月曜の回が
--     来なければ火曜 10:45 ごろから鳴る
--   * **`failure_note` は付けない**（0041：再実行では取り返せない失敗にだけ書く）。起こせなかった
--     週は手で起こせば取り返せる。人がすることは `note` とデータ辞書に書く
--
-- `cron_job_name` は NULL（pg_cron ではなく Vercel Cron）。

insert into public.monitored_jobs
  (job_name, expected_every, missing_after, is_active, cron_job_name, note)
values
  ('dispatch_weekly_refit', interval '7 days', interval '8 days', true, null,
   'Vercel Cron 月曜 10:45 JST（WEEKLY_DISPATCH_CRON。D-52）。その日曜の weekly_refit が済んでも'
   '落ちても走ってもいなければ、weekly-refit.yml を最終学習日＝日曜・試しでない形で'
   ' workflow_dispatch で起こす。起こしたときは detail.dispatched（同じ日に 2 度は起こさない）。'
   '落ちたら GitHub のトークン（GITHUB_DISPATCH_TOKEN）の期限と権限を確かめ、手で起こす'
   '（gh workflow run weekly-refit.yml -f to_date=日曜 -f trial=false）。昇格は人が記録の PR を読んでから')
on conflict (job_name) do update
  set expected_every = excluded.expected_every,
      missing_after  = excluded.missing_after,
      is_active      = excluded.is_active,
      cron_job_name  = excluded.cron_job_name,
      note           = excluded.note;

comment on column public.job_runs.status is
  'running（実行中）/ ok / failed / skipped（やることが無かった回：evaluate_daily の予測ログが 2 システムとも無い日（0053）、天気の取り直しの回でその時間の発行が保存済みだったとき（0063）、日次の枠を起こす回（0065）と月曜の当てはめ直しを起こす回（0069）で同時に呼ばれた回）。監視（check_jobs_missing）は ok だけを成功と数える。';
