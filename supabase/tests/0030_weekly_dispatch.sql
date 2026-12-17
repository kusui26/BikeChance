-- pgTAP: 月曜の当てはめ直しを起こす仕事（月曜 10:45 JST。開発プランの D-52、0069）
--
-- 起こすかどうかの判断は `apps/web/lib/jobs/weekly-dispatch.test.ts`。ここで見るのは **DB 側の契約**：
--
--   1. 見張りに載り、週 1 回の仕事として見られる（7 日・8 日）
--   2. 失敗の印（`failure_note`）は付けない（取り返せる失敗。0041）。人がすることは説明（`note`）に書く
--   3. 同時に呼ばれた回の `skipped` を、`job_runs.status` の説明に書く

begin;
select plan(6);

select is(
  (select expected_every from public.monitored_jobs where job_name = 'dispatch_weekly_refit'),
  interval '7 days',
  'dispatch_weekly_refit は週に 1 度は来るものとして見る');

select is(
  (select missing_after from public.monitored_jobs where job_name = 'dispatch_weekly_refit'),
  interval '8 days',
  '8 日来なければ鳴る（月曜の回が来なければ火曜から）');

select ok(
  (select is_active and cron_job_name is null from public.monitored_jobs
    where job_name = 'dispatch_weekly_refit'),
  '見張る（Vercel Cron なので pg_cron の名前は持たない）');

select is(
  (select failure_note from public.monitored_jobs where job_name = 'dispatch_weekly_refit'),
  null,
  '失敗の印（failure_note）は付けない：起こせなかった週は手で起こせば取り返せる（0041）');

select ok(
  (select note like '%GITHUB_DISPATCH_TOKEN%' and note like '%gh workflow run weekly-refit.yml%'
          and note like '%trial=false%'
     from public.monitored_jobs where job_name = 'dispatch_weekly_refit'),
  '説明に、確かめるトークンの変数名（値は書かない）と、試しでない形で手で起こす方法を書く');

select ok(
  (select col_description('public.job_runs'::regclass,
     (select attnum from pg_attribute
       where attrelid = 'public.job_runs'::regclass and attname = 'status')) like '%0069%'),
  'job_runs.status の説明に、月曜の当てはめ直しを起こす回の skipped を書く');

select * from finish();
rollback;
