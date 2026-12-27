-- 画面に出すサービスの名前（0071。開発プランの D-60）
--
-- 名前は `v1_feeds` が配り、アプリは持たない。`packages/shared` の `SYSTEMS`（Web のページの文が使う）と
-- 食い違うと、同じサービスを 2 つの名前で呼ぶことになるので、ここで値を固定する。
-- クレジットに使う会社の名前は変えない。

begin;
select plan(3);

select is(
  (select display_name from public.systems where system_id = 'docomo-cycle'),
  'NOLL（ドコモ・バイクシェア）',
  'ドコモ・バイクシェアは、いまのサービスの名前に前の名前を添えて出す');

select is(
  (select display_name from public.systems where system_id = 'hellocycling'),
  'HELLO CYCLING',
  'HELLO CYCLING は変えない');

select is(
  (select operator_name from public.systems where system_id = 'docomo-cycle'),
  '株式会社ドコモ・バイクシェア / 公共交通オープンデータ協議会',
  'クレジットの名前は変えない（会社とデータの名前は前のまま）');

select * from finish();
rollback;
