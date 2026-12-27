# BikeChance データ辞書

- **目的**：**学習・推論のパイプラインを書く人が、この 1 枚だけを読んで入力仕様を決められるようにする。** 開発プラン（なぜ・何を作るか）と週次の実装プラン（どう作ったか）とは役割を分ける。ここに書くのは**データそのものの契約**である。
- **正の所在**：スキーマの正は `supabase/migrations`、パス規約の正は `packages/shared` の `storage-path.ts` / `weather-path.ts`、Parquet の正は `apps/ml/bikechance_ml/jobs/snapshot_table.py` の `SCHEMA`。**食い違ったらコードが正で、この文書を直す。**
- **数値**：断りのないものはすべて 2026-09-08 に本番で実測した値。推測は「見込み」と書く。
- **観測期間はまだ短い**：毎分収集は **2026-09-06 20:07 JST** から、天気は **2026-09-08 00:17 JST** から。**分布や「一度も現れていない」という記述は、この期間だけの話である。** 平日 2 日ぶんしか無く、休日・雨天・イベント日を含んでいない。データが貯まったら測り直し、日付を添えて書き換える。
- **更新規則**：列・パス・センチネルの意味を変えたら、**同じ PR でこの文書も直す**。実測値を足すときは測った日付を添える。
- **変更履歴**：**v1.64（2026-12-27）ドコモ・バイクシェアの表示の名前を NOLL に合わせた**（0071、開発プランの D-60）：§4.1・§5.2 の `display_name`。**v1.63（2026-12-24 に作った。12/26 に E5 で入れる）推論が v5 の森を歩けるようにした**（計画 `docs/261219_PLAN_memory.md` の E5、開発プランの D-54）：§4.12 に `detail.added`・`detail.shadow.added`・shadow の `skipped:no_added_columns`（**v5 の森を歩く周期だけ**。v4 の森だけの周期の記録は変わらない）、§4.14 に配れる版（v4 と v5）、§7.4・§7.5 に v5 の列を作る周期の読み方（28 日の表の 13 枠と 84 日の表。shadow だけが v5 なら配った後に読む）と、作れなかった周期の扱い。**v1.62（2026-12-22 に作った。12/25 に E3・E4 で入れる）84 日の表と、Colab の森を登録する道**（計画 `docs/261219_PLAN_memory.md` の E3・E4、開発プランの D-54）：§7.5 に 84 日の表（`profiles/date=D/long.parquet`。列・並び・書き方は `profile.parquet` と同じ、日次から転がす、**日次をあとから置いたら最新の版を日次から足し直す**、35 日で消す）と `job_runs` の `build_long_profiles`・`prune_long_profiles`。§4.14 に v5 の足した列の単調制約（版の決まりで付けない。森の成果物の `params.added_monotone`）と、Colab の森に添える登録の本文（`registration.json`）・測り直しの照らし（`--verify`）。**v1.61（2026-12-23 に作った。W16 の 12/24 に入れる）森と B3 の鮮度の閾値を一時的に延ばす**（0070。W16 プランの W16-03、開発プランの D-55・D-57）：§4.14 の `forest_stale_days` を 42 → 63 日（表彰式の後に決める）、`model_stale_days` を 9 → 17 日（2027-01-13 に 9 日へ戻す）。検査の関数は変えない。**v1.60（2026-12-19 に作った。W16 の 12/23 に入れる）早すぎる日次の回を `skipped` で閉じる**（W16 プランの W16-02、W15 プランの所見 259）：§4 の `job_runs.status` の `skipped` の使い道に、`build_features`・`evaluate_daily` の `detail.reason = lookahead_not_ready`（`ready_at` 付き）。移行は要らない。**v1.59（2026-12-21 に作った。PR #264 で入れる）特徴量 v5 の列**（計画 `docs/261219_PLAN_memory.md` の E2、開発プランの D-54）：§7.4 に v5 の 14 列（**学習サンプルには持たない**。森が行の上を歩く所で、日次の表から作って後ろに足す）、§7.5 に日次の表を v5 の列の源として読むこと、§4.14 に `feature_set` の `v5`（測るだけの `v5-fl`・`v5-lg` は登録しない。v4 でない森は E5 まで配らない）。84 日の表のパスは E4 で足す。**v1.58（2026-12-16 に作った。W15 の 12/17 に入れる）月曜の当てはめ直しを起こす仕事**（0069。D-52、W15-06）：`job_runs` の行に `dispatch_weekly_refit`、`monitored_jobs` に 1 行（7 日・8 日）。`weekly_refit` の既定の最終学習日を直近の日曜に（所見 258）。**v1.57（2026-12-14 に作った。W15 の 12/15 に入れる）森の鮮度の閾値を既定の 42 日に戻した**（0068。次の森を 12/14 に昇格したため）：§5 の警報の表の `forest_stale` の行。初めて鳴るのは 2027-01-16 00:00。**v1.56（2026-12-05 に作った。W14 の 12/9 に入れる）森の鮮度の閾値を一時的に 77 日にした**（0067。W14 で次の森を 12/14 の朝に昇格するため）：§5 の警報の表の `forest_stale` の行。初めて鳴るのは 12/21 00:00。**v1.55（2026-11-27 に作った。W14 の 12/8 に入れる）森の学習日が続かないことがある**（W13 の PR F、開発プランの D-49。本番の当てはめは W14 から）：§4.14 の `model_versions.train_days` の注記、森の `metrics` に `extra_days`、合成器の `metrics.components.*.train_days` を最初と最後から全部の日に。**v1.54（2026-11-28 に作った。W13 の 12/4 に入れる）森の鮮度の閾値を一時的に 70 日にした**（0066。W13 で次の森に入れ替えなかったため）：§5 の警報の表の `forest_stale` の行。初めて鳴るのは 12/14 00:00。**v1.53（2026-11-27）日次の枠を起こす仕事を足した**（W13 の PR D、開発プランの D-50。0065）：`job_runs` の `dispatch_daily`（`detail.dispatched`・`action`・`reason`・`state`）と、`monitored_jobs` の行。**v1.52（2026-11-22）天気の取り込みと参照の時刻を 1 分ずらした**（W12 の PR M、W12 プランの W12-05・W11 プランの所見 246。本番は 2026-11-26 から）：§4.12 の `detail.reference_cache` が `miss` になる時刻（05:04 JST）、§4.13 の `weather_hourly` の取り込みの時刻（毎時 :29。ここは :25 のまま古かった）、§4.15 の `build_reference` の時刻。0064 で `monitored_jobs.note` の時刻も合わせた。**v1.51（2026-11-22）天気の取り直しの回を足した**（W12 の PR T、W12 プランの W12-04・W11 プランの所見 247。本番は 2026-11-25 から）：§4 の `job_runs` の行（`archive_weather` の `detail.run_kind`＝`scheduled`・`catch_up`、取り直しの回で保存済みだったときの `skipped`、分割の失敗の原因のコード）、§8.2 の入手時刻の注意（取り直した時間は `hour_epoch + 48 分`ごろ）。0063 で `monitored_jobs` の説明と通知の文を直した。**v1.50（2026-11-20）森の鮮度の閾値を一時的に 63 日にした**（0062。W11 で新しい森を昇格しなかったため、W11 プランの所見 248）：§5 の警報の表の `forest_stale` の行。初めて鳴るのは 12/07 00:00。**v1.49（2026-11-14）推論の記録に、Supabase の失敗の段と取り直しを残すようにした**（W11 の PR S、W11 プランの所見 245。本番は 2026-11-19 から）：§4.12 の `error`・`detail.profile_reason`・`detail.shadow.status` は、`SupabaseError` のとき段・例外の名前・状態を括弧に入れる（例 `SupabaseError(storage/ReadTimeout)`。本文は入れない）。`detail.supabase_retries`（取り直した読み込み。取り直した周期だけ）を足した。読むだけの要求（GET）は、通信の例外と 5xx のときに 1 度だけ取り直す。**v1.48（2026-11-14）推論の位相を直した**（W11 の PR P、開発プランの D-48、W10 プランの所見 244。本番は 2026-11-17 から）：§4.11 の `station_forecasts` の稼働の行（**ドコモの推論を `2-59/5`**。HELLO の周期が終わってから起動する）、§4.12 の `detail.reference_cache` が `miss` になる時刻と §4.15 の `build_reference`（**05:03 JST**）。Parquet 化は毎時 9 分になった（表と列は変わらない）。**v1.47（2026-11-12）森の鮮度の閾値を一時的に 49 日にした**（migration 0060、W10 プランの所見 244）：§4.14 の警報の表の `forest_stale` の行。森の入れ替えを W11 に回したため、`app_config` の `forest_stale_days` を 42 → 49 日（初めて鳴るのは 11/16 → 11/23）。W11 の昇格の後に 42 日へ戻す。**v1.46（2026-11-11）ふだんの傾向を足した**（W9 の PR B、migration 0059、開発プランの D-47）：§4.18 に `station_trend`（1 ポート 1 行、72 個 ＝ 曜日種別 sat・sun_holiday・weekday × 0〜23 時の 3 本。出せない時間は NULL）、§5.6 に `v1_station_trend` と `/v1` の組み方（今日から 7 日 × 24 時間、祝日は `sun_holiday`、7 日より古い版は出さない）、§5.7 に `v1_holidays`、§6 に `upsert_station_trend`（古い版で上書きしない）。**v1.45（2026-11-07）門の表を水平単位で組むようにした**（W10 の PR A、開発プランの D-33）：`rule.unit` が `horizon` の表は、行のあった水平の 6 つのバケツのセルをすべて載せる。行き先と理由は水平の判定、数字はセルのもの（行の無いセルは `n` が 0）。**門を越えた水平でも LightGBM が B3 より悪いセルは `below`・B3**。書式（`format_version` 1）と読み方は変えない。`metrics.gates` に `exceptions`、`decision` は配る単位の門。**v1.44（2026-11-03）基準の観測の意味を直した**（W9 の PR E、開発プランの D-48）：§4.11・§4.12・§5.1 の `base_observed_at` は「格子の時刻までに取り込んだ最新の観測」（以前は実行時の `feed_state.last_observed_at`）。HELLO の推論は `0-59/5`、参照スナップショットは 05:02 JST。**v1.43（2026-10-31）`profile.parquet` の掃除は、在ると確かめた日だけ**（W8 の PR H）：新しい日から確かめ、無い日が 3 日続いたら打ち切る（10/28 の定時の初回が何も消さなかった。W8 プランの所見 235）。`prune_profiles` の記録の `due` を `found`（まだ在った日）と `checked`（確かめた日の数）に替えた。**v1.42（2026-10-27）森の鮮度と shadow の失敗の見張り**（W8 の PR F、0058）：§4.14 に `forest_stale`（配信中の合成器の森の最終学習日が `forest_stale_days` 42 日以上前）と `shadow_failing:<系統>`（配った直近 `shadow_fail_cycles` 3 周期で今の shadow が 1 度も予測ログまで届かない）。`model_stale_days` を 8 日から 9 日に（月曜の回の形に合わせた。所見 234）。**v1.41（2026-10-27）保持**（W8 の PR D）：`job_runs` は見張りの `ok` だけを 30 日で消す（0057）、`profile.parquet` は 35 日で消す（`build_profiles --prune`。`daily` は消さない）。**v1.40（2026-10-20）`/v1` のポートに `capacity_unbounded` を足した**（W7 プランの PR C、W7-05）。§5.1 に意味と判定の場所（`isCapacityUnbounded`。宣言の容量・空き枠・推定容量のどれかが 1000 以上）と、iOS の出し方（現在値の規則が先・容量の欄に理由）。**v1.39（2026-10-19）失敗の理由の形を書いた**（W7 プランの PR B、W7-04）。§4.7 の `feed_fetch_log` の行に、`error` が `<工程>: <理由>` で、DB の失敗は `<code>: <message>` になること。`job_runs.detail.error` も同じ作り。**v1.38（2026-10-17）閉じられなかった `job_runs` の扱いと、天気の取り直しを足した**（W7 プランの PR A、migration 0056）。§4.7 の `job_runs.status` の段落に `job_stuck_s`・`check_jobs_stuck`・`never_finished`、§8.6 に「取り直しは同じ回の中だけ」と記録の 3 欄。**v1.37（2026-10-04）合成器を足した（W6 の PR H、migration 0055、D-33）。**§4.14 に `kind = composite`、成果物 `composite/{version}.json.gz`（**3 つの部品のファイルをバイト列のまま SHA-256 つきで入れる**・削ったセル・読み手が止めるもの・予測と確度の規則）と `metrics`（部品・セルの数・**境目の差**）、§4.12 に `detail.composite`（`route`・`forest_rows`）。**LightGBM 単体の確度も W6-11 の規則**（目標セルの `prof_n_days` が配る側の下限以上）になった。**v1.36（2026-10-03）§4.12 に特徴量づくりの段ごとの所要を足した（W6 の PR G、W6-20）。**`reference_ms`・`reference_cache`・`observations_ms`・`build_ms`（どれも `features_ms` の内訳）。推論は**組み立てた参照を日付で持って使い回す**ので、`reference_cache` は `hit` がふつうで、インスタンスが替わった最初の周期と 05:00 JST に前日の版が置かれた次の周期だけが `miss` になる。**同じ日付の版を手で置き直したら、インスタンスが替わるまで前の中身を使う**。**v1.35（2026-09-29）§7.5 の配る側の下限を、9/28 に決めた値（土日祝 4 日）に直した**（W6 の PR A、D-37）。「決まるまでは土日祝を配らない」は 9/29 の当てはめ直し #1 で終わった。あわせて **§4.12 の `rss_mb` の説明を直した**（Observability の Memory Usage は成果物を開く数秒の山を拾わないので、山はこの欄で見る。W6 プランの所見 209。10/1 に本番で読んだ差と、10/2 にほかの仕事の山も入ると分かったことも足した）。**v1.34（2026-09-27）LightGBM v1 の当てはめが入った（W6 の PR F）。**§4.14 に**門の表**（`lightgbm/{version}.gates.json.gz`。セルごとに LightGBM と B3 のどちらを配るか。**組になる森の SHA-256 を持ち、読む側は森と突き合わせてから使う**）、**v1 の `metrics` の欄**（候補・門の相手の日・門・配る形・ECE・意思決定の指標・データの SHA-256）、版の名前（`lgbm-v1-<印>-<日付>`）を書いた。置く順は森 → 門の表で、どちらも置く直前に登録簿を引く。**v1.33（2026-09-27）shadow の経路が入った（W6 の PR E）。**§4.12 に `detail.shadow` の形、§4.14 に `retire_model_version()`（0054）を書いた。**v1.32（2026-09-27）`job_runs.status` に `skipped` が加わった（migration 0053、開発プランの D-38）。**§4.7 に値と、監視での数え方を書いた。**v1.31（2026-09-27）推論がプロファイルを読むようになった（W6 の PR D、J2）。** §4.12 に `inference_log.detail` の 6 つの欄（`profile_date`・`profile_bytes`・`profile_load_ms`・`profile_reason`・`model_load_ms`・`rss_mb`）を書いた。§7.5 に、**配信は前日の版の要る行群だけを Range 要求で読む**こと（前の並びの版は末尾だけ読んで止める）を足した。**v1.30（2026-09-27）§5.5 に「辺は格子の数で比べる」を足した（W6 の PR I、W6 プランの所見 205）。** 丸めた後の辺を度のまま比べていたので、端数が乗って**ちょうど 8 格子の矩形がセルに落ちていた**（経度 139 度台の 56%）。いまは 8 格子まではポート、9 格子からセル。**iOS は丸めた後の長辺が 8 格子を超える矩形を要求しない**（W6 の契約 41）。**v1.29（2026-09-27）`profile.parquet` のファイルの形と作る時刻を書いた（W6 の PR C、W5 の契約 28）。** §7.5 に、**並び（`dow_type, slot15, system_id, station_id`）と 1 行群 ＝ 1 つの `(dow_type, slot15)`**、**統計は行群の鍵の 2 列だけ・`station_id` は差分で書く**こと（既定の書き方では配信の 1 周期が 2 MB を超えた。W6 プランの所見 204）、**00:40 JST の回**と `--skip-if-exists`、**00:40 の後に前日の毎時 Parquet を埋め戻したら `profile` を手で作り直す**ことを書いた。読み手は並びにも書き方にも依存しないので、前の並びの版もそのまま読める。**v1.28（2026-09-25）ベースラインの成果物に B2 の下限の形を足した（W6 の PR A、D-37）。** §4.14 に 3 欄（`b2_serve_days`・`b2_fit_offset_days`・`b2_max_days`）を書いた。**書式の版は上げない**——配信が読むのは使えるセルと率だけで、下限は記録である。**`b2_min_days` は整数のまま残す**（配る曜日種別のうち最も低い下限）ので、PR B の読み手もそのまま読める。§7.5 に、**配る側の下限が曜日種別ごとになった**こと（土日祝は 9/28 に決めるまで配らない）と、`build_profiles` の要約の `min_days` が `serve_days` になったことを書いた。** **v1.27（2026-09-25）ベースラインの成果物を `format_version = 2` にした（W6 の PR B、D-34）。** §4.14 に版 2 の 2 欄（`b2_usable_bits`・`b2_rate_micro_u32`）と、読み手が止めるものを書いた。**読み出す値は版 1 とビットまで同じ**で、読み手は版 1 も読む（契約 30）。実測で **20.2 → 2.26 MB、開く山 1.23 → 0.35 GB**。あわせて、**配信中（active・shadow）の版と同じ名前では成果物を置かない**ことを §4.14 と §7 に書いた（W6-19、契約 38）。** **v1.26（2026-09-24）`features/` の 2026-09-07〜09-23 を v4 で作り直した（W5 の PR J1、同日 14:05〜14:16 JST）。** **全日が一様抽出（重み 100・`stratum` は `uniform`）になり、層化の日は無くなった**（§7.4 の注記を直した）。17 日すべてで、前からある列が作り直す前の版（一様の日）または一様で作った版（層化だった日）と完全に一致した。`features/` は 484 → 280 MB。** **v1.25（2026-09-24）学習サンプルを v4 にした（W5 の PR J1）。** §7.4 に**ポートプロファイルの 7 列**（`prof_p_bike` / `prof_p_dock` / `prof_mean_bikes` / `prof_std_bikes` / `prof_rentals_per_hour` / `prof_returns_per_hour` / `prof_n_days`）を足した（**列は 69 → 76、特徴量は 61 → 68、配信は 65 → 72**）。**どれも目標時刻のセル `(ポート, 目標の曜日種別, 目標の 15 分枠)` を前日の版のプロファイル（§7.5）から引き**、B2 と同じ表・同じ規則である。**セルが無ければ 6 列は NULL、`prof_n_days` は 0**（NULL にしない）。流量の 2 列は**時間ではなく枠**で引く（60 分の窓の和を `n` で割るので値は 1 時間あたり）。**推論は J2 までプロファイルを読まない**ので、配信の表では 6 列が NULL・日数が 0 になる。**v3 と混ぜて学習しない**——2026-09-07 以降を v4 で作り直す。** **v1.24（2026-09-13）低ズームの格子集約を足した（W5 の PR E、migration 0049）。** §5.5 に**辺で決まる 2 通りの答え**（`aggregation`）、§6 に `v1_station_cells`。**代表値は平均ではなく最大**で、**台数は観測のあるポートだけ**を足す。あわせて §4.14 に**成果物の鮮度の見張り**（`check_model_freshness`、0048、W5 の PR M）を書いた——**版を上げ忘れていたぶん**をここで回収する。**v1.23（2026-09-11）公開ビューを 1 枚足した（W4 の PR G、migration 0039）。§5 に **`v1_station_neighbors`**（500 m 以内のポートの組。`/v1/trip-check` の代替候補）。**絞り込みはビューに焼き付けない**——`distance_m <= 400` も `same_system` も「今日の `/v1/trip-check` の都合」であって近傍という事実の性質ではないので、絞るのは問い合わせ側。あわせて **`v1_stations_current` の `lat` / `lon` は NULL になりうる**ことを明記した：bbox で引けば範囲比較で外れるが、**ID で引くと出てくる**（本番に 10 件、うち 1 件は予測も持つ。W4 プラン §12 の 129）。** **v1.22（2026-09-10）モデルの成果物の書式を変えた（W4 の PR E′）。§4.14 の「モデルの成果物」を書き直し、**LightGBM は `format_version = 2`**——`Booster.model_to_string()`ではなく**木の構造そのもの**（節ごとの特徴量・閾値・左右・既定の向き・欠損の扱い・葉の値、カテゴリのビット集合）を持ち、配信側は `lightgbm` を読み込まずに numpy で歩く。**理由は大きさではなく、Vercel の Python ランタイムで `import lightgbm` が `OSError` になるから**（`libgomp.so.1` が無い。W4 プラン §12 の 126）。**v1 の成果物は読まずに例外にする。**実測：成果物は 5.3 → **3.1 MB**（節 75,900 × 2 ターゲット）。** **v1.21（2026-09-10）モデルの登録簿を追加した（W4 の PR E、migration 0038）。§4.14 に **`model_versions`**。**「いま何を配っているか」の正が DB になった**（環境変数 `BASELINE_MODEL_VERSION` は使わない）。`active` は同時に 1 つだけで、**昇格の関数には誰にも grant していない**（PostgREST 越しには 403）。**`feature_set` の照合は種類で違う**：LightGBM は 62 列すべてを読むので不一致なら配らず、ベースラインは読む 6 列が v0 から v3 まで変わっていないので配る（W4-17）。** **v1.20（2026-09-10）天気を実装した（W4 の PR D、migration 0037）。§4.13 に **`weather_hourly`**（1 行 = 1 発行 × 1 格子、時間帯は配列）を追加。§7.4 の `feature_set` を **v3** にし、**天気の 4 列**（`precip_mm_now` / `precip_mm_target` / `temp_c` / `wind_kmh`）を足した（**列は 65 → 69**、特徴量は 57 → 61）。§8.4 に「**要求した格子と返ってくる格子が 2 件だけ食い違う**」（ポート 4 件が恒久的に NULL）、§8.5 を「まだ決まっていないこと」から「**変数ごとに『その時刻が何を指すか』が違う**」に書き換えた（降水量は直前 1 時間の合計、気温と風速は瞬時値、風速の単位は **km/h**）。**アーカイブ開始前（2026-09-07 15:17 UTC）は天気列を NULL のままにする**（バックフィルはしない）。** **v1.19（2026-09-10）§7.4 の `feature_set` を v2 にした。**`minutes_since_last_change` に上限（180 分）を入れた**（W4 プラン §4 の W4-10）。この列だけが読み込んだ窓の長さで値が変わり、**25 時間読む学習と 3 時間読む推論で必ず食い違っていた**。上限を決めて、どちらも同じ値を出せるようにした。あわせて**推論も同じ 57 列を作る**ようになり（W4 の PR C）、学習の 1 点との一致をゴールデンで固定している。**v1 と v2 を混ぜて学習しない。** 配信中のベースライン（B0〜B3）はこの列を使っていないので、いま出ている予測は変わらない。** **v1.18（2026-09-09）§5.1 の `capacity` を「**固定のラック数だけ**」に変えた（0035）。動的な系統（ドコモ）は NULL を返す。日次同期の瞬間の `bikes + docks` が凍結された値をそのまま渡していたため、**628 ポート（10.8%）で「容量 5・借りられる 12」という矛盾**が画面に出ていた（W4 プラン §12 の 115）。**基底テーブルの値は消していない**（学習側はそちらを読む）。** **v1.17（2026-09-09）§5.1 に `forecast_generated_at` を足した（0034）。**予測の時刻は 2 つあり、役目が違う**：`base_observed_at` は鮮度の判定（どの観測に基づくか）、`generated_at` は**水平の起点**（`p_*_x1000[i]` は「これ ＋ `horizons_min[i]` 分後」）。取り違えると、利用者の到着より早い時刻の確率を返す（W4 プラン §12 の 114）。** **v1.16（2026-09-09）§5 に予測の列を足した（0033）。`v1_stations_current` は `station_forecasts` を `left join` し、**予測が無いポートも行を返して 6 列を NULL にする**。**鮮度はビューで切らない**（`FORECAST_STALE_AFTER_S` は TypeScript が正）。`v1_feeds` は `inference_log` の**最新の `ok`** から「いま配信している版」を返す。実測で予測の付くポートは **99.15% / 99.59%**。pgTAP は 26 → 38 項目で、列の一覧も `columns_are` で固定した。** **v1.15（2026-09-09）§4.12 に「閉じられなかった `running` を日次の保守が `failed` にする」（0032）を書いた。`error = 'never_finished'` で「失敗した」と区別する。** **v1.14（2026-09-09）§4.12 に `inference_log` の保持（**90 日、`ok` のみ**。0031）と `detail.cpu_ms`（列にせず `detail` に入れる。W3 プラン §14.7）を書いた。** **v1.13（2026-09-09）§4.12 に `inference_log.detail`（0030）を足した。**成果物に無かったポートの数（`unknown_ports`）が 5 分毎に出る**ようになり、再学習の間隔が長すぎることに気づけるようになった（W3 プラン §12 の 110）。列に在るものは `detail` に入れない。** **v1.12（2026-09-09）§7.4 の `feature_set` を v1 にした。参照データを日次スナップショット（`reference/date=YYYY-MM-DD/`）から読むようになり、`capacity` は**前日までの 7 日の `max(bikes + docks)`**、近傍と静的属性は**前日の版**で固定される。**v0 と v1 を混ぜて学習しない**（W3 プラン §14.3・§14.6）。** **v1.11（2026-09-09）§4.11 にドコモの推論を足した（`1-59/5`。HELLO の `4-59/5` と 3 分ずらす）。行数の実測は HELLO のみのもので、両系で約 20,400 行・10 MB の見込み。** **v1.10（2026-09-09）§4.11 を本番稼働の実測に更新した。5 分毎に更新されるのは「全件」ではなく、貸出可・返却可の両方が立つポートだけ（HELLO で 96.7%）で、止まったポートの古い行が残る。読む側は `generated_at` の鮮度で切ること（W3 プラン §12 の 109）。** **v1.9（2026-09-08）§4.7 に `job_runs` の所要の読み方を足した。`finished_at` を `clock_timestamp()` に直した（0028）ので、`started_at`（トランザクション開始）との差が所要になる。0028 より前の行は pg_cron の 7 系統がすべて 0 秒で、前後を比べてはいけない（W3 プラン §12 の 94）。** **v1.8（2026-09-08）予測テーブル（§4.11）と推論の記録（§4.12）を追加。** **v1.7（2026-09-08）学習サンプル（`features/`）のパスと 65 列の契約を追加（§7.4）。読む側の規則に「ファイル自身の列を確かめる」を足した（§7.3）。** **v1.6（2026-09-08）行政区画コードと近傍リストを追加（§4.9・§4.10・§4.2）。** **v1.5（2026-09-08）暦（§7.5）と天気ファイルの入手時刻（§7.6）を追加。** **v1.4（2026-09-08）Parquet に `fetched_at` を足し、全期間を畳み直した（§7.3）。読む側は必ず明示スキーマを渡す規約を書いた。** **v1.3（2026-09-08）`OPEN_METEO_FORECAST_DAYS` を 2 → 3 に広げた（§7.2・§8.1・§8.2）。2 モデルの食い違いが緯度で決まることを 371,280 値で測り直した（§8.3）。** v1.2（2026-09-08）W2 完了時点の点検を反映（`job_runs` の保持規則の記述を訂正、天気ファイルの入手時刻、`fetched_at` の代用）。v1.1（2026-09-08）EDA #1 の結果を反映（実在しないポート `5753`、名前での除外が危険なこと）。v1.0（2026-09-08）初版。W2 の PR F。

---

## 1. どこから読むか

| 用途 | 読む先 | 形 | 保持 |
|---|---|---|---|
| **学習** | Storage `gbfs-parquet` | 長形式 Parquet（1 行 = 1 ポート 1 観測） | 無期限 |
| **推論（オンライン）** | Postgres `status_snapshots` / `station_status_latest` | 配列（1 行 = 1 フィード更新） | **60 日** |
| **配信** | Postgres のビュー `v1_stations_current` / `v1_feeds` | 1 行 = 1 ポート | — |
| **原典・作り直し** | Storage `gbfs-raw` | GBFS の生 JSON（gzip） | 無期限 |
| **天気** | Storage `weather-raw` | Open-Meteo の応答そのまま（gzip） | 無期限 |
| **配った予測** | Storage `forecast-log` | Parquet（1 行 = 1 ポート、確率は配列） | **12 か月** |

**一次ソースは生 JSON である。** Postgres の配列も Parquet も、そこから作り直せる派生物にすぎない（開発プラン D-03）。逆に言うと、**生 JSON に無いものはどこにも無い。**

**Postgres は 60 日で消える。** `status_snapshots` は月次パーティションで、保守ジョブが保持期間の外に出た月を落とす。9 月分は **2026-11-30** 以降に消える。それより古い期間を学習で使うときは Parquet か生 JSON を読む。

---

## 2. 読む前に必ず知っておく 9 つの約束

**この節を飛ばすと、静かに間違った特徴量ができる。**

### (1) 時刻は 3 種類あり、混同すると意味が変わる

| 列 | 意味 | 使いどころ |
|---|---|---|
| `observed_at` | **フィードの `last_updated`**。事業者が値を確定した時刻 | 時系列の軸。学習の `t` はこれで並べる |
| `fetched_at` | **当方が取得を完了した時刻** | 取得の健全性を見るとき。`fetched_at − observed_at` が公開遅延 |
| `last_changed_at` | **値が最後に「変わった」時刻**（`station_status_latest` のみ） | 「いつから同じ値か」を知りたいとき。**「最後に観測した時刻」ではない** |

すべて `timestamptz`（Postgres は UTC で保存）。**唯一の例外が天気の `hourly.time` で、これは JST のナイーブ文字列**（§8）。

### (2) 配列は `arr[idx + 1]` で引く

`status_snapshots` の 4 本の配列は `stations.idx` の順に並ぶ。Postgres の配列は 1 起点なので、`idx` のポートの値は `arr[idx + 1]` にある。`idx` はシステム内で**一意・不変・0 起点・密**。

### (3) `-1` は「観測されなかった」。0 ではない

登録済みのポートがそのフィードに現れなかったときの値。**`0`（本当に 0 台）と必ず区別する。**

### (4) `idx >= array_length` は「その時点でまだ台帳に無い」

配列の外側は「未登録」を意味する。**ゼロ埋め禁止。** 0 と読むと、新しいポートが登録される前の期間ずっと「空のポート」として学習される。台帳は 1 日に **HELLO +87 / ドコモ +10**（2026-09-07 の実測）増えており、60 日では無視できない。

### (5) 配列長は時系列で単調に増えるとは限らない

生 JSON から再構築した行の配列長は、**観測時点ではなく再構築した時点の台帳**で決まる。実測で「最も古い行が最も長い配列を持つ」逆転が起きている。判定は必ず**その行の `array_length`** に対して行い、「古い＝短い」を前提にしない。

### (6) 負の台数・返却枠は 0 に丸めてある

HELLO は定員超過のポートで `num_docks_available` に `-1` を返す（1 スナップショットあたり中央値 10 件）。`-1` は欠損専用の値なので、**取り込み時に 0 へ丸めている**。意味の上でも正しい（定員を超えて停まっているポートに返す枠は無い）。**原文が要るなら生 JSON を読む。**

### (7) 値の違う重複 `station_id` は先頭を残して捨てている

ドコモで累計 5 件。捨てたほうは生 JSON にだけ残る。

### (8) 「現在の値」の列を過去のサンプルに使わない

`stations.is_active`、`stations.last_seen_at`、`station_attributes` の現在有効な行は、いずれも**いま**の状態である。過去の時点の判定に使うと**生存者バイアス**が入る（§10.1）。

### (9) `flags` は実質 1 ビットしか持っていない

**蓄積している全期間**（2,329 スナップショット、2026-09-06〜09-08）で `flags` が取った値は **7 / 1 / −1 の 3 つだけ**。`3`（貸出可・返却不可）と `5`（返却可・貸出不可）は**一度も現れていない**。つまり `is_renting` と `is_returning` は常に一致し、`is_installed` は常に真である。

| `flags` | 意味 | HELLO | ドコモ |
|---|---|---|---|
| `7` | 設置・貸出可・返却可 | 97.445% | 99.401% |
| `1` | 設置のみ（**貸出も返却も不可**） | 2.553% | 0.410% |
| `−1` | 観測されなかった | 0.002% | 0.189% |

（2026-09-07 の 1 日、全ポート × 全スナップショットを展開して算出）

**含意**：「借りられるか」と「返せるか」の違いは `flags` からは出てこない。**台数（`bikes` / `docks`）だけが両者を分ける。** `flags` は「運用停止か否か」の 1 ビットとして扱う。

**ただし観測期間は 2 日である。** 事業者が「貸出のみ停止」を使う運用をしていないとまでは言い切れない。**`3` / `5` を受け取っても壊れないローダーを書き**、期間が伸びたら測り直す。

---

## 3. 一次ソース：GBFS の生フィード

ODPT の GBFS v2.3。収集しているのは 2 フィードだけで、いずれも `ttl: 60` / `version: "2.3"` を返す。

| フィード | 周期 | 収集 | 保存先 |
|---|---|---|---|
| `station_status.json` | HELLO 300 秒 / ドコモ 81 秒 | **毎分**（Vercel Cron） | `gbfs-raw` ＋ `status_snapshots` |
| `station_information.json` | 日次で十分 | **1 日 1 回**（04:00 JST） | `gbfs-raw` ＋ `station_attributes` |

**収集していない GBFS フィード**：`system_information` / `vehicle_types` / `system_regions` / `system_pricing_plans` など。ドコモの `region_id` に対応する地域名は `system_regions.json` にあるが、**いまは取っていないので数値 ID しか無い**（§12）。

### 3.1 `station_status` に実在するフィールド

| フィールド | HELLO | ドコモ | 型 | 備考 |
|---|---|---|---|---|
| `station_id` | ○ | ○ | string | |
| `num_bikes_available` | ○ | ○ | int | → `bikes` |
| `num_docks_available` | ○ | ○ | int | → `docks`。**HELLO は負値あり**（0 に丸める） |
| `is_installed` | ○ | ○ | bool | **全件 true**（実測。2 スナップショットで 14,835 / 14,921 件すべて） |
| `is_renting` | ○ | ○ | bool | → `flags` の bit 2 |
| `is_returning` | ○ | ○ | bool | → `flags` の bit 4 |
| `last_reported` | ○ | ○ | int（epoch 秒） | → `reported_age_s`。**ドコモは全件 `last_updated` と同値** |
| `vehicle_types_available` | ○ | — | list | **下記** |
| `vehicle_docks_available` | ○ | — | list | **下記** |

**`vehicle_types_available` / `vehicle_docks_available` は、いまのところ完全に冗長である。**

```json
"vehicle_types_available": [{"count": 8, "vehicle_type_id": "2"}]
"vehicle_docks_available": [{"count": 0, "vehicle_type_ids": ["2"]}]
```

実測（最古 2026-09-06 と最新 2026-09-08 の 2 スナップショット、計 29,756 ポート）で、

- 要素数は**常に 1**、`vehicle_type_id` は**常に `"2"`**
- `count` の合計は `num_bikes_available` / `num_docks_available` と**全件一致**（不一致 0 件）

したがって **`bikes` / `docks` 以上の情報を持たない。生 JSON を読み直す価値は現時点では無い。** 事業者が車種を増やしたら（電動と非電動を分けるなど）意味を持つので、W4 以降に再確認する。**検査したのは 2 スナップショットだけ**なので、使う前にもう一度確かめる。`vehicle_type_id: "2"` が何を指すかは `vehicle_types.json` にあるが未収集。

### 3.2 `station_information` に実在するフィールド

出現率は現在有効な属性行に対する割合（HELLO 14,922 / ドコモ 5,820）。

| フィールド | HELLO | ドコモ | 型 | 特徴量としての価値 |
|---|---|---|---|---|
| `station_id` / `name` / `lat` / `lon` | 100% | 100% | string / string / number / number | 座標は地理特徴の素 |
| `vehicle_capacity` | 100% | — | **string**（`"5"` のような数字文字列） | HELLO の実容量。`capacity` 列に数値化して入れてある |
| `capacity` | — | 100% | number | **固定ラック数ではない。§4.3 を必ず読む** |
| `is_charging_station` | 100% | — | bool | **使える**。true は 271 / 14,922（**1.8%**） |
| `region_id` | — | 100% | string | **使える**。1〜15+ のエリア ID。最大の `1` に 2,989 / 5,820（51%）が属する |
| `address` | 100% | — | string | ドコモに無いので両システム共通の特徴にはできない |
| `contact_phone` | 100% | — | string | 使わない |
| `rental_uris` | 100% | — | object（`ios` / `android` / `web`） | 事業者アプリへのディープリンク。**UI 用**であって特徴量ではない |
| `parking_type` | 100% | — | string | **分散ゼロ。全件 `street_parking`。特徴量にならない** |
| `parking_hoop` | 100% | — | bool | **分散ゼロ。全件 `false`。特徴量にならない** |

> 開発プラン §6.7 は `parking_type` / `parking_hoop` を「ラックの形式は返却可否の挙動に効く可能性があり、W4 で効果を見る」としていたが、**実測で両方とも定数だったので見る必要は無い。**

### 3.3 フィードの周期と遅れ（実測）

| 項目 | HELLO | ドコモ | 学習への含意 |
|---|---|---|---|
| 更新周期 | 300 秒（p95 302・最大 305） | 81 秒（p95 83・最大 186） | **HELLO は水平 5 分がラベルの分解能の限界** |
| 公開遅延 `fetched_at − observed_at` | 中央値 67 秒・最大 226 秒 | 中央値 31 秒・最大 77 秒 | 除外規則の「10 分」には十分な余裕 |
| `reported_age_s` | 中央値 21 秒・p95 39 秒 | **恒常的に 0** | ドコモの 0 は「常に新鮮」ではなく**「情報が無い」**。0 と欠損を区別する |

---

## 4. Postgres のテーブル

**書き手を列ごとに固定してある。** 「誰が書くか」を混ぜないことで、「Storage には残ったが DB に入らなかった」という静かな取りこぼしを構造的に防いでいる。表の「書き手」列はその約束である。

### 4.1 `systems` — 事業者システム（2 行）

| 列 | 型 | 意味 |
|---|---|---|
| `system_id` | text PK | `hellocycling` / `docomo-cycle` |
| `display_name` / `operator_name` | text | 表示名・クレジット表記用。**`docomo-cycle` の `display_name` は、0071 から「NOLL（ドコモ・バイクシェア）」**（2026-11-24 にサービスの名前が変わったため。それまでは「ドコモ・バイクシェア」）。会社とデータの名前は前のままなので、`operator_name` と `system_id` は変えない。`packages/shared` の `SYSTEMS` と同じ値にする（`supabase/tests/0031_system_names.sql` が見る） |
| `gbfs_base_url` | text | **参照用。収集器は読まない**（URL の組み立ては `odpt-fetch.ts` だけ） |
| `expected_cadence_s` | int | 実測の更新周期。HELLO 300 / ドコモ 81 |
| `poll_interval_s` | int | こちらが取りに行く間隔。両方 60 |
| `lock_key` | smallint | アドバイザリロックの第 2 引数。`hashtext()` に依存しないため明示列にしてある |
| `is_active` | bool | 収集中か |
| `capacity_is_dynamic` | bool | `capacity` が動的値か。**ドコモ true / HELLO false** |

### 4.2 `stations` — ポート台帳（行は削除しない）

| 列 | 型 | 意味 | 書き手 |
|---|---|---|---|
| `system_id, station_id` | text | PK | |
| `idx` | int | **一意・不変・0 起点・密**。配列の位置 | `ingest_snapshot`（採番のみ） |
| `first_seen_at` | timestamptz | 台帳に載った時刻 | 同上 |
| `last_seen_at` | timestamptz | 直近 25 時間から計算 | 日次 `refresh_station_activity` |
| `is_active` | bool | 72 時間観測されなければ false | 同上 |
| `pref_code` / `muni_code` | smallint / int | 行政区画コード（JIS X 0401 / X 0402）。**住所から** `muni_codes` への前方一致で導く。ドコモは住所が無いので**両方 NULL** | 日次 `rebuild_geo`（§4.9） |

**`is_active` と `last_seen_at` は「いまの状態」である。** 過去のサンプルの判定に使ってはいけない（§10.1）。

### 4.3 `station_attributes` — 属性の履歴（SCD Type 2）

| 列 | 型 | 意味 |
|---|---|---|
| `system_id, station_id, valid_from` | | PK |
| `valid_to` | timestamptz | **現在有効な行は NULL**。値が変わると旧行を閉じて新行を足す |
| `name` / `lat` / `lon` | text / float8 | 属性 |
| `capacity` | smallint | **意味がシステムで違う。下記** |
| `geo_suspect` | bool | 日本の外接矩形（lat 20–46 / lon 122–154）の外 |
| `raw` | jsonb | **GBFS オブジェクト全体**。未知フィールドの保全先 |

**ある時点の属性を引くには `valid_from <= t and (valid_to is null or valid_to > t)`。** 現在有効な行だけを取るなら `valid_to is null`（部分ユニーク索引があるので 1 行に定まる）。

**`capacity` の意味はシステムで違う。**

| | HELLO | ドコモ |
|---|---|---|
| 出どころ | 非標準の `vehicle_capacity`（文字列）を数値化 | 標準の `capacity` |
| 意味 | **固定の定員** | **`bikes + docks` の動的値**（`capacity_is_dynamic = true`） |
| 使ってよいか | ○ | **✗（そのままでは使えない）** |

ドコモの `capacity` は日次同期の瞬間の値で凍結される（SCD2 の比較から外してあるため、変化しても新しい版を作らない）。同期の瞬間ですら `bikes + docks` と**完全一致するのは 49.7%** しかない（±1 で 72.8%、±3 で 86.7%、平均差 −0.26、範囲 −46〜+161。2026-09-08 04:00 JST 前後で実測）。`station_information` と `station_status` の生成時刻が数分ずれるためである。

→ **ドコモでは `capacity` を「ラック数」として使わない。`gap` も計算しない。** 容量が要るなら `max(bikes + docks)` を期間内で推定する（開発プラン §6.7）。

**`geo_suspect`**：実測 1 件。ドコモの `4826`「アートフォーラムあざみ野」の経度が `39.553764`（正しくは `139.553764`）。**時系列と予測は保持し、地図（`/v1/stations`）にだけ出さない。** 提供側が直したら値が変わる。

**版はほとんど増えない。** 実測で全 20,749 行のうち閉じた行は **7 行**だけ。動的な `capacity` を比較から外していなければ 2 分で 154 版増えていた。

### 4.4 `status_snapshots` — 配列スナップショット（1 フィード更新 = 1 行）

月次 RANGE パーティション（`observed_at`）＋ DEFAULT パーティション。**保持 60 日。**

| 列 | 型 | 意味 |
|---|---|---|
| `system_id, observed_at` | | PK。`observed_at` はフィードの `last_updated` |
| `fetched_at` | timestamptz | 取得を完了した時刻 |
| `n_stations` | int | **そのスナップショットに現れたポート数**。配列長とは違う |
| `is_anomalous` | bool | 出現ポート数が登録済みの 50% 未満だった（実測 0 件） |
| `bikes` / `docks` / `flags` / `reported_age_s` | smallint[] | `idx` 順。**欠損は −1** |
| `raw_path` | text | 生 gzip JSON への参照 |

- `flags` はビット和：`1 = is_installed` / `2 = is_renting` / `4 = is_returning`。**実際に現れるのは 7 / 1 / −1 だけ**（§2 の (9)）
- `reported_age_s` は `observed_at − last_reported`。負値は 0 に丸める（`−1` は欠損専用なので衝突させない）
- **`n_stations` ≠ `array_length`。** 前者は「今回現れた数」、後者は「取り込み時点の登録済み数」

### 4.5 `station_status_latest` — 最新状態（1 ポート 1 行）

**変化した行だけを更新する。** `fillfactor = 70`。

| 列 | 型 | 意味 |
|---|---|---|
| `bikes` / `docks` / `flags` | smallint | 最新値。**一度も観測されていないポートは −1**（実測 2 件） |
| `is_present` | bool | 最新スナップショットに現れたか。**消えても値は保持する** |
| `last_changed_at` | timestamptz | 上の 4 つのいずれかが**最後に変わった**時刻 |

**「フィード全体の鮮度」はここから取れない。** `last_changed_at` は値が変わった時刻なので、変化の無いポートでは古い。鮮度は `feed_state.last_observed_at` を見る。

### 4.6 `feed_state` — フィードの状態（1 システム 1 行）

**列ごとに書き手を固定してある。**

| 列 | 書き手 | 意味 |
|---|---|---|
| `last_fetch_at` | `begin_fetch` | 二重起動の抑止とウォッチドッグの判定 |
| `last_success_at` | `finish_fetch` | ODPT から正常な応答を得た最後の時刻 |
| `last_observed_at` | **`ingest_snapshot` だけ** | 取り込みに成功した最後の `observed_at`。**前進のみ**（後退しない） |
| `last_etag` | **`ingest_snapshot` だけ** | 条件付き要求に使う。取りこぼし防止の要 |
| `consecutive_errors` | `finish_fetch` | 連続失敗数 |

### 4.7 運用のログ（学習には使わないが、品質判定に要る）

| テーブル | 何が入るか | 学習での使い道 |
|---|---|---|
| `feed_fetch_log` | 取得 1 回 1 行。`result` は `inserted` / `duplicate` / `unchanged` / `skipped_recent` / `locked` / `error`。**URL とトークンは入らない**（`endpoint` は `token` / `public` のみ）。`error` は `<工程>: <理由>` で、**DB（PostgREST）の失敗の理由は `<code>: <message>`**（例 `ingest: begin_fetch: 57014: canceling statement due to statement timeout`。2026-10 の W7 の PR B より前は `[object Object]` だった）。`details`・`hint` は入れない（接続先と stack が入る） | 欠測区間の特定 |
| `job_runs` | ジョブ 1 回 1 行（`detail` は jsonb）。**`dispatch_daily`（0065、W13 の PR D。D-50）**：10:15・10:35 JST に、GitHub Actions の日次の枠が来ていなければ `workflow_dispatch` で起こす回。`detail` は `action`（`dispatched`・`none`・`skipped`）・`target_date`（昨日の JST）・`workflow`・`reason`（`all_done`・`already_dispatched`・`already_running`・`waiting_for_features`・`concurrent`）・`active_runs`（起こす前に数えた、GitHub で走っている回）・`state`（昨日の特徴量・プロファイル・傾向・日次評価がそろっていたか、今日起こしたもの）。**起こしたときだけ `dispatched` にワークフローの名前を書く**——同じ日に同じものを 2 度起こさない鍵。同時に呼ばれた回は `skipped`、起こせなかった回は `failed`（`detail.error`）。**`dispatch_weekly_refit`（0069、W15-06。D-52）**：月曜 10:45 JST に、その日曜の `weekly_refit` が済んでも落ちても走ってもいなければ `weekly-refit.yml` を起こす回（入力は `to_date`＝日曜・`trial`＝false）。`detail` は `action`・`target_date`（直近の日曜。今日を除く）・`reason`（`not_monday`・`already_done`・`already_failed`・`already_running`・`already_dispatched`・`concurrent`）・`active_runs`・`state`、起こしたときだけ `dispatched`（`weekly-refit.yml`）。見張りは 7 日・8 日。**`weekly_refit` の `detail.date` は最終学習日**で、既定（定時の回）は直近の日曜（今日を除く。所見 258。2026-12-17 から。それまでは昨日）。**0057 から、見張り（`watchdog_collect`・`monitor_feeds`）の `ok` だけを 30 日で消す**（`run_maintenance`、消した数は保守の記録の `job_runs_deleted`。W8 の PR D）。**`archive_weather`・失敗・`skipped`・ほかのジョブ（`monitor_jobs` を含む）は消さない**。**`archive_weather` は 2 つの回が書く**（0063、W12 の PR T。2026-11-25 から）：`detail.run_kind` が `scheduled`（毎時 17 分）と `catch_up`（47 分。その時間に 1 つも保存できなかったときだけ 7 分割すべてを取る）。取り直しの回で保存済みだったときは `skipped` で、`hour_epoch_s` の鍵を書かない（`checked_hour_epoch_s` に書く。`v_weather_files` に載せない）。分割の失敗（`detail.failures`）は `0: fetch/TypeError(ECONNRESET): fetch failed` の形で、括弧の中は原因のコード（英大文字・数字・`_` の 2〜40 文字のときだけ。2026-11-25 から）。1 日約 2,100 行増え、うち約 1,700 行がこの 2 つ（2026-10-26：48 MB・104,772 行） | 障害調査。**天気アーカイブが動いた証拠**もここにしか無い（だから `archive_weather` は消さない） |
| `daily_quality` | **JST の日付**ごと・システムごとの品質。`n_snapshots` / `n_expected` / `max_gap_s` / `n_anomalous` / `db_bytes_delta` | **学習期間の品質フィルタに使える** |
| `alert_state` | 通知の抑制状態 | 使わない |
| `app_config` | `collect_interval_s` などの運用設定 | 使わない |

**`daily_quality.quality_date` は JST の日付である**（Storage のパスと Parquet のパーティションは UTC）。突き合わせるときに 9 時間ずれる。

**`job_runs` の所要は `finished_at - started_at` で出す。** `started_at` はトランザクション開始（`now()`）、`finished_at` は実時刻（`clock_timestamp()`）。**0028 より前の行は、pg_cron から呼ぶ 7 系統がすべて 0 秒になっている**（`now()` 同士で、同じトランザクションでは動かなかった。W3 プラン §12 の 94）。**適用の前後を並べて比べてはいけない。** `trigger_backup_collect` の所要は例外で、`net.http_post` の投函までしか測れない（バックアップの実所要は `backup_collect:<system>` の行にある）。

**`job_runs.status` は `running` / `ok` / `failed` / `skipped`**（`skipped` は **0053 から**。W6 プランの所見 207）。`skipped` は「やることが無かった回」で、`evaluate_daily` の**予測ログが 2 システムとも無い日**と、**窓の毎時 Parquet がまだ畳まれていない時刻に走った `build_features`・`evaluate_daily`**（`detail.reason = lookahead_not_ready`、`detail.ready_at` は窓の最後の時間帯の終わり＋1 時間。**W16 の 12/23 から**。GitHub の定時が遅れて JST の日付をまたぐと「前日」がずれ、先読みの観測が欠けたまま作っていた。W15 プランの所見 259）が使う（`archive_weather` の取り直しの回も使う。v1.51）。**何も書かない**ので、前の完全な版はそのまま残り、日次の枠を起こす回（`dispatch_daily`）は `ok` だけを済みと読んでやり直す。**監視は `ok` だけを成功と数える**——`skipped` が続けば `check_jobs_missing` が 30 時間で鳴り、`check_jobs_failed` は `failed` だけを見る。**0053 より前に `skipped` の行は無い**（書こうとした回も無かった）。

**`running` のまま `job_stuck_s`（`app_config`、既定 3600 秒）を過ぎた行は、閉じられなかった記録として扱う**（**0056 から**。W7 プランの W7-02、W6 プランの所見 220・223）。`check_jobs_stuck()` がジョブ名ごとに 6 時間に 1 回知らせ（鍵は `job_stuck:<job_name>`）、日次の保守（`run_maintenance`）が `status = 'failed'`・`detail.error = 'never_finished'` で閉じる（**消さない**。要約の `job_runs_closed`）。閉じた行は `finished_at` を持つが `detail.hour_epoch_s` を持たないので、`v_weather_files` には載らない（§8.6）。0056 を当てた時点で残っていた 11 行（`archive_weather` 6・`evaluate_daily` 5）は、移行の中で 1 度閉じた。

---

### 4.8 `jp_holidays` — 祝日（内閣府 CSV そのもの）

```sql
create table public.jp_holidays (holiday_date date primary key, name text not null);
```

- 中身は**内閣府「国民の祝日について」CSV そのもの**。1,067 件・**1955-01-01 〜 2027-11-23**（実測 2026-09-08）
- `name` は「元日」などの祝日名と、振替休日・国民の休日を表す**「休日」**。名称で区別できる
- **年末年始（12/29〜1/3）とお盆（8/13〜16）は入っていない。** 暦の規則なので `packages/shared/src/calendar.ts` と `apps/ml/bikechance_ml/features/calendar.py` が持つ
- 入れ替えは `replace_jp_holidays(jsonb)` の 1 トランザクション。**100 行未満は受け付けない**（取得の失敗で表を空にしない）
- 取り込みは `scripts/import-holidays.ts`。**条件付き取得は効かない**ので中身の SHA-256 で差分を見る
- **公開ビュー `v1_holidays`（日付だけ）がある**（0059）。`/v1` がふだんの傾向の 7 日の曜日種別を決めるのに読む（§5.7）

**`day_type` は 7 値、`dow_type` は 3 値。**

| `day_type` | 優先 | 条件 | `dow_type` |
|---|---|---|---|
| `newyear` | 1 | 12/29〜1/3 | `sun_holiday` |
| `obon` | 2 | 8/13〜16 | `sun_holiday` |
| `holiday` | 3 | `jp_holidays` に在る | `sun_holiday` |
| `sun` | 4 | 日曜 | `sun_holiday` |
| `sat` | 5 | 土曜 | `sat` |
| `bridge` | 6 | 前日も翌日も休みの平日 | `weekday` |
| `weekday` | 7 | それ以外 | `weekday` |

> **`newyear` / `obon` が祝日より優先する。** 元日は法定の祝日でもあるが、期間全体が休業として振る舞うため。**2026 年の `holiday` は 17 件**（CSV は 18 件だが元日が `newyear` に吸われる）。

> **プロファイルと気候値（B2）のセルは `dow_type`（3 値）で切る。** 7 値で切るとセルあたりのサンプルが半分以下になり、`station × dow_type × slot15` が埋まらない。

**2 言語の実装は `fixtures/calendar/day_type_golden.csv`（730 日）で突き合わせてある。** 規則を変えたら `pnpm exec tsx scripts/gen-calendar-golden.ts` で作り直し、**差分をレビューする**。

### 4.9 `muni_codes` — 全国地方公共団体コード（1,917 行）

```sql
create table public.muni_codes (
  muni_code integer primary key,   -- 上 5 桁。検査数字は含まない
  pref_code smallint not null,     -- muni_code / 1000
  pref_name text not null,         -- 「神奈川県」
  muni_name text not null          -- 「横浜市瀬谷区」（政令市の区も 1 行）
);
```

- 出典は総務省「全国地方公共団体コード」。原本は `supabase/seed/muni_codes.csv`、生成は `scripts/gen-muni-codes.py`
- **`smallint` に入らない。** 沖縄県与那国町は 47382 で上限 32767 を超える
- **住所の解析はこの表への前方一致で行う。正規表現を使わない。** 「蒲郡市」「東村山市」「廿日市市」は正規表現だと必ず間違える（W3 プラン §12 の 91）

### 4.10 `station_neighbors` — 半径 500 m の近傍（106,438 行）

```sql
create table public.station_neighbors (
  system_id text, station_id text, nb_system_id text, nb_station_id text,
  distance_m  smallint,   -- 0〜500。四捨五入した整数メートル
  same_system boolean,    -- system_id = nb_system_id
  primary key (system_id, station_id, nb_system_id, nb_station_id)
);
```

- **片方向の行が両方入る**（A→B と B→A）。片側だけ読めばよい
- **300 m の特徴量は `distance_m <= 300` で絞る。** 表を 2 つ持たない
- `same_system` は事業者が同じかどうか。**HELLO とドコモは別事業者で、利用者はふつう乗り換えられない**ので、近傍の集約は「同一システムのみ」と「全部」の 2 系統を作る
- `geo_suspect`（座標が日本の外）のポートは入らない。**外部キーを張っていない**（毎日全置換するので孤児が生じない）

**近傍が 1 つも無いポートは実データである。欠損ではない。**

| 半径 | ペア数 | 平均 | 中央 | p90 | 近傍 0 のポート |
|---|---|---|---|---|---|
| 300 m | 42,950 | 2.1 | 1 | 5 | **5,776（27.8%）** |
| 500 m | 106,438 | 5.1 | 4 | 11 | 2,111（10.2%） |

`nb_bikes_sum` のような合計は **0 で埋める**。`nb_fill_ratio_mean` のような平均は分母が 0 なので **NULL にする**。1 km 以内に 1 件も無いのは HELLO 373 件・ドコモ 127 件で、そこだけ `muni_code` の平均に落とす（HELLO のみ。ドコモは市区町村が無いのでシステム全体の平均）。

**更新は日次の `rebuild_geo()`**（pg_cron `30 19 * * *` UTC ＝ 04:30 JST、属性同期の後）。`rebuild_station_geo()` で `stations.pref_code` / `muni_code` を埋め、`rebuild_station_neighbors()` で近傍を**全置換**する。結果は `job_runs` の `detail` に `{geo: {...}, neighbors: {...}}` で残る。**当たらなかった住所は推測で埋めず、件数を `detail.geo.unmatched` に出す。**

### 4.11 `station_forecasts` — 先回り予測（HELLO 実測 14,635 行 ＋ ドコモ見込み 5,768 行）

```sql
create table public.station_forecasts (
  system_id text, station_id text,          -- PK。**1 ポート 1 行**
  generated_at timestamptz,                 -- 計算した時刻
  base_observed_at timestamptz,             -- **予測の基準になった観測時刻。鮮度はこれで見る**（格子の時刻までに取り込んだ最新の観測。D-48）
  model_version text,
  horizons_min smallint[],                  -- {5,10,15,20,30,45,60,90,120,180}
  p_bike_x1000 smallint[],                  -- P(bikes >= 1) × 1000
  p_dock_x1000 smallint[],                  -- P(docks >= 1) × 1000
  confidence smallint                       -- 0〜3
) with (fillfactor = 50);
```

- **確率は ×1000 の整数。** 倍精度だと 3.3 MB、smallint なら 830 kB。表示は 10% 刻みなので分解能は足りる
- **水平は配列。** 1 行 1 水平にすると 20 万行を 5 分毎に書き換えることになる
- 5 分毎に UPSERT（`fillfactor = 50` で HOT 更新に乗せる）。**本番 11 時間の運転で HOT 率 100.0%**（W3 プラン §5.10）
- **本番稼働中。** HELLO は 2026-09-08 20:24 JST から（`4-59/5`。**D-48 で `0-59/5`**）、**ドコモは 2026-09-09 から**（`1-59/5`。2 系統を同じ分に重ねない。**2026-11-17 から `2-59/5`**——HELLO の周期が終わってから起動する。W10 プランの所見 244）。**14,635 行・7.2 MB** は HELLO だけを 11 時間 5 分・134 サイクル動かした 2026-09-09 07:29 の実測で、ドコモを足すと約 20,400 行・10 MB になる見込み
- **「全件」ではない。1 周期で更新されるのは `flags` に貸出可・返却可の両方が立つポートだけ**（HELLO で 96.7%）。止まっているポート（3.3%）は**出さない**ので、以前の行が古いまま残る。実測で 199 行・最古 11 時間前
- **読む側は必ず `generated_at`（または `base_observed_at`）の鮮度で切る。** 切らないと、止まったポートの 11 時間前の確率を「現在の予測」として配ることになる（W3 プラン §12 の 109）

**`confidence` の意味**（W3 プラン §12 の 105）

| 値 | 意味 |
|---|---|
| 1 | フィードが古い（`t − base_observed_at > 600 秒`） |
| 2 | 参照表の再校正だけ。**そのポートの履歴が足りていない** |
| 3 | **過半の水平で気候値が効いた**（そのポート・曜日種別・時刻の実績がある） |

**2026-09-13（W5 の PR D）から 2 の意味が絞られた。** 気候値をポートプロファイルから作るようになり、引けない理由が「**そのセルに寄与した日が 2 日に満たない**」だけになった（それまでは抽出が薄く**全ポートが 2** だった）。**列コメント（migration 0026）は W3 段 8 のときのもの**で「気候値が無いので最大 2」と書いてあった——**2026-09-13 の昇格に合わせて migration 0044 で直した**。正はこの表で、コメントはその要約である。

> **行が無いポートがある。** 予測を出せないポート（最新スナップショットに現れていない・値が `-1`・運用停止・実在しないポート）は**行を作らない**。学習と同じ除外規則で、0 や 0.5 で埋めない。既にある行は `generated_at` が古いまま残るので、**鮮度で「予測なし」を判断する**。

### 4.12 `inference_log` — 推論 1 回ぶんの記録

```sql
create table public.inference_log (
  id bigint, system_id text, generated_at timestamptz, finished_at timestamptz,
  base_observed_at timestamptz, model_version text,
  status text,        -- 'running' | 'ok' | 'failed' | 'skipped'
  n_rows integer, duration_ms integer, error text, detail jsonb,
  unique (system_id, base_observed_at)
);
```

- **`(system_id, base_observed_at)` の一意制約が二重推論を止める。** 行を入れられたら掴めた、入れられなければ誰かがやっている。**アドバイザリロックは使わない**（PostgREST 越しには効かない。W3 プラン §12 の 103）
- **`base_observed_at` は「格子の時刻（`generated_at`）までに取り込んだ最新の観測」**（`status_snapshots` の `fetched_at <= generated_at` の中で `observed_at` が最大。特徴量の as-of と同じ規則。D-48）。**2026-11-06 の PR E までは、実行時の `feed_state.last_observed_at`**（いまの最新）で、格子の時刻の後に取り込んだ、**予測に使っていない観測**を指すことがあった（HELLO は毎周期、ドコモは 7 割の周期。W9 プランの所見 239）。新しい観測が無い周期は同じ値になり、掴めずに飛ばす
- `finished_at` は `clock_timestamp()`（`now()` はトランザクション開始時刻で動かない。§12 の 94）
- **`detail jsonb`（0030）には、列になっていない 4 つだけ**を入れる：`stations`（台帳のポート数）・`skipped`（予測を出さなかった数）・**`unknown_ports`（成果物に無かったポートの数）**・**`cpu_ms`（そのプロセスが使った CPU 時間）**。`status` などは列で持っているので重複させない
- **`cpu_ms` は列にしない。** 開発プラン §5.3 の DDL には `cpu_ms integer` が在るが、実装は `detail` に入れる（0030 で口ができたので、列を足す必要が無くなった。W3 プラン §14.7）。**費用は実時間ではなく Active CPU で決まる**ので、`duration_ms`（Storage の取得と往復を含む）とは分けて見る
- **保持は 90 日、ただし `ok` だけ**（0031）。失敗・二重抑止・閉じられなかった行は消さない。**5.2 万行・約 31 MB で頭打ち**になる
- **`error` は落ちた例外の名前。`SupabaseError` は段・例外の名前・状態を括弧に入れる**（W11 の PR S、所見 245。2026-11-19 から）：`SupabaseError(storage/ReadTimeout)`（Storage の読み込みが時間切れ）・`SupabaseError(rest/HttpStatus 503)`（データベースの API が 503）・`SupabaseError(rest/ConnectError)`（つながらない）。**応答や例外の本文は入れない**（伏せ字にしてあっても、記録の欄に長い文を置かない）。それまでは `SupabaseError` だけで、切断か時間切れか 5xx かを記録から言えなかった
- **`running` のまま 1 時間を超えた行は、日次の保守が `failed`（`error = 'never_finished'`）にして閉じる**（0032）。「失敗した」（推論が例外で落ちた）と「閉じられなかった」（`finish_inference` に届かなかった）は**別のこと**なので、`error` で区別する
- **`unknown_ports` が数百に育ったら、再学習の間隔が長すぎる。** そのポートは気候値が引けず B1 だけになる（W3 プラン §12 の 110）
- **ポートプロファイルの読み（W6 の PR D、J2）**。欄の一覧の正は `jobs/infer.to_detail`（応答と記録が同じ 1 つを通る）
  - `profile_date`：**読んだ版の日付**。前日の版で、**00:40 JST の回がそれを置くまでは 1 つ古い版**（W6 の契約 32）。2 日とも無いか読めなければ null
  - `profile_reason`：読めなかった理由。`missing`（2 日とも無い）か `failed:<例外の名前>`（`SupabaseError` は `error` と同じく段・例外の名前・状態を括弧に入れる。例 `failed:SupabaseError(storage/ReadTimeout)`。2026-11-19 から）。**`failed:LayoutError` は前の並び（ポートが先）の版**で、末尾の 64 KB だけを読んで止めた。**読めなくても `status` は `ok`**（B3 は `prof_*` を読まない）
  - `profile_bytes`：**その周期に Storage から落としたバイト数**（フッタ・読み直し・無い版の確かめ・止まった読みも含む）。**上限は 2 MB**（J2 の完了条件 3）。**v5 の森を配る周期は読む枠が 13 に増え、2.0〜2.5 MB**（E5。2026-12-24 に本番の版を手元で読んで測った。84 日の表のぶんは入らない——`detail.added` の `long_profile_bytes`）。**shadow だけが v5 の周期は変わらない**（この欄は active の読みだけ。shadow のぶんは `detail.shadow.added`）
  - `profile_load_ms`：読むのに掛かった時間。`features_ms` の内側に入っている
  - `model_load_ms`：成果物を読んだ時間。**温まっていれば 0 に近い**（版ごとに持つ）
  - `rss_mb`：**プロセスの最大 RSS**（MB）。周期ごとではなく起動からの山。**成果物を開く数秒の山も入る**——Observability の Memory Usage（Route は `/fastapi`）はこの山を拾わず、推論のふつうの水準（9/29 に 0.85〜0.93 GB）しか見えないので、**山はこの欄で見る**（W6 プランの所見 209）。10/1 の本番では、Observability の値は同じ回の `rss_mb` より 35〜113 MB 高かった（W6 プラン §8.3）。**同じプロセスで動いたほかの `/ml/*` の仕事の山も入る**（10/2 05:00 の `build_reference` の後に 1,937 MB。W6 プランの所見 212）
- **`prof_*` を読む版は、プロファイルを読めなかった周期を `failed`（`error = 'ProfileRequiredError'`）にして配らない**（W6 の契約 33）。B3 には当たらない。**森だけの v5 の版は、v5 の列を作れなかった周期も同じ**（E5）
- **v5 の森のために足した列（E5、開発プランの D-54。2026-12-26 から）**：`detail.added` = `{families, build_ms, reason, long_profile_date, long_profile_bytes, long_profile_load_ms, long_profile_reason}`。**v5 の森の版を配った周期だけ**で、ほかの版なら欄ごと無い。読み足した周期は `flow_profile_date`・`flow_profile_bytes`・`flow_profile_load_ms`・`flow_profile_reason` も出る（下の `flow_profile_*`）
  - `reason`：列を作れなかった理由。`no_profile`（28 日の表を読めなかった。なぜかは `profile_reason`）・`no_flow_profile`（28 日の表の残りの枠を読み足せなかった。なぜかは `flow_profile_reason`）・`no_long_profile`（84 日の表を読めなかった。なぜかは `long_profile_reason`）・`failed:<例外の名前>`（列づくりの途中。`failed:HollowProfileError` は、84 日の表は開けたが、引くセルがその系統のどのポートにも無かった）。作れたら null。**作れなかった周期、合成器は全セル B3 で配る**（`composite.route = b3_only`。`status` は `ok` のまま）
  - `long_profile_*`：84 日の表の読み。意味は `profile_date`・`profile_bytes`・`profile_load_ms`・`profile_reason` と同じ。**日付は 28 日の表と別々に下がる**（84 日の表だけまだ無い朝は、84 日だけ 1 つ古い版）
  - `flow_profile_*`：28 日の表の**読み足し**。active が到着の枠しか読まない周期（shadow だけが v5）に、FL の列が引く途中の枠を、**先に読んだのと同じ日の版から**読む。**読み足さなければ欄ごと無い**（v5 の森を配る周期は、先の 1 度で 13 枠を読む）
  - `families`：足した族（`["fl", "lg"]`）。`build_ms`：列を作った時間（84 日の表の読みは含まない）
  - `feature_set` は、v5 の列を足した表で配った周期だけ `v5`（列を作れなかった周期は `v4`）。`model_feature_set` は配った版のもので、どちらの周期も `v5`
- **`supabase_retries`**（W11 の PR S、所見 245。2026-11-19 から）：**一時的な不調で取り直した読み込み**（`段/理由` の配列。例 `["storage/ReadTimeout"]`・`["rest/HttpStatus 503"]`）。**取り直しの無かった周期は欄ごと無い**（いつもの記録は変わらない）。読むだけの要求（データベースの API の GET・Storage の読み込み）を、通信の例外（切断・時間切れ）と 5xx のときに**待ち 1 秒・時間切れ 15 秒で 1 度だけ**取り直す。4xx と書く要求は取り直さない。**取り直しても落ちた周期は、`detail` にこの欄だけが入る**（それ以外の落ちた周期の `detail` は今までどおり null）
- **shadow の結果（W6 の PR E）**：`detail.shadow` = `{model_version, status, forecast_log, model_load_ms, predict_ms}`。**shadow が登録されていなければ欄ごと無い**。shadow は `station_forecasts` にも、この表の列（`model_version`・`status`・`n_rows` など）にも書かない（W6 の契約 34）——**列はすべて active のもの**
  - `status`：`ok`・`skipped:no_profile`（`prof_*` を読む shadow が、プロファイルを読めなかった周期。契約 33）・`skipped:no_added_columns`（森だけの v5 の shadow が、v5 の列を作れなかった周期。E5）・`failed:<例外の名前>`（`SupabaseError` は段・例外の名前・状態を括弧に入れる。2026-11-19 から）。`failed` になるのは、成果物が無い・特徴量の版が違う・**成果物が active と同じ版を名乗る**（`ShadowSameAsActiveError`。歩くと active の予測ログを上書きする）・shadow の行を引けなかった（このときは `model_version` が null）とき。**shadow が落ちても、active の `status` は `ok` のまま**
  - `forecast_log`：shadow の予測ログを置けたか（`ok`・`failed:<例外の種類>`）。歩かなかったら空
  - `model_load_ms`：shadow の成果物を読んだ時間（温まっていれば 0）。`predict_ms`：予測の時間（特徴量は active と共有するので、**shadow の費用はほぼここ**）
  - `added`（E5）：**shadow のためだけに足した v5 の列の記録**（形は `detail.added` と同じ）。**shadow だけが v5 のとき、28 日の表の残りの枠と 84 日の表は、active を配って予測ログを置いた後に読む**——active の読む範囲・配る値・記録は、shadow が何であっても変わらない（契約 34）。足さなかった・active が足したものを使い回したなら欄ごと無い。**v5 の合成器の shadow は、列を作れなかった周期も全セル B3 で歩いて `ok` になる**——v4 と v5 を比べるときは、`added.reason` が null の周期かを確かめる
  - `duration_ms`・`cpu_ms`・`rss_mb` は **shadow のぶんを含む**（同じ呼び出しの中で歩く）
- **特徴量づくりの段ごとの所要（W6 の PR G、W6-20）**。どれも `features_ms` の内訳で、残りはプロファイル（`profile_load_ms`）と天気の読み
  - `reference_ms`：参照スナップショットの組み立て（読み・`to_facts`・`to_links`）。**使い回せた周期はほぼ 0**
  - `reference_cache`：`hit`（組み立てた参照を使い回した）か `miss`（読んで組み立てた）。`miss` になるのは、**インスタンスが替わった最初の周期**と、**05:04 JST に前日の版が置かれた次の周期**（D-48 までは 05:00、2026-11-17 までは 05:02、2026-11-26 までは 05:03）。朝の穴の間も、前日の版が置かれたかは毎周期確かめるので、**読む版の決め方は使い回す前と変わらない**（`reference_date`）
  - `observations_ms`：観測の読み（PostgREST の往復・整数配列の型検査・長形式化）
  - `build_ms`：`build_now`（as-of・流量・格子・列の組み立て）
  - **参照は日付で持つ**ので、**同じ日付の版を手で置き直しても、インスタンスが替わるまで（1.5〜2.5 時間）は前の中身を使う**。すぐに切り替えるならデプロイし直す
- **合成器の周期（W6 の PR H）**：`detail.composite` = `{route, forest_rows}`。**合成器を配っていなければ欄ごと無い**（B3 のあいだは記録の形が変わらない）
  - `route`：`gated`（門のとおり）か `b3_only`（**プロファイルを読めなかった周期は全セル B3**。契約 33。理由は `profile_reason`。v5 の森では、v5 の列を作れなかった周期も。理由は `added.reason`）
  - `forest_rows`：ターゲットごとの**森を歩いた行の数**（`{bike, dock}`）。森の費用はほぼこれに比例する（W6 プラン §8.11）。`b3_only` なら 0
- **`job_runs` とは別の表。** ジョブの監視（`monitored_jobs`）にはまだ入れていない

### 4.13 `weather_hourly` — 予報（1 行 = 1 発行 × 1 格子）

```sql
create table public.weather_hourly (
  cell_lat_idx smallint,   -- round(lat / 0.05)
  cell_lon_idx smallint,   -- round(lon / 0.0625)
  issued_hour  timestamptz,   -- 取得を始めた時刻を「時」に丸めた値（パスの一部）
  available_at timestamptz,   -- **入手できた時刻。特徴量はこれで引く**
  precip_mm real[], temp_c real[], wind_kmh real[], weather_code smallint[],
  primary key (cell_lat_idx, cell_lon_idx, issued_hour)
);
```

**`weather-raw` の gzip JSON（§7.2）から作る派生物。** 一次ソースは Storage のほうで、この表は
いつでも作り直せる（取り込みは `/ml/weather`、毎時 :29。2026-11-03 までは :25、2026-11-26 までは :28）。

- **配列の添字 `k` は `issued_hour + k 時間`**（SQL は 1 始まりなので `precip_mm[k+1]`）。長さは 8
  （`WEATHER_LEAD_HOURS`）。発行が 2 回続けて落ちても穴が開かない長さにしてある
- **`jma_msm` の値だけ**が入る（W4-05）。`best_match` は同じファイルに在るが取り込まない
- **`precip_mm` は「直前 1 時間の合計」、他は瞬時値**（§8.5）。同じ添字でも指す区間が違う
- **降水確率の列は無い。** `jma_msm` は返さない（210,630 値すべて null）
- **`weather_code` は入っているが特徴量には使っていない**（降水量とほぼ一対一。独自なのは
  「雨が降っていないときの雲量」だけで、それを使う根拠がまだ無い）
- **保持は 30 日**（`run_maintenance`）。**5.2 MB/日**・372 B/行（実測）で、30 日で約 152 MB
- **未処理は `v_weather_pending` に出る**（Storage に何か在るのに、まだ入り切っていない発行）。
  読む側は `available_at` の下限を必ず添える（保持で消えた発行が蘇らないように）
- **分割が欠けた発行は「まだ 1 行も入っていない」あいだだけ出る**（0052）。欠けた分は
  二度と取れないので、入り切るまで出し続けると **`load_weather`（1 回 6 発行・古い順）が
  新しい発行に永久に到達しない**——2026-09-17〜18 に 34 時間ぶんが該当した
- **取り込みは欠けた分割を飛ばす**（0052）。**補間はしない**ので、入らなかったセルは
  行が無いまま残り、`build_features` の天気の被覆にそのまま出る
- **凍結したら鳴る**（0052）。`check_weather_stale()` が `monitor_jobs`（5 分毎）の中で
  最新の `issued_hour` を見て、**4 時間進んでいなければ通知する**。ジョブの見張りとは
  別に要る——2026-09-17 の `load_weather` は 34 時間ずっと `ok`（`rows: 0`）を返していた
  （W5 プラン §12 の 173）

> **⚠️ `issued_hour <= t` で引いてはいけない。** 引くのは **`available_at <= t`** である（§8.6）。

### 4.14 `model_versions` — モデルの登録簿（0038）

```sql
create table public.model_versions (
  model_version text primary key,   -- 'baseline-b3-v0-20260908' / 'lgbm-v0-20260907'
  kind          text,               -- 'baseline' | 'lightgbm' | 'composite'（**成果物の読み方**。composite は 0055）
  status        text,               -- 'candidate' | 'shadow' | 'active' | 'retired'
  feature_set   text,               -- **その版を当てはめたときの**特徴量の版
  artifact_path text,               -- models バケット内のパス
  train_days    text[], metrics jsonb, card_path text, note text,
  created_at timestamptz, promoted_at timestamptz
);
```

**「いま何を配っているか」の正はこの表**である（W3 の段 8 では環境変数だった）。

- **`active` は同時に 1 つだけ**（部分一意索引）。`shadow` も 1 つだけ
- **昇格は `promote_model_version()`、shadow と候補を下ろすのは `retire_model_version()`**
  （0054。**active は拒む**——下ろしたいなら別の版を昇格する）。どちらにも**誰にも grant していない**ので、
  所有者が psql から呼ぶ（CLAUDE.md §6。PostgREST 越しには 403 になる。W6 の契約 39）
- **登録は `register_model_version()`。** `candidate` か `retired` しか作れず、
  **配信中（`active` / `shadow`）の版は上書きできない**（同じ名前で中身が変わると、
  `station_forecasts.model_version` が指す先が変わる）
- **成果物も同じ規則で置く**（W6-19、契約 38）。`fit_baseline`・`fit_lightgbm` の
  `--upload` は、**同じ名前が `active` / `shadow` なら置かない**。登録簿は名前が決まった
  直後と、**置く直前に 1 つ置くごとに**引く（`fit_lightgbm` は森と門の表の 2 つ）。版の名前は
  学習の最終日なので、回し直すと同じ名前になる——置き直すと、行はそのままで**配る値だけが
  変わる**（W5 プランの所見 157）
- `station_forecasts` と `inference_log` の `model_version` に**外部キーは張っていない**
  （保持で消える表から参照すると、古い予測が消せなくなる）
- **森（`lightgbm`）の `train_days` は続かないことがある**（開発プランの D-49。W13 の PR F から）：
  直近 28 日の窓に、窓より古い強い雨の夜の日を足す（`fit_lightgbm --extra-days`。いまは 09-08・09-20・09-21）。
  足した日は `metrics.extra_days` にも並ぶ（空の並びなら足していない。**`train_days` だけでは、窓の途中の欠け
  （補わない日）と足した日を見分けられない**）。`note` とモデルカードにも書く。**版の名前と鮮度は最大の日で決まる**
  ので、足した日で変わらない。学習期間は「最初〜最後」で書かず、続いている所ごとに書く（`eval/split.runs_text`）

**`feature_set` の照合は種類で違う**（W4-17）。

| 種類 | 読む列 | 版が違ったら |
|---|---|---|
| `lightgbm` | **62 列すべて** | **配らない。** 同じ名前で意味の違う列を見る（例外は出ず確率だけが変わる） |
| `baseline` | 6 列（システム・ポート・日・水平・日内分・目標の曜日種別） | 配る。**v0 から v3 までこの 6 列は 1 つも変わっていない** |
| `composite` | B3 の 6 列 ＋ **森の全列** | **配らない**（森を含むので LightGBM と同じ。版は森の部品の `feature_set`） |

**`v5`（D-54。2026-12-21〜）は v4 の列の後ろに 14 列を足した版**（§7.4）。成果物の列の並びの照合は「その版の並び」で見る（`models/artifact.py` の `expected_columns`）。**登録簿は、推論が列を作れない版の森を配らない**：配れるのは **v4 と v5**（E5 から。2026-12-26。`features/feature_sets.py` の `placeable`。置く回・登録する回で選べるのも同じ 2 つ）。段 F で族を 1 つずつ測った `v5-fl`・`v5-lg` と、知らない版は、**登録しない・配らない**。

**v5 の足した列の単調制約は版が決める**（段 F の判定。2026-12-22、E3）：**v5 は付けない**（外した腕が F1・F2 の両方で付けた腕より 2 × 雑音以上良かった）。v5 の森の成果物は `params` に **`added_monotone`**（`false`）を持つ（足した列の無い v4 の森には無い。版の決まりと違う作りは測るだけの回に限り、置く回では断る）。

**Colab で当てはめた森には登録の本文を添える**（`registration.json`。E3、計画の §18.1）：登録に渡す本文（status は `candidate`、カードのパスは `docs/model_cards/<版>.md`）と、森・門の表・カードの SHA-256 と大きさ、コードの SHA（main の上・手を入れていないこと）、写しの目録（`manifest.json`）の SHA-256、ソフトの版。**手元の Mac の口（`jobs/register_forest.py`）が照らしてから**、森 → 門の表を置き、カードをリポジトリに書いて、candidate で登録する（秘密を Colab に置かない）。Actions の `fit_lightgbm --score-only`（`fit-lightgbm.yml` の `score_only`）が同じ検証日で測り直し、**検証の行の数・B3 の日・Brier（6 桁）・門の表を登録簿と照らす**（違えば失敗）。**確かめる回は `--verify`（`verify_forest`）に置いた森の版を渡す**：その森を照らせなければ失敗する（検証日を取り違えると、どの森も照らさずに終わるため）。照らさなかった森には訳（検証日が違う・登録簿に無い・門の表が無い）を付ける。手元の口は**書く前に止まる所を、書く前に確かめる**（配信中の名前・登録せずに置き換える登録済みの版・違う中身のカード）。

いま配っている `baseline-b3-v0-20260912`（2026-09-13 11:50 JST に昇格）は **`feature_set = v3`** である。
その前の `baseline-b3-v0-20260908` は `v0` で、配信側が v3 でも配れていた（上の表のとおり）。

**古びたら鳴る**（0048、W5 の PR M）。`check_model_freshness()` が `monitor_jobs`（5 分毎）の
7 つ目の検査として `active` な版の **`train_days` の最終日**を見て、**`model_stale_days`
（`app_config`、既定 **9** 日。0058 で 8 日から。**2026-12-24 から 2027-01-13 まで一時的に 17 日**——0070。応募の答え合わせのあいだ #15 を昇格しないため。開発プランの D-57）以上前なら 6 時間ごとに 1 回**通知する。**9 日なのは、月曜の朝に日曜までで当てはめ直す形（D-44）では、最終学習日から次の月曜の昇格までがちょうど 8 日だから**（8 日だと毎週月曜の 00:00 に鳴る。W8 プランの所見 234）。`active` が 1 つも
無いときも別の鍵（`model_missing`）で鳴る。**鳴るだけで、昇格はしない**（契約 22）——
直し方は `fit_baseline --upload` で当てはめ直し、**測ってから** `promote_model_version()`
を人が呼ぶ、である。

| 鍵 | いつ | 抑制 |
|---|---|---|
| `model_stale` | `active` の `train_days` の最終日が `model_stale_days` 日以上前 | 6 時間 |
| `model_missing` | `status = 'active'` の行が 1 つも無い | 6 時間 |
| `forest_stale` | `active` が合成器で、**森の最終学習日**（`metrics.components.lightgbm.train_days` の最大）が `forest_stale_days`（既定 **42** 日。**2026-11-20 から一時的に 63 日**——0062。W11 で新しい森を昇格しなかったため（雨の夜に今の森より悪い。W11 プランの所見 248）。0060 で 2026-11-13 から 49 日にしていた。**2026-12-04 から一時的に 70 日**——0066。W13 で次の森（A+）に入れ替えなかったため（測る回で雨の夜 −0.24%。開発プランの D-49）。**2026-12-09 から一時的に 77 日**——0067。W14 で次の森を 12/14 の朝に昇格するため（W14 プランの W14-05）。**2026-12-15 に 42 日へ戻した**——0068。次の森を 12/14 に昇格したため（W15 プランの W15-04）。**2026-12-24 から一時的に 63 日**——0070。1/4 に入賞の森へ替えたあと、表彰式（2027-02-20）まで森を変えないため（W16 プランの W16-03、開発プランの D-55）。いまの森なら 2027-02-06、入賞の森なら 2027-02-21 に鳴る）以上前（0058） | 6 時間 |
| `shadow_failing:<system_id>` | shadow が登録されていて、その系統の**配った（`status = 'ok'`）直近 `shadow_fail_cycles`（既定 **3**）周期**がどれも今の shadow の周期で、1 度も**健全**（`detail.shadow` の `status = 'ok'` かつ `forecast_log = 'ok'`）でない（0058） | 6 時間 |

**森と shadow は別の検査で見る**（0058、W8 プランの W8-12）。合成器の `train_days` は B3 と森の学習日の和集合なので、`model_stale` は**毎週当てはめ直す B3 の最終学習日**で決まり、**森の古さは見えない**。`check_forest_freshness()` が合成器の森の最終学習日を見る（42 日 ＝ 当てはめ直すときの学習の窓 35 日 ＋ 1 週。森は週ごとには当てはめ直さない。W8-02）。**森の欄が無い・日付でない合成器は例外**にし、`monitor_check_failed:check_forest_freshness` で鳴る（B3 の鮮度の検査は走り続ける）。`check_shadow()` は、`detail.shadow` の無い周期と**別の版を歩いた周期が混ざれば判断しない**（shadow の上げ下げは推論の合間に psql で行うので、上げた直後の監視は上げる前の周期を読む）。shadow の行を引けなかった周期（版が null）は今の shadow の失敗に数える。**どちらも鳴るだけで、森の入れ替えも shadow の上げ下げもしない**（契約 22・39）。

**モデルの成果物**：**`models` バケット**。どちらも gzip した JSON で、**`format_version` を先頭に持つ**。

| パス | 中身 | 実測 |
|---|---|---|
| `baseline/{version}.json.gz` | B1 の参照表・B2 の気候値・B3 の係数・ポートの並び | **版 2 で 2.3 MB 前後**（2026-09-25 から。使えるセルがほぼ埋まっても 2.5 MB）。版 1 は 3.2 MB（〜09-12）→ 8.6 MB（09-13〜。気候値をプロファイルから作り、使えるセルが 66 万 → 198 万。W5 の PR D）→ 20〜28 MB（09-21〜。日数が増え、使えるセルが 400〜600 万） |
| `lightgbm/{version}.json.gz` | **木の構造そのもの**（節ごとの特徴量・閾値・左右・既定の向き・欠損の扱い・葉の値、カテゴリのビット集合、木の根）を 2 ターゲットぶん ＋ 列の並び・カテゴリ・語彙 ＋ ハイパーパラメータ | **3.1 MB**（節 75,900 × 2 ターゲット） |
| `composite/{version}.json.gz` | **合成器**：B3・森・門の表の 3 つのファイルを**バイト列のまま** ＋ 削ったセル（下の「合成器の成果物」） | 部品の和にほぼ等しい（本番の B3 2.84 MB と小さな森で 2.80 MB。2026-10-04 の手元） |

**ベースラインの成果物は `format_version = 2`**（2026-09-25、W6 の PR B。D-34）。**版 1 との違いは B2 の 2 欄だけ**で、読み手は**版 1 と版 2 の両方を読む**（契約 30。版 1 を読む道を消すのは、版 1 の成果物が active・shadow・candidate のどこにも無くなってから）。**書くのは版 2 だけ。**

| 欄（ターゲットごと） | 版 1 | 版 2 |
|---|---|---|
| B2 の「使えるか」 | `b2_keys`：使えるセルの番号（昇順、JSON の整数） | `b2_usable_bits`：**1 セル 1 ビット**の列（`np.packbits`、上位ビットから）の base64。長さは**ポート数 × 36 バイト** |
| B2 の率 | `b2_rate`：使えるセルの率を 6 桁に丸めた JSON の数 | `b2_rate_micro_u32`：6 桁に丸めた率 ×10^6 の整数を**リトルエンディアンの `uint32`** で並べた base64。並びは**使えるセルの番号の小さい順** |

- **セルの番号**は `(ポート × 3 ＋ 曜日種別) × 96 ＋ 15 分枠`（`climatology.cell_key`）。ポートは成果物の `ports` の並び、曜日種別は `DOW_TYPE_ORDER` の並び
- **読み出す値は版 1 と同じ倍精度**：率は `k / 10^6` で、これは `round(x, 6)` と一致する（IEEE の割り算は正しく丸める）。k は `round(x, 6)` を ×10^6 して作る（`np.rint(x × 10^6)` から直接作ると、半分の点の近くで 1 違う。W6 プランの所見 201）
- **読み手が止めるもの**（`ArtifactFormatError`）：base64 として読めない（`validate=True`）、ビット列の長さがポート数と合わない、率の列が 4 バイトの倍数でない、立っているビットと率の数が違う、率が 0〜1 の外、版 1 の鍵が昇順でない・表の外。**書き手も 0〜1 の外の率を止める**（`uint32` は負の数を黙って折り返す）
- B1（`b1_*`）と B3（`b3_*`）は版 1 と同じ。B1 は 6 桁に丸めた JSON の数、**B3 は丸めない**
- **ビット列にしたのは、開くときのメモリの山のため**：`…0923`（使えるセル 66.5%）で **20.2 → 2.26 MB、1.23 → 0.35 GB**、ほぼ埋まった `…0920`（98%）で **28.5 → 2.46 MB、1.6 → 0.39 GB**（macOS の `peak memory footprint`。鍵を差分で持つ形だと 0.76 GB。W6 プランの所見 200）

**B2 の下限の形も欄で持つ**（2026-09-25、W6 の PR A。D-37、契約 44）。**書式の版は上げない**——配信が読むのは使えるセルと率だけで、下限は「どう作った B2 か」の記録である。PR B の読み手は知らない欄を読み飛ばすので、PR A の書き手が書いた成果物もそのまま読める（実測：PR A の書き手の成果物を 09-23 の行に当て、両方の読み手の確率 120 万個がビット一致）。

| 欄（ターゲットごと） | 型 | 意味 |
|---|---|---|
| `b2_min_samples` | 整数 | セルを使う最小の件数（プロファイルなら格子点 2、学習サンプルなら行 30）。**前からある** |
| `b2_min_days` | 整数 | **配る曜日種別のうち最も低い日数の下限**（「これより薄いセルはどの種別でも配らない」）。**前からあり、整数のまま**——PR B の読み手は `int` で読む |
| `b2_serve_days` | `{"sat", "sun_holiday", "weekday"}` → 整数か `null` | **曜日種別ごとの配る側の下限**（日）。**`null` は配らない**（その種別の使えるセルは 0 が正しい） |
| `b2_fit_offset_days` | 整数 | **学習の行で下限を何日下げたか**。プロファイルから作ると 1（自分の日を丸ごと引くので、配るセル ＝ 混合が学習の行で見たセル。W5 プランの所見 179）、学習サンプルから作ると 0 |
| `b2_max_days` | 曜日種別 → 整数か、欄ごと `null` | **厚さ**：曜日種別ごとの、セルに寄与した日数の最大（当てはめたプロファイルの厚さ）。候補の版の確かめに使う（W6 プラン §6.1） |

- **欄の無い成果物**（PR A より前）は、全曜日種別に `b2_min_days` を当て、学習の行も同じ下限だった形として読む（厚さは「記録なし」）
- **読み手が止めるもの**（`ArtifactFormatError`）：`b2_serve_days` が 3 種別を持たない・整数か `null` でない（真偽値も止める）・全種別が `null`、学習の行の下限が 1 日を切る、`b2_min_days` が形から出す値（配る種別の最も低い下限）と食い違う、`b2_max_days` が 3 種別の整数でない

**LightGBM の成果物は `format_version = 2`**（2026-09-10、W4 の PR E′）。v1 は `Booster.model_to_string()` を文字列で持ち、**配信側で `lightgbm` に読ませていた**——それが Vercel の Python ランタイムでは読み込めないと分かったので（`libgomp.so.1` が無い。W4 プラン §12 の 126）、**木の構造を持って numpy で歩く**形に変えた。**v1 の成果物は読まずに例外にする**（黙って読み替えない）。同じ値が出ることは、当てはめた直後に `Booster.predict` と突き合わせて確かめている。

**読むときに列の並びと語彙を照合し、違えば配らない。**

**LightGBM v1 の版の名前**は `lgbm-v1-<最後の学習日 YYYYMMDD>`。予行演習など印を付けた版は
`lgbm-v1-<印>-<日付>`（印は英小文字で始まる英小文字と数字、20 字まで。ハイフンを許すと印と
日付を切り分けられない。W6 の PR F）。**v1 は単体では配らない**（W6 の契約 33。配るのは合成器）。

**門の表**（`lightgbm/{version}.gates.json.gz`。2026-09-27、W6 の PR F。W6-09、契約 35）：
v1 の森と組になる、**セルごとに LightGBM と B3 のどちらを配るか**の表。当てはめのときに
検証日で決め、合成器（PR H）がそのまま成果物に焼き付ける。gzip した JSON で、**同じ当てはめ
からは同じバイト列**が出る（鍵とセルを並べ、数は 8 桁に丸める）。大きさはセル 240 個で数 KB。
**決める単位は `rule.unit`**（2026-11-07 から `horizon`。D-33。W9 までの表は `cell`）——表はどちらでも
セルの並びで、読む側は単位を問わない。

| 欄 | 中身 |
|---|---|
| `format_version` | 1 |
| `kind` | `lightgbm-gates`（**森の成果物と取り違えない印**） |
| `model_version` | 組になる森の版 |
| `artifact_sha256` | **組になる森の成果物のバイト列の SHA-256**（小文字の 16 進 64 桁）。読む側は森と突き合わせてから使う（`models/gates.refuse_other_forest`）——candidate の名前は置き直せるので、**名前だけでは組が決まらない** |
| `rule` | `unit`（`horizon` か `cell`）・`reference`（`B3`）・`min_improvement`（0.1）・`judgeable_brier`（0.001）。**値の正は `eval/gates.py`**（配る単位は `SERVED_GATE`） |
| `evaluate_days` | 門を決めた検証日（JST の暦日） |
| `horizons_min`・`bucket_labels`・`bucket_edges` | **決めたときのセルの切り方**。読む側はいまのコードと同じでなければ使わない（境目が 1 つずれると、同じ名前のセルが別の行を指し、例外を出さずに別のところで LightGBM を配る） |
| `cells` | 1 セル 1 つ：`system`・`target`・`h_min`・`bucket`・`route`（`lightgbm` か `b3`）・`reason`（`passed`・`below`・`excluded`）・`n`・重み付き Brier の `b0`・`b3`・`lgbm`・`improvement`（B3 比の相対改善。B3 の Brier が 0 なら `null`） |

- **LightGBM に行くのは `passed` だけ。** 行き先は理由から決まり、食い違う表・知らない値・同じセルが 2 度ある表は読まない。**表に無いセル**と `below`・`excluded` は B3
- **`unit` が `horizon` の表**：検証日に行のあった水平ごとに、**6 つのバケツのセルをすべて載せる**。**行き先と理由は水平の判定**（水平でまとめた Brier で、B0 ≥ 0.001 の水平が B3 を 10% 以上改善すれば `passed`）、**数字はそのセルのもの**（検証日に行の無いセルは `n` が 0・Brier 0・`improvement` が `null`——門を越えた水平なら LightGBM）。**ただし門を越えた水平でも、LightGBM が B3 より悪いセル（B0 ≥ 0.001）は `below`・B3**（開発プラン §7.1 の「判定はバケツ別」の趣旨を残す例外）
- **`unit` が `cell` の表**（W9 まで）：セルごとの判定。検証日に行が無かったセルは載せない
- バケツは**当てる側の台数**（`bike` は `bikes`、`dock` は `docks`）
- **置く順は森 → 門の表 → 登録**。表で落ちても、前の表は前の森の SHA-256 を持つので、新しい森と組にならない

**LightGBM v1 の `metrics`**（`register_model_version` に渡す要約。W6 の PR F）。v0 の欄
（`split`・`n_fit`・`n_eval`・`feature_set`・`num_boost_round`・`climate`・`forest_check`・`weather`）に次を足した。

| 欄 | 中身 |
|---|---|
| `candidate` | `{trees, learning_rate}`（本数と学習率の組。W6 の契約 37） |
| `extra_days` | 窓より古い、学習に足した日（`YYYY-MM-DD` の昇順。足していなければ空の並び。W13 の PR F、D-49）。学習の側だけに入り、検証・パージ・門の相手の B3 には入らない |
| `baseline` | 門の相手の B3 を当てはめた日と行数 `{days, n_fit}`（学習窓の最後の 7 暦日。W6-10、契約 36） |
| `brier_weighted` | system/ターゲットごとの `{n, b3, lgbm}`。**門を当てる前の LightGBM 単体**（配る形は `served`） |
| `gates` | 門の表の `path`・`sha256`・`artifact_sha256`・`rule` と、`cells`・`horizons` ごとの `{passed, judgeable, total}`、`exceptions`（門を越えた水平で B3 に回すセルの数。2026-11-07 から） |
| `served` | 配る形の `improvement`（B3 比、system × ターゲットの 4 組の平均）と `forest_share`（森を歩く行の割合、費用の重み付き）。`whole`（検証日ぜんぶで選んで測る）と `holdout`（1 日目で選び残りで測る。検証 1 日なら空）の、門の単位（`none`・`horizon`・`cell`）ごと |
| `ece` | LightGBM 単体の ECE：`max_allowed`（0.03）・`passes`・`horizon_max`・`horizon_where`・`bucket`（`0`・`1`）・`dow_type_max`・`dow_type_where`（W6-15） |
| `decision` | system/ターゲットごとの `b3` と `served`（配る単位の門で配る形。2026-11-07 から水平単位、それまではセル単位）：`threshold`（0.9）・`precision`（`precision@0.9`。0.9 以上と出した行が無ければ `null`）・`coverage`・`bands`（`name`・`low`・`share`・`realized`。入った行が無い段は `realized` が `null`）（W6-16） |
| `data` | `by_day`：読んだ日ごとの `{rows, sha256}`。**`features/` のバイト列そのもの**の SHA-256 で、**パージ日も含む**（W6-17。同じパスで作り直すことがあるので、パスだけでは何から当てはめたかが残らない） |

**合成器の成果物**（`composite/{version}.json.gz`。2026-10-04、W6 の PR H。D-33、W6-08・12）：
セル（system × ターゲット × 水平 × 台数バケツ）ごとに、**門の表で LightGBM に行くセルは森、ほかは B3**
を配る形。gzip した JSON で、**同じ部品からは同じバイト列**が出る。

| 欄 | 中身 |
|---|---|
| `format_version` | 1 |
| `kind` | `composite` |
| `model_version` | `composite-v1-<B3 の最終学習日 YYYYMMDD>`。印を付けるなら `composite-v1-<印>-<日付>`（`lgbm-v1` と同じ規則） |
| `created_at` | 組んだ時刻 |
| `dropped_cells` | **shadow で悪かったので B3 に戻したセル**（W6-12）。`[system, target, h_min, bucket]` の昇順。**LightGBM に行くセルだけ**（足せない） |
| `parts` | `b3`・`lightgbm`・`gates` の 3 つ。どれも `{sha256, base64}`——**置いてあったファイルのバイト列そのもの**（`baseline/<版>.json.gz`・`lightgbm/<版>.json.gz`・`lightgbm/<版>.gates.json.gz`） |

- **書くのは、ほかから決まらないものだけ**。`feature_set`（森の部品の版）・`train_days`（**B3 と LightGBM の学習日の和集合**。鮮度の見張り 0048 は `max(train_days)` を見るので、B3 の最終学習日で鳴る）・部品の版の名前・LightGBM の最終学習日は、部品から決まるので書かない
- **読み手が止めるもの**（`CompositeFormatError` ほか）：部品の SHA-256 が合わない・base64 として読めない・部品が 3 つでない、**門の表がこの森のものでない**（`refuse_other_forest`、契約 35）か別の版を名乗る、**B3 が書式 2 でない**、水平の並びが違う、門の表に B3 の知らない系統がある、削ったセルが LightGBM に行くセルでない（**足すことになる**）・重複・昇順でない。部品はそれぞれの読み手が照合する（森の列の並びと語彙、門の表のセルの切り方、B3 の書式）
- **予測**：全行で B3 を出し、**門で選んだセルの行だけ森を歩く**。森も行列も行ごとに独立なので、**セルごとに部品とビット単位で同じ確率**になる（2026-10-04 に本番の B3 と記録した本番の入力で、両系統の全行が一致）。**プロファイルを読めなかった周期は全セル B3**（契約 33。`inference_log.detail.composite.route = b3_only`）
- **確度**（W6-11）：森の行は**目標セルの `prof_n_days` が、目標の曜日種別の配る側の下限（平日 3・土日祝 4）以上**なら「本来の情報」、B3 の行は B3 の「気候値が引けたか」。**LightGBM 単体の版も同じ規則**になった（それまでは常に真で、全ポートが 3 を名乗っていた）
- **組み立ては `jobs/build_composite.py`**（`--lightgbm <版> --b3 <版>`）。B3 は `fit_baseline --upload` が置いた版を名前で読む（M4 の後 1 週間 shadow に置く B3 と**同じバイト列**にするため。W6-25）。置くのも登録するのも明示したときだけで、**配信中の名前では置かない**（契約 38）

**合成器の `metrics`**（`register_model_version` に渡す要約）：`format_version`・`sha256`・`bytes`（合成器のファイル）、
`components`（部品ごとの `model_version`・`sha256`・`train_days`。門の表は学習日なし。**`train_days` は全部の日を昇順で**——W13 の PR F から。それまでの版は最初と最後の 2 つで、森に足した日があると間も学んだように読めるため直した。D-49。森の鮮度の見張り（0058）は最大を採るので、どちらの形でも同じに鳴る）、
`cells`（`system/target` ごとの `{lightgbm, table}`：森を歩くセルと門の表に載ったセルの数）、`dropped`、
`border`（**境目の差**。W6 プラン §5.10：`walked`・`horizon_edge`・`bucket_edge` ごとの `{rows, p50, p90, p99, largest}`。
|P_LGBM − P_B3| を、森を歩いた行ぜんぶと、水平の隣・バケツの隣のセルが B3 の行で。測った日は B3 の最終学習日の学習サンプル）。

**モデルカード**は登録より先に書く（`--register` は `--card` が要る。CLAUDE.md §6）。
Actions（`fit-lightgbm.yml`）で登録した回は、カードを `docs/model_cards/<版>.md` に書いて
記録に出すので、**人がコミットする**（ワークフローはリポジトリに書かない）。`card_path` は
その場所を指す。

### 4.15 `station_capacity_est` — ポートの大きさ（0045）

```sql
create table public.station_capacity_est (
  system_id text, station_id text,
  capacity_est smallint,     -- 前日までの 7 日の max(bikes + docks)
  capacity_days smallint,    -- その値に寄与した日数（1〜7）
  as_of_date date,           -- 写した参照スナップショットの JST 暦日
  updated_at timestamptz,
  primary key (system_id, station_id)
);
```

**`capacity`（宣言されたラック数）とは別の数である。** 前者は事業者の申告で、ドコモでは
日次同期の瞬間の `bikes + docks` が凍結されたものなのでビューが NULL にしている（§5.1）。
こちらは**7 日のあいだに実際に並んだ最大**で、**どちらのシステムでも出る**——
ドコモの 5,837 ポートに大きさを表す数が 1 つも無い状態を閉じるための列である（W4-09）。

**定義は 1 か所にしかない。** 数えるのは `apps/ml/bikechance_ml/features/reference_snapshot.py`
の `daily_capacity_max` で、`build_reference`（毎日 05:04 JST。D-48 までは 05:00、2026-11-17 までは 05:02、2026-11-26 までは 05:03）が Storage の参照スナップ
ショットに書き、**同じジョブがこの表にも写す**。`/v1`（Next.js）は Storage を読む経路を
持たないので（生 JSON への入口を増やさない。CLAUDE.md §5）、**DB へ写す道がこれ 1 本**である。
`status_snapshots` から SQL で数え直す案は採らない——900 万行の unnest になり、しかも
**同じ量を 2 つの実装が持つ**ことになる（W5 プラン §12 の 150）。

**止まっても静かには壊れない。** 7 日の最大なので 1 日欠けても値はほとんど動かず、
`as_of_date` に「いつの版か」が残る。**消さない**：7 日の観測が途切れたポートの行は残り、
古さは `as_of_date` で読む。

### 4.16 `station_hourly` — ポート別・1 時間ごとの実績（0046）

```sql
create table public.station_hourly (
  system_id text, station_id text, hour_start timestamptz,
  n smallint,            -- 貸出と返却の**両方が観測できた**スナップショットの数
  bikes_mean real, docks_mean real,
  primary key (system_id, station_id, hour_start)
);
```

詳細画面の「直近 24 時間」が読む。**保持は 26 時間**（24 ＋ 集計の遅れ 2）で、
**書く側と同じ毎時の仕事（`rollup_station_hourly`、pg_cron :12）が掃除する**——
`run_maintenance`（日次）に置くと最大 48 時間ぶん溜まる。

| | 実測（2026-09-13） |
|---|---|
| 行 | 20,700 ポート × 26 時間 ＝ 約 54 万 |
| 大きさ | 後述（§4.16 の実測） |
| 集計 1 時間ぶん | **3.5 秒**（両システム・約 43 万行の unnest） |

**なぜ表なのか。** 素直なビュー（要求のたびに `status_snapshots` の配列を開く）を本番で
測ると **1 ポート 1 日ぶんで 616 ms** だった。行数は少ない（24 時間で HELLO 288 行・
ドコモ 1,040 行）が、**1 行が 4 本 × 約 15,000 要素の配列を抱えていて TOAST の展開が
効く**。お気に入り（W5 の PR H）は詳細を 20 件まとめて叩くので、1 画面で 12 秒の DB
時間になる（W5 プラン §12 の 151）。

**数え方**：**貸出と返却の両方が観測できた格子点だけ**を数える（`features/profile.py` の
`usable_points` と同じ規律）。片方だけの点を数えると 2 つの平均が別の母数に乗る。
**観測が 1 度も無かった時間帯は行を作らない**（0 を入れると「0 台だった」に見える）。

### 4.17 `model_daily_metrics` — 配った確率の日次成績（0050）

```sql
create table public.model_daily_metrics (
  model_version text, metric_date date,   -- **JST の暦日**（generated_at が属する日）
  system_id text, target text,            -- 'bike' | 'dock'
  h_min smallint, bucket text,            -- バケツは 0 / 1 / 2 / 3-5 / 6-10 / 11+ と「全体」
  n integer, positives real,
  brier real, log_loss real, ece real, ece_uniform real,
  brier_b0 real, skill_vs_b0 real,        -- 参照は **B0（持続）**。測れなければ NULL
  primary key (model_version, metric_date, system_id, target, h_min, bucket)
);
```

**GitHub Actions**（`evaluate-daily.yml`、06:40 JST）が**前日ぶんを 1 回で入れる**。
読むのは `forecast-log/`（1 サイクル 1 ファイル）と `gbfs-parquet` の実測で、
**ラベルも除外も学習と同じ関数**（`features/labels.py`・`features/exclude.py`）を通る。

**Vercel Cron ではない。** 実測の山が **2.26 GB** で枠（300 秒・2 GB）に入らず、
2026-09-17・18 の 2 回とも `FUNCTION_INVOCATION_FAILED` で死んだ（W5 プラン §12 の 171、
開発プラン §15 の D-26）。**`GET /ml/evaluate` は消してある。**

**測り直しは `--date YYYY-MM-DD`**（JST の暦日。`workflow_dispatch` の `date` 入力）。
主キーで衝突させるので、同じ日を何度測っても行は増えない。

**読み取りは並行**（`io/fanout.py`、`IO_WORKERS = 16`）。1 日ぶんは 2 システムで
**予測ログ 576 件・84 MB**に実測 58 件が加わり、直列だと 686 往復ぶん待つ
（実測 353 秒 → 77 秒。同 169）。

**全数であって標本ではない。** 配った全ポート × 全サイクルを数えるので抽出の重みが無い。
**オフラインの報告書と比べるときは「重み付き」のほう**と並べる——重みは「標本から母集団を
推定する」ためのもので、**その推定値と全数の値が同じものを指す**（W5 プラン §12 の 165）。

**水平ごとに 1 行。** 全水平をまとめた値は `n` で重み付けして足せば出る（Brier も log loss も
陽性率も行の平均だから）。**ECE だけは足せない**——が、ECE は水平ごとに見るものである。

| | 見込み |
|---|---|
| 行 | 1 日 1 版あたり **280**（2 システム × 2 ターゲット × 10 水平 × 7 バケツ） |
| 1 年 | 約 10 万行・**10 MB 未満**。**保持の規則は置かない**（配った版の成績を消さない） |

**`model_versions` への外部キーは意図したもの**：**成績の残っている版は消せない。**

### 4.18 `station_trend` — ポートの「ふだんの傾向」（0059）

```sql
create table public.station_trend (
  system_id text, station_id text,
  profile_date date,          -- 作ったプロファイルの JST 暦日（28 日の窓の最後の日）
  p_bike_x1000 smallint[],    -- 72 個。借りられる確率 × 1000。出せない時間は NULL
  p_dock_x1000 smallint[],    -- 72 個。返せる確率 × 1000
  n_days smallint[],          -- 72 個。その時間の日数（15 分枠 4 つの最小）
  updated_at timestamptz,
  primary key (system_id, station_id)
);
```

**予測ではない。** いまの台数を見ない、過去 28 日の統計を校正したもので、来週の水曜も再来週の
水曜も同じ数になる。画面では「ふだんの傾向」と書き、版の日付を添える（W9-06）。

**72 個の並びは「曜日種別 × 0〜23 時」**で、曜日種別は **`sat`・`sun_holiday`・`weekday` の順**
（`sorted()` の並び。§4.8 の `dow_type` の表の並びではない）。添字は「番号 × 24 ＋ 時」で、
Python（`features/calendar.py` の `DOW_TYPE_ORDER`）と TypeScript（`packages/shared` の
`DOW_TYPE_ORDER`）が **`fixtures/trend/layout_golden.json` で突き合わせてある**。

| 欄 | 作り方 |
|---|---|
| 1 時間の率 | `daily.parquet`（§7.5）の 28 日の和を 1 時間に畳む——**15 分枠 4 つの「ある」点の和 ÷ 点の和**。`profile.parquet` を畳んだものと同じ（10-31 の版で全 157.8 万セルが一致） |
| `n_days` | 4 枠の日数の最小。**格子点の無い枠は最小に入れない**（無い時間だけが 0）。**配る側の下限**（平日 3 日・土日祝 4 日。§7.5）に届かない時間は確率が NULL |
| 確率 | 系統 × ターゲットごとの**校正**：ロジスティック `sigmoid(a + b·logit(1 時間の率) + c·logit(ポートの平均))` を**平日と土日祝で分け**、単調な補正（PAV）を重ねる。当てはめは「2 日前の版 → その日の答え（日次の全格子点）」の 7 日 |
| 出す組 | **同じ作り方を 7 日前にずらして測り、ECE（等頻度 15）< 0.03 かつポートの平均より Brier が小さい組だけ**（W9-04）。届かない組は、その系統のその配列が 72 個とも NULL |

**書くのは `build_trend`**（GitHub Actions の `build-features.yml`。00:40 JST の回、来なかった・
落ちた日は 06:00 の回）。毎日**全行を書き直す**（約 2.2 万行・13 MB）。**消さない**：28 日の観測が
途切れたポートの行は残り、古さは `profile_date` で読む（`station_capacity_est` と同じ）。
`job_runs` の `build_trend` の `detail` に、組ごとの係数・門の ECE と Brier（`ece_by_day` は
到着の日ごと）・写した行の数が残る。

## 5. 公開ビュー（`/v1` が読む唯一の面）

匿名ロールに権限があるのは**この 4 つだけ**（0046 で `v1_station_hourly` を足した）。基底テーブルには一切手が届かない（pgTAP `0010_public_views.sql` が固定する。**数だけでなく名前も**——1 枚消して 1 枚足したときに素通りしないため）。**列の一覧も pgTAP が固定している**（`columns_are`）。読む側は `select *` をせず列を並べるので（`apps/web/lib/api/view-query.ts`）、片方だけ変えると実行時まで気づけない。

### 5.1 `v1_stations_current`

**内部の約束をビューの外に出さない**ように変換してある。**この変換はビュー側で行っているので、どの経路から読んでも同じ意味になる。**

| ビューの列 | 元 | 変換 |
|---|---|---|
| `bikes` / `docks` | `station_status_latest` | **`-1` → NULL** |
| `is_installed` / `is_renting` / `is_returning` | `flags` | ビット和を真偽値 3 つに開く。**`flags < 0` なら NULL** |
| `name` / `lat` / `lon` | `station_attributes`（`valid_to is null`） | **`left join`。属性が無ければ NULL で返す**（新しいポートは最大 1 日属性を持たない） |
| `capacity` | 同上 | **固定のラック数を持つシステムだけ返す。`capacity_is_dynamic` の系統は NULL**（0035） |
| `capacity_est` / `capacity_days` | `station_capacity_est`（§4.15） | **`left join`。まだ写していなければ NULL**（0045）。**`capacity` と混ぜない**——片方は宣言、片方は実測である |
| `is_present` / `last_changed_at` | `station_status_latest` | そのまま |
| `forecast_horizons_min` / `forecast_p_bike_x1000` / `forecast_p_dock_x1000` / `forecast_confidence` / `forecast_base_observed_at` / `forecast_model_version` / `forecast_generated_at` | `station_forecasts` | **`left join`。予測が無ければ 7 列とも NULL**（0033・0034） |

除外：`geo_suspect` のポート、`is_active = false` のシステム。

**`capacity` は「固定のラック数」を意味する列である**（0035。W4 プラン §12 の 115）。ドコモの公開値は日次同期の瞬間の `bikes + docks` が凍結されたもので（§4.3）、そのまま渡すと「容量 5・借りられる 12」という矛盾が画面に出る（実測で 628 ポート・ドコモの 10.8%）。**ビューが NULL にして外に出さない**。`-1` を NULL に、`flags` を真偽値に開いているのと同じ理由である。**基底テーブル（`station_attributes.capacity`）の値は消していない**ので、学習側はそちらを読む。ポートの大きさは **`capacity_est`** が答える（前日までの 7 日の `max(bikes + docks)`。**2026-09-13 からビューに載っている**。§4.15・W5-14）。

**`capacity_unbounded`（`/v1` の応答だけ。ビューの列ではない）**：宣言の容量・空き枠・推定容量のどれかが番兵の大きさ（`UNBOUNDED_CAPACITY_MIN` ＝ 1000 以上）なら真（W7 プランの W7-05、2026-10 の PR C）。**判定は `/v1` の 1 か所**（`packages/shared` の `isCapacityUnbounded`。`apps/web/lib/api/station-row.ts` の `toStation` が添える）で、**数は消さずに返す**。3 つとも見るのは、拾える数が系統で違うから：HELLO の 26 ポートは宣言の容量 1000（空き枠は 945〜999 で届かない）、ドコモの 4161 は空き枠 32767、5753 は推定容量 9999（ドコモはこのビューの `capacity` が NULL）。それ以外の最大は宣言の容量 116・空き枠 93（ドコモ）・推定容量 126（ドコモ）で、はっきり分かれる（2026-10-20 の本番）。画面は真のとき、空き枠と容量の数の代わりに「上限なし」と出す（iOS の `StationDetail`）。**現在値の規則が先**で、鮮度切れ・返却停止・未観測の空き枠は「—」のまま。容量の欄は系統によらず「上限なし」で、理由の注記を添える（ドコモの「上の 2 つの数の合計」の注記は、空き枠が「上限なし」では成り立たない）。**欄が無い応答（PR C より前）は偽として読む。**

**予測の鮮度はビューで切らない**（0033）。「何秒より古ければ出さないか」は `packages/shared/src/constants.ts` の `FORECAST_STALE_AFTER_S`（900 秒）が持っており、SQL にも 900 を書くと正が 2 つになる。現在値の `stale` 判定も TypeScript 側（`freshness.ts`）にあって iOS と共有しているので、揃えてある。**ビューは `base_observed_at` をそのまま渡し、切るかどうかは読む側が決める。**

**予測の時刻には 2 つある。取り違えない**（0034。W4 プラン §12 の 114）。

| 列 | 意味 | 使い道 |
|---|---|---|
| `forecast_base_observed_at` | その予測が**どの観測に基づくか**（台数の観測時刻。**格子の時刻までに取り込んだ最新の観測**。D-48） | **鮮度の判定**。`FORECAST_STALE_AFTER_S`（900 秒）より古ければ出さない |
| `forecast_generated_at` | 推論を**回した時刻** | **水平の起点**。`p_*_x1000[i]` が指すのは「これ ＋ `horizons_min[i]` 分後」 |

`jobs/infer.py` は推論時刻（`now`）で標本を作る（`minute_of_day` は `now`、`dow_type` は `now + horizon`）ので、**水平は `generated_at` から数える**。`base_observed_at` から数えると、その差（推論の所要ぶん）だけずれる。読む側は `in_min ＋（いま − generated_at）` の位置で補間する。

**予測の付くポートの割合（2026-09-09 05:00 UTC 実測）**：HELLO 14,801 / 14,928（**99.15%**）、ドコモ 5,798 / 5,822（**99.59%**）。付かないのは、貸出も返却も止まっている・観測が `-1`・成果物に無いポートで、**行は返り台数は出る**（W4-02）。

**`lat` / `lon` は NULL になりうる**（属性が未着、または失効）。**bbox で引けば範囲比較で自然に外れるが、ID で引くと出てくる**（`/v1/trip-check`）。実測（2026-09-11、本番）で**座標の無いポートは 10 件**あり、**うち 1 件は予測を持っていた**——「座標が無い＝予測も無い」ではない（W4 プラン §12 の 129）。読む側は `hasLocation` で明示的に外す。

### 5.2 `v1_feeds`

`system_id` / `display_name` / `expected_cadence_s` / `poll_interval_s` / `capacity_is_dynamic` / `last_observed_at` / `forecast_model_version` / `forecast_generated_at`。稼働中のシステムのみ。**鮮度はフィード単位の値**なので、ポート単位のビューには入れていない。**`display_name` は画面に出す名前で、アプリは持たない**——`systems` の値を変えると、公開中のアプリの画面の名前もその時に変わる（0071。§4.1）。

**`forecast_model_version` / `forecast_generated_at` は `inference_log` から引く**（0033）。`station_forecasts` から取ると版を知るのに 2 万行を走査することになるが、`inference_log` なら `id` の降順に 1 行見るだけで済む。**`status = 'ok'` の最新行**を使い、失敗した回と実行中の回は数えない。1 度も成功していなければ NULL（W2 からの意味を変えない）。

### 5.3 `v1_station_hourly`

`system_id` / `station_id` / `hour_start` / `n` / `bikes_mean` / `docks_mean`。**稼働中の
システムのみ**（`v1_stations_current` と同じ約束）。`station_hourly`（§4.16）を素直に
写したもので、**直近 26 時間**しか持たない。

**観測の無かった時間帯は行が無い。** 読む側（`/v1/stations/{system}/{station_id}`）は
24 時間で切って最大 24 件を返し、**穴はそのまま穴として渡す**。

### 5.4 `v1_station_neighbors`

`system_id` / `station_id` / `nb_system_id` / `nb_station_id` / `distance_m` / `same_system`。**稼働中のシステムどうしの組だけ**（どちら側が停止していても落とす）。`station_neighbors` を素直に写したもので、日次の `rebuild_station_neighbors` が全置換する。

**片方向の行を両向きぶん持つ**ので、`station_id` で絞れば「そのポートの近傍」がそのまま出る。

**絞り込みはビューに焼き付けていない**（0039、W4-26）。`distance_m <= 400` も `same_system` も「今日の `/v1/trip-check` の都合」であって、近傍という事実の性質ではない。**絞るのは問い合わせ側**（`apps/web/lib/api/view-query.ts` の `neighborFilters`）で、`v1_stations_current` が bbox を焼き付けていないのと同じ形である。

**なぜ bbox で代用しなかったか**：座標から距離を出し直すことになり、**距離の実装が SQL（`rebuild_station_neighbors`）と TypeScript の 2 つ**になる。同じ 2 点に別の距離を出す状態を作らない。

### 5.5 低ズームのセル（ビューではなく関数。0049）

**`/v1/stations` は矩形の辺で 2 通りの答えを返す**（W5 の PR E、契約 25）。**0.08 度を超えたらポートではなく格子のセル**で、どちらを返したかは応答の `aggregation` に書く。

| 辺（丸めた後） | 返すもの | 刻み | 実測（東京駅中心） |
|---|---|---|---|
| ≤ 0.08 度 | ポート | — | 0.02 度で 49 件 |
| 0.08〜0.25 度 | **セル** | 0.01 度 | 0.10 度：1,091 ポート → **108 セル** |
| 0.25〜0.5 度 | **セル** | 0.05 度 | 0.50 度：8,805 ポート → **94 セル** |

**辺は格子の数で比べる**（W6 の PR I、W6 プランの所見 205）。丸めた後の辺を度のまま引き算すると端数が乗り（経度 139.84 − 139.76 ＝ 0.0800000000000125）、**ちょうど 8 格子の矩形がセルに落ちていた**（経度 139 度台の 56%）。いまは **8 格子まではポート、9 格子からセル**（0.25 度の段も同じ比べ方）。**iOS は丸めた後の長辺が 8 格子を超える矩形を要求せず**、セルが返っても拡大の案内に落とす（W6 の契約 41）。

**ビューにしていないのは、刻みを引数で受けるため。** 同じビューに 2 つの粒度を持たせると、読む側がどちらを読んでいるか分からなくなる。実体は §6 の `v1_station_cells`。

**セルの値の約束**：

- `bikes` / `docks` は**観測のあるポートだけ**の合計（`is_present` でない行は、値がいつのものか分からない）
- `p_bike` / `p_dock` は**そのセルの最大**（平均ではない。W5-12）。**上限である**——「水平ごとの最大を取った曲線」を補間するので、隣り合う水平で最大のポートが入れ替わるセルでは真の最大よりわずかに大きい（実測で **89.25% のセルは誤差 0、残りの上界も 0.7 ポイント**）
- `confidence` は**セルの最大**（値も最大なので揃える）
- `stale` は**セルの中に 1 つでも「値をいつのものと言えないポート」があれば true**（フィード全体の鮮度とは別）

### 5.6 `v1_station_trend`

`system_id` / `station_id` / `profile_date` / `p_bike_x1000` / `p_dock_x1000`。**稼働中のシステムのみ**。
`station_trend`（§4.18）を写したもので、**`n_days` は出さない**（画面に要らない）。

**7 日 × 24 時間は `/v1` が組む**（`apps/web/lib/api/station-trend.ts`）。`/v1/stations/{system}/{station_id}`
の `trend` は `{ profile_date, days: [{ date, dow_type, p_bike: [24], p_dock: [24] }] × 7 }`：

- **今日（JST）から 7 日**。今日の過ぎた時間も返す（ヒートマップの形を揃える）
- **その日の曜日種別は暦で決める**（`packages/shared` の `dayType` → `dowType`。祝日は `sun_holiday`、
  土曜の祝日も `sun_holiday`）。祝日は `v1_holidays`（§5.7）から 7 日ぶんだけ読む
- 確率は 0〜1（×1000 を 1000 で割る）。**出せない時間は null**（0 に写さない）
- **行が無い、または版が `TREND_MAX_AGE_DAYS`（7 日）より古ければ `trend` は null**

### 5.7 `v1_holidays`

`holiday_date` だけ。`jp_holidays`（§4.8）を写したもので、**年末年始とお盆は入っていない**
（暦の規則なので読む側の `dayType` が持つ）。祝日は公開の情報で、出典の表示は `attribution.ts` の
`cao-holidays`。

---

## 6. RPC 関数（PostgREST から呼ぶ）

`service_role` だけが実行できる。匿名からは呼べない。

| 関数 | 役割 |
|---|---|
| `begin_fetch(system_id, min_interval_s)` | 取得の開始を宣言し、二重起動を抑止。前回の `etag` / `observed_at` を返す |
| `ingest_snapshot(...)` | **スナップショットの取り込み。台帳の採番・配列の組み立て・`station_status_latest` と `feed_state` の更新を 1 トランザクションで行う** |
| `finish_fetch(system_id, log)` | 取得の記録（`feed_fetch_log`） |
| `upsert_station_attributes(system_id, fetched_at, rows)` | 属性の SCD2 更新 |
| `job_started(name)` / `job_finished(id, status, detail)` | ジョブの記録 |
| `weather_grid_cells(lat_step, lon_step)` | ポートが分布する気象格子を返す |
| `snapshot_partition_exists(at)` | 再構築スクリプトの事前確認 |
| `watchdog_collect()` / `monitor_feeds()` / `run_maintenance(keep_days)` / `refresh_station_activity()` / `compute_daily_quality(date)` | pg_cron が呼ぶ運用ジョブ |
| **`upsert_station_trend(rows)`** | **ふだんの傾向**（0059、W9 の PR B）。1 ポート 1 行で UPSERT し、**古い `profile_date` では上書きしない**（戻り値は実際に書いた行の数）。72 個でない配列・0〜1000 の外は制約で弾く |
| **`upsert_model_daily_metrics(rows)`** | **配った確率の日次成績**（0050、W5 の PR L）。主キー `(版, 日, システム, ターゲット, 水平, バケツ)` で衝突させるので、**同じ日を 2 回測っても行は増えない** |
| **`v1_station_cells(west, south, east, north, cell_deg, system, fresh_after, horizons)`** | **低ズームの格子集約**（0049、W5 の PR E）。台数は**観測のあるポートだけ**の合計、確率は**水平ごとの最大を取った曲線**（補間はしない——呼ぶ側が `interpolateForecast` を通す）。`fresh_after` と `horizons` は**呼ぶ側が渡す**（規則の正は `packages/shared`） |

---

## 7. アーカイブのパス規約

**バケットは 5 つある。** 作り直せるかどうかが違うので、混ぜない（W3 プラン §12 の 106）。

| バケット | 中身 | Content-Type | 保持 | 作り直せるか |
|---|---|---|---|---|
| `gbfs-raw` | 生 gzip JSON | `application/gzip` | 無期限 | **一次ソース。作り直せない** |
| `weather-raw` | 天気予報の生 JSON | `application/gzip` | 無期限 | 同上（過去の予報は取り直せない） |
| `gbfs-parquet` | 学習用 Parquet ＋ 学習サンプル ＋ 参照スナップショット | `application/vnd.apache.parquet` | 無期限 | 生 JSON からも Postgres からも作り直せる |
| `models` | モデルの成果物 | `application/gzip` | 無期限 | **同じ版は二度と作れない**（当てはめの時点が違う）。**配信中（active・shadow）の版の名前では置けない**（W6-19） |
| **`forecast-log`** | **配った予測**（0042） | `application/vnd.apache.parquet` | **12 か月** | **作り直せるが高い**（決定的なモデル ＋ 保存済みの入力。**天気は 30 日で消える**） |

**`forecast-log` を `gbfs-parquet` に相乗りさせていない**のは、中身が同じ Parquet でも**寿命が違う**からである。混ぜると保持期間を別々に決められない（0027 が `models` で採ったのと同じ判断）。

**`allowed_mime_types` は絞ってある。** Content-Type を付けない実装を弾くためで、違う型を上げようとすると **HTTP 415** で止まる。

### 7.1 生 GBFS JSON（`gbfs-raw`、一次ソース）

```
{system_id}/{YYYY}/{MM}/{DD}/{feed}_{epoch_s}.json.gz     ← 日付は UTC
例: hellocycling/2026/09/08/station_status_1788828095.json.gz
```

- `epoch_s` は**フィードの `last_updated`**（取得時刻ではない）。同じ観測は同じパスに写る
- 中身は **ODPT から受信したバイト列そのもの**。パースして再直列化していない
- Content-Type は `application/gzip`
- 実測：**70 MB/日・1,354 オブジェクト/日**

### 7.2 天気予報（`weather-raw`）

```
{YYYY}/{MM}/{DD}/jma_msm_{hour_epoch}_{NN}.json.gz        ← 日付・時刻は UTC
例: 2026/09/08/jma_msm_1788825600_05.json.gz
```

- `hour_epoch` は**取得時刻を「時」に丸めた** epoch 秒。同じ時間内の再実行は同じパスに写る
- `NN` は分割番号（00〜05）。595 格子を 100 地点ずつ 6 分割
- 実測：**182 kB/時・4.4 MB/日**、1 時間あたり 6 ファイル（`forecast_days = 2` のとき）
- **2026-09-09 以降は `forecast_days = 3` に広げた**（W3 プラン §12 の 77）。**約 265 kB/時・6.4 MB/日**の見込み。ファイル数と分割の規約は変えていない

### 7.3 学習用 Parquet（`gbfs-parquet`）

```
{system_id}/date=YYYY-MM-DD/hour=HH/part.parquet          ← 日付・時刻は UTC
例: hellocycling/date=2026-09-07/hour=21/part.parquet
```

**列は 8 つ。順序も契約に含む**（`parquet-tools` で覗いたときに並びで意味が分かるように）。

| # | 列 | 型 | 意味 |
|---|---|---|---|
| 1 | `system_id` | string | |
| 2 | `station_id` | string | **`idx` は書かない**（再構築で変わり得るため） |
| 3 | `observed_at` | timestamp[ms, UTC] | フィードの `last_updated`。**提供側が名乗る観測時刻** |
| 4 | **`fetched_at`** | timestamp[ms, UTC] | **収集器が取り込みを終えた時刻。学習の as-of はこの列で切る**（§10.3） |
| 5–8 | `bikes` / `docks` / `flags` / `reported_age_s` | int16 | **`-1` は「観測されなかった」。0 と区別する** |

- ソート：`station_id, observed_at`。圧縮：zstd。区間：半開 `[hour, hour+1)`
- **列の数は読み方で変わる**（実測 2026-09-08、pyarrow 25.0.1）

  | 読み方 | 列数 | `date` / `hour` |
  |---|---|---|
  | `pq.read_table(1 ファイル)` | 8 | 付かない |
  | `ds.dataset(..., partitioning="hive")` | **10** | 付く（`date` は string、`hour` は **int32** でゼロ埋めが落ちる） |
  | `ds.dataset(..., partitioning="hive", schema=SCHEMA)` | **8** | **付かない**（明示スキーマがパーティション列より優先される） |

  **`date` / `hour` が要るなら `SCHEMA` に足した版を渡す。** どちらにせよ `observed_at` から導けるので、ふつうは要らない
- **配列長より外側の `idx` は行にしない**（未登録と欠損を混ぜない）
- 観測が 0 件の時間帯には**ファイルを置かない**
- 冪等：同じ時間帯を 2 回処理すると同じ行になる（実測ではバイト列まで一致した）
- 実測：**4.05 MB/日・1,047 万行/日**（1 時間あたり約 44 万行。`fetched_at` を足す前）

> **Parquet には `-1` がそのまま入っている**（ビューと違って NULL に開いていない）。学習ローダーが必ず落とすこと（§10.1）。

> **⚠️ 読むときは必ず明示スキーマを渡す。**
>
> ```python
> from bikechance_ml.jobs.snapshot_table import SCHEMA
> ds.dataset(root, format="parquet", partitioning="hive", schema=SCHEMA)
> ```
>
> スキーマを渡さないと、pyarrow は**最初に見つけたファイル**から推論する。列構成の違うファイルが混ざっていると**足りない列を黙って落とし、エラーも出ない**。しかも「最初」はディレクトリの列挙順なので**環境によって結果が変わる**（W2 プラン §14.3 の実測）。
>
> **列数で比べない。** 上表のとおり読み方で 8 にも 10 にもなる。**名前の集合で比べる。**
>
> **⚠️ 明示スキーマは「無い列を作る」ためのものではない。** 足りない列は**黙って null で埋まる**。`fetched_at` の無い古い形のファイルを読むと、as-of が全滅しているのに例外も警告も出ない（W3 プラン §12 の 97）。読む前に**ファイル自身の列**を確かめること。
>
> ```python
> from bikechance_ml.jobs.snapshot_table import read_table
> table = read_table(body, "hellocycling 2026-09-07T00Z")   # 違えば SchemaMismatchError
> ```
>
> **同じパスの中身が変わる**（畳み直し）ので、パスで引くだけのキャッシュも同じ罠を踏む。

> **`fetched_at` は 2026-09-08 に追加し、同じ変更で全期間（2026-09-06 06:00 UTC 以降の 47 時間）を畳み直した**（W3 プラン §5.4）。**列が混ざる期間は作っていない。** `n_stations` と `is_anomalous` は Parquet から導けるので足していない（`bikes >= 0` の行数、およびその割合が 0.5 未満か）。

**ファイルが無い理由は 2 つある。混同しない。**

| 理由 | 見分け方 |
|---|---|
| その時間に観測が無かった | `status_snapshots` にも行が無い |
| **まだ畳んでいない**（ジョブ稼働前・失敗・埋め戻し漏れ） | `status_snapshots` には行が在る |

**「パスが無い＝観測が無い」と読んではいけない。** 実際、2026-09-08 にこの文書を書きながら **15 時間ぶんの畳み忘れ**（毎時ジョブが動き出す前の期間）を見つけて埋め戻している。学習期間を切るときは **§13 の欠落検査を必ず走らせる。**

---

### 7.4 学習サンプル（`gbfs-parquet` の `features/`）

```
features/date=YYYY-MM-DD/part.parquet          ← 日付は **JST**（入力の Parquet は UTC）
例: features/date=2026-09-07/part.parquet
```

**1 日 1 ファイルで、両システムが 1 つに入る。** 近傍がシステムを跨ぐので（§4.10）、位置の割り当てを分けられない。`system_id` は列。

**列の正は `apps/ml/bikechance_ml/features/schema.py` の `SCHEMA`。** **76 列**（特徴量 68・キーとラベルと重み 8）。

**`feature_set` は v4**（2026-09-24〜）：**ポートプロファイルの 7 列が入った**（W5 プラン §6.10 の PR J1、開発プラン §6.3・D-27）。**引くのは前日の版**（§7.5。`profile.source_day`）の、**目標時刻のセル**である。**前日の版が無い日（2026-09-07）は 6 列が全行 NULL・`prof_n_days` が 0。** **v3 と混ぜて学習しない**——2026-09-07〜09-23 は **2026-09-24 に v4 で作り直した**（同 §6.10 の完了条件 5）。**いま `features/` に v3 の日は無い。**

**v5 の 14 列は、学習サンプルには無い**（開発プランの D-54、計画の §16.4 の案 A。2026-12-21〜）。`features/` は v4 のまま作り、森が行の上を歩く所（当てはめの学習と検証の行・比べる森・合成器の境目の測り・週次の試し・推論）で、`features/added_columns.py` の 1 か所が後ろに足す。**推論が足すのは、v5 の森を歩く周期だけ**（E5。`jobs/serving_columns.py`。v4 の森と B3 には、足す前の表を渡す）。**森の行列は v4 の 69 列の後ろに 14 列で 83 列**（`models/matrix.columns_for`）。v4 の森には前の 69 列だけを渡すので、並べて歩ける。

| 族 | 列 | 源（**基準の日の前日まで**。`prof_*` と同じ規則） | 中身 |
|---|---|---|---|
| FL（流れ） | `fl_mean_bikes_now`・`fl_dev_now`・`fl_drift` | 28 日のプロファイル | いまの枠のふだんの台数、いまの台数との差、到着の枠のふだんの台数との差 |
| | `fl_rent_h`・`fl_ret_h`・`fl_net_h` | 同上 | **いまの枠の次から到着の枠まで**（`(s0, s1]`）の貸出・返却の見込みと正味（返却 − 貸出）。枠ごとに 1 時間あたりの件数 × 0.25 時間を足す |
| | `fl_exp_bikes`・`fl_exp_docks` | 同上 | 到着の台数と空きの見込み（`bikes + 正味`・`docks − 正味`。0 で止める）。**単調制約 +1** |
| LG（長いプロファイル） | `lg_p_bike`・`lg_p_dock`・`lg_mean_bikes`・`lg_rentals_per_hour`・`lg_returns_per_hour` | **84 日**のプロファイル | `prof_*` の同じ名前の列の 84 日版（到着の枠・目標の日の曜日種別で引く） |
| | `lg_n_days` | 同上 | セルに寄与した日数。**データは 2026-09-07 からなので、古い日の行では 84 に届かない** |

- **欠けは 0 で埋めない**：セルが無ければ値は NaN（`lg_n_days` は 0）。いまのセルも流れの枠のセルも 1 つも無い行（新しいポートなど）は、流れと見込みの 5 列を NaN にする。流れの枠のうちセルの無い枠だけは 0 として足す
- **日をまたぐ行**（到着の枠が 96 以上）は、目標の日の曜日種別で引く（`profile.target_slot`。`prof_*` と同じ）
- **学習と推論で同じ値**：割り算は `profile.lookup_of_cells` の 1 か所で、日次の表の窓の和から作っても、版の表から引いても、ビット単位で同じ（`tests/test_added_columns.py` のゴールデン `expected_v5.csv`。推論が要る枠だけを読んで作った列は `tests/test_infer_v5.py`）
- 版の名前は `v5`（FL ＋ LG）。段 F で族を 1 つずつ測るときだけ `v5-fl`・`v5-lg`（§4.14）

- v3（2026-09-10）：**天気の 4 列が入った**（`precip_mm_now` / `precip_mm_target` / `temp_c` / `wind_kmh`。W4 プラン §6.4）。**天気アーカイブは 2026-09-07 15:17 UTC からなので、それより前のサンプルは 4 列とも NULL になる。**

- v2（2026-09-10）：列は増えていないが、**`minutes_since_last_change` に上限（180 分）が入った**（W4-10）。この列だけが**読み込んだ窓の長さで値が変わる**列で、25 時間読む学習と 3 時間読む推論で必ず食い違っていた

- v1（2026-09-09）：参照データを日次スナップショットから読むようにしたので `capacity` / `fill_ratio` / `is_over_capacity` / `nb_fill_ratio_mean_500m` の値が変わる（W3 プラン §14.6）
- **推論も同じ 68 列を作る**（W4 の PR C・PR D、W5 の PR J1）。出力は `SERVING_SCHEMA` の 72 列（76 から `y_bike` / `y_dock` / `weight` / `stratum` を抜いたもの）で、**学習の 1 点と完全に一致する**ことをゴールデンで固定している（`tests/test_features_parity.py`。**プロファイルを渡したときも渡さないときも**）。**ただし推論は J2 までプロファイルを渡さない**ので、配信の `prof_*` は NULL と 0 である（W5 プラン §9 の契約 29：`prof_*` を使うモデルは J2 まで配らない）

| 群 | 数 | 中身 |
|---|---|---|
| キー | 4 | `system_id`・`station_id`・`t`（基準時刻、UTC で持つ）・`h_min` |
| ラベル | 2 | `y_bike`・`y_dock` |
| 抽出 | 3 | `weight`・`stratum`・`feature_set` |
| 暦 | 13 | `minute_of_day` とその sin/cos、`dow`、`day_type`、`dow_type`、祝日まわり、`target_*` |
| ポート静的 | 9 | `lat`/`lon`、`pref_code`/`muni_code`、`region_id`、`is_charging_station`、`station_age_days`、`capacity`、`urban_density_500m` |
| 現在状態 | 7 | `bikes`・`docks`・`gap`・`fill_ratio`・`is_over_capacity`・`staleness_s`・`feed_delay_s` |
| ラグとトレンド | 11 | `bikes_lag_{5,10,15,30,60}`・`delta_{15,30,60}`・`roll_{mean,min,max}_60` |
| 流量 | 4 | `rentals_60`・`returns_60`・`n_changes_60`・`minutes_since_last_change` |
| 同時刻履歴 | 3 | `bikes_same_time_1d`・`y_bike_same_time_1d`・`y_dock_same_time_1d` |
| 近傍 | 9 | `nb_count_*`・`nb_bikes_sum_*`・`nb_docks_sum_*`・`nb_n_empty_500m`・`nb_fill_ratio_mean_500m` |
| **天気** | **4** | **`precip_mm_now`**（`t` を含む 1 時間帯の降水量 mm）・**`precip_mm_target`**（`t + h` を含む 1 時間帯。**水平で変わる唯一の天気列**）・**`temp_c`**（`t` に最も近い毎正時の瞬時値）・**`wind_kmh`**（同、**km/h**） |
| **プロファイル**（v4） | **7** | **目標時刻のセル `(ポート, 目標の曜日種別, 目標の 15 分枠)` を前日の版（§7.5）から引く**。`prof_p_bike` / `prof_p_dock`（`n_bike_ok / n`・`n_dock_ok / n`。**B2 の率そのもの**で、休止した点も分母に入る）・`prof_mean_bikes` / `prof_std_bikes`（`sum_bikes / n`・`sqrt(max(sum_bikes_sq / n − 平均², 0))`）・`prof_rentals_per_hour` / `prof_returns_per_hour`（**60 分の窓の和を `n` で割る**ので 1 時間あたり。引くのは枠）・**`prof_n_days`**（セルに寄与した日数。**NULL にしない**——0 が「履歴が無い」）。**セルが無ければ 6 列は NULL**。水平で値が変わる（目標時刻が動くので引くセルが変わる） |

**as-of の規則**（開発プラン §6.2、W3 プラン §9.3）

| 用途 | 切り方 |
|---|---|
| 特徴量（水準・ラグ・同時刻履歴） | **`fetched_at <= t`** のうち `observed_at` が最大。`t − observed_at > 600 秒`なら欠損 |
| ラベル | **`observed_at <= t + h`** のうち最大。`fetched_at` では切らない |
| 流量 | **フィード本来の周期**で計算し、その結果を `t` に as-of する |

> **`feed_delay_s` は HELLO でほぼ定数（201〜209 秒、中央 206）。** 公開周期 300 秒とグリッド 5 分の位相がほぼ固定なので、どの基準時刻でも「1 つ前の公開」を指す。**水平 5 分は観測から見れば実質 8.4 分先である。** ドコモは 30〜183 秒（中央 69）に散る（W3 プラン §12 の 98）。

**除外**（`t` 時点で判定できるものだけ。§10.1）：`t` または `t+h` の as-of が無い / 600 秒より古い / 値が `-1` / `t` 時点で運用停止 / 実在しないポート（ドコモ `5753`）/ **衝突**（`as-of(t+h)` が `as-of(t)` と同じ観測。実測 0 件）。

**抽出と重み**：行（`(ポート, 基準時刻, 水平)`）ごとに一様乱数を **1 回**引き、**`SAMPLE_RATE = 1%` の内側なら採る**。重みは `1/抽出率` ＝ **100 で一定**、`stratum` は `uniform` の 1 種類。乱数は `(日付, system_id, station_id)` の blake2b から splitmix64 で導く**決定的な値**で、2 回作れば同じ行が出る。

> ~~**2026-09-15 までの日は層化してある**~~ → **2026-09-24 の作り直し（v4）で全日が一様になった**（層化だった日の行は約 205 万 → 58〜60 万）。以下は作り直す前の記録である。**2026-09-15 までの日は層化してあった**（`bikes(t) <= 2` または `docks(t) <= 2` を 4%、それ以外を 1%。重みは 25 と 100、`stratum` は `tight` と `uniform`）。**2026-09-16 に一様へ変えた**——母集団の 84.3% が「難所」で、層化が同じ行数の一様抽出より多く取れる難所は +13.3% しかなかったため（W5 プラン §6.9 の PR I、開発プラン §15 の D-25）。**列の意味は変えていない**ので、新旧の日を混ぜて読んでも重み付きの推定は不偏のままである。

> **難所は実測で 83.9%**（HELLO 86.9%・ドコモ 76.5%）。**層化はほとんど効いていない**が、重みは厳密なままである（W3 プラン §12 の 99）。閾値の見直しは W4。

**実測（2026-09-07、`feature_set = v0`）**

| | 値 |
|---|---|
| 母集団（ポート × 288 点 × 10 水平） | 59,745,600 |
| 除外を通った | 58,348,946 |
| 出力 | **2,053,383 行 / 34.8 MB**（HELLO 1,505,480・ドコモ 547,903） |
| 重みの総和 | 58,368,375（母集団に対し ＋0.033%） |
| 作るのにかかる時間 | 68.6 秒（最大メモリ 1,065 MB） |

**NULL の多い列**（実測。**意味のある NULL である**）

| 列 | NULL | 理由 |
|---|---|---|
| `region_id` | 73.3% | HELLO には無い |
| `bikes_same_time_1d` | 66.4% | 1 日前の観測がまだ無い（収集開始が 2026-09-06 20:07 JST） |
| `minutes_since_last_change` | 34.6%（**v1 まで**） | v2 からは**上限 180 分に張り付く**ので NULL は「観測が 2 つ未満」だけになる（W4 プラン §4 の W4-10） |
| `pref_code` / `muni_code` / `gap` / `staleness_s` / `is_charging_station` | 26.7% | ドコモには無い |
| `nb_fill_ratio_mean_500m` | 10.3% | 500 m に近傍が無い（§4.10 の 10.2% と一致） |
| `prof_*` の 6 列（v4） | **2026-09-07 は 100%**、2026-09-23 は **0.01%**（58 行） | 前日の版が無い日は全行。在る日は、その曜日種別・その枠をまだ観測していないセル（新しいポート、初めての土曜など）。**`prof_n_days` は NULL にならず 0** |

**作り方**

```
cd apps/ml && ./.venv/bin/python -m bikechance_ml.jobs.build_features \
    --date 2026-09-07 --cache .cache/parquet --out /tmp/features.parquet
```

`--upload` を付けると Storage に置く。**`--cache` のファイルは形を確かめてから使う**（畳み直しで同じパスの中身が変わるため。W3 プラン §12 の 97）。

### 7.5 ポートプロファイル（`gbfs-parquet` の `profiles/`）

```
profiles/date=YYYY-MM-DD/daily.parquet     ← その日ぶんの素の集計
profiles/date=YYYY-MM-DD/profile.parquet   ← 直近 28 日の累計（読むのはこちら）
profiles/date=YYYY-MM-DD/long.parquet      ← 直近 84 日の累計（v5 の LG の列。E4、2026-12-25〜）
```

**「このポートの、この曜日種別の、この 15 分枠は、ふだんどうか」を数えた表。** 日付は **JST の暦日**（参照スナップショットと同じ）。

**これは気候値（B2）と同じ量である**（W5-01）。開発プラン §6.3 の `prof_p_bike` と §7.1 の B2 は同じセルを別の名前で呼んでいるので、**表を 1 つにして両方がそこから引く**。

| 列 | 型 | 意味 |
|---|---|---|
| `system_id` / `station_id` | `string` | |
| `dow_type` | `string` | `weekday` / `sat` / `sun_holiday`。**`daily` はその日の 1 種別だけ** |
| `slot15` | `int16` | 15 分枠（0〜95）。**B2 の `slot15` と同じ切り方** |
| `n_days` | `int16` | **`profile` にだけ在る。** セルに寄与した日数 |
| `n` | `int16` | 数えた 5 分格子点。**`daily` は最大 3**（288 ÷ 96） |
| `n_suspended` | `int16` | そのうち貸出も返却も止まっていた点 |
| `n_bike_ok` / `n_dock_ok` | `int16` | `y_bike` / `y_dock` が 1 だった点（`features/labels.py` と同じ式） |
| `sum_bikes` / `sum_bikes_sq` | `int32` | `prof_mean_bikes` / `prof_std_bikes` の材料 |
| `sum_rentals_60` / `sum_returns_60` | `int32` | **60 分の移動窓の合計の和**。`n` で割ると `prof_rentals_per_hour` |

**割らずに和で持つ。** 率にすると 28 日ぶんを足せなくなるし、**分母の取り方を先に決めてしまう**（休止した時間を分母に入れるかは読む側の判断。既定は `n_bike_ok / n`）。

**読むのは基準時刻の前日の版**（`features/profile.source_day`）。開発プラン §6.2 のリーク防止で、参照スナップショットとまったく同じ規則である。**v4 の特徴量（§7.4 の `prof_*`）もここから引く**——B2 と同じセル・同じ枠の規則（`profile.target_slot`）で、`prof_p_*` と B2 の率は**ビット単位で一致する**ことを検査で固定している（W5 の PR J1）。

**v5 の列（§7.4）は `daily` から作る**（D-54。2026-12-21〜）：当てはめは、学習サンプルの日 S ごとに、28 日の窓 `[S−28, S−1]` と 84 日の窓 `[S−84, S−1]` の `daily` を足す（`jobs/profile_days.py`・`features/profile_window.py`。日を進めるときは足して引くだけ）。**`profile.parquet` は 35 日で消えるが、`daily.parquet` は消さない**ので、古い日の行にも列を付けられる。無い `daily` は飛ばす（補わない。`n_days` に出る）。窓の和から作った 28 日の版は、置いてある `profile.parquet` とキー・日数・値がビット単位で同じ（2026-11-19・12-03・12-05・12-10 で確かめた。計画の E2）。

**`profile` は `daily` から作り直せる。** 窓の `daily`（28 日）を素直に足した版（`build_profiles --from-dailies`）が、転がして置いた版と**バイト単位で一致する**ことを本番の 3 日（2026-09-07・13・23）で確かめた（W5 の PR J1、開発プラン §15 の D-28）。

**作り方**：`profile(D) = profile(D-1) + daily(D) - daily(D-28)`。**読むのは 3 ファイルだけ**で、28 日ぶんを毎日読み直さない（`capacity_daily_max` と同じ持ち回り）。

**実測**（2026-09-07〜09-12、本番の毎時 Parquet から）：

| | 値 |
|---|---:|
| 1 日のセル数 | 約 **199 万**（20,800 ポート × 96 枠、被覆 99.7%） |
| `daily.parquet` | **1.5〜2.2 MB/日** |
| `profile.parquet` | 1.5 MB（1 日目）→ **7.85 MB**（6 日・2 曜日種別） |
| 28 日・3 種別での見込み | **12〜15 MB/日** |
| 所要 | 13〜20 秒、ピーク **1.01 GB** |
| **2 日目に下限を満たすセル** | **99.72%**（抽出した `features/` からだと 44.35%） |

> **2026-09-23 に下限を 2 → 3 日にした**（開発プラン §15 の D-30）。上の 99.72% は下限 2 のときの実測で、**いまはセルが使えるのは 3 日目から**である。**2 日ぶんの B2 は配らないほうが当たっていた**（W5 プラン §12 の 177）。下限の持ち主は読む側（`baselines/climatology.py` の `MIN_CELL_DAYS`）1 か所で、プロファイルは切らずに `n_days` を持つ。
>
> **2026-09-25 から、配る側の下限は曜日種別ごと**（`climatology.SERVE_DAYS`。W6 の PR A、D-37）。**平日は 3 日、土日祝は 4 日**（~~9/28 に 9/27 の実測で 3・4・5・配らない から選ぶ~~ → **9/28 に K ＝ 4 と決めた**。W6 プラン §6.1。9/27 の行で 3 日の B2 は効かなかった）。学習の行はどれも 1 日低い（平日 2・土日祝 3）。**当てはめ直し #1（9/29 の `baseline-b3-v0-20260928`）から効く**——日曜・祝日（6 日）は配り、土曜（3 日）は 10/6 の #2 から。`build_profiles` の要約（`job_runs.detail`）の使えるセルもこの形で数え、鍵は `min_days`（整数）から **`serve_days`**（曜日種別 → 日数か `null`）に変わった。**配らない種別の `usable` は、厚くても 0 が正しい**（厚さは `by_dow_type` の `days_max` で見る）。

**`profile.parquet` のファイルの形（W5 の契約 28。W6 の PR C のマージの後に作った版から）**：配信（W6 の PR D）は周期ごとに要る 7〜8 行群だけを Range 要求で取るので、**並びと行群と書き方が下りを決める**。崩れても例外は出ず、下りが黙って 10 倍になる。

| | 決め | 理由 |
|---|---|---|
| 並び | **`dow_type, slot15, system_id, station_id`**（`profile.PROFILE_ORDER`） | 1 周期が要るセルを固める。前の並び（ポートが先）では、どの行群も全枠を含み、絞っても全部を落とす |
| 行群 | **1 行群 ＝ 1 つの `(dow_type, slot15)`**（最大 288。**行数ではなく鍵の変わり目で切る**） | セルの数は枠ごとに揃っていない。行数で切ると境目がずれ、1 周期が触る行群が増える |
| 統計 | **`dow_type`・`slot15` にだけ書く** | 配信はこの 2 列の最小と最大で行群を選ぶ。ほかの列の統計は、周期ごとに読むフッタを太らせるだけ（359 → 263 KB） |
| `station_id` | **辞書にせず差分（DELTA_BYTE_ARRAY）で書く** | 1 行群はほぼ全ポートを含むので、辞書だと行群ごとに約 2 万語を持ち直す（1 周期の 26%） |
| 圧縮 | zstd（ほかの Parquet と同じ） | 段を上げても 2% しか減らない |

**大きさ**（2026-09-26 の版で数えた。W6 プラン §13.9）：前の並びの 19.3 MB → **33.6 MB**。**配信の 1 周期の読みは中央 1.40 MB・最大 1.56 MB**（フッタを含む。上限 2 MB）。**平日の窓が厚いほど重く**、窓が満ちる（平日 20 日）と最大 約 1.73 MB の見込み。**読み手は並びにも書き方にも依存しない**（`Lookup`・`profile_climatology.cells` は鍵で引き、`summarize` は束ねる）ので、**前の並びで置いた版もそのまま読める**。ただし `build_profiles --from-dailies --compare` の**バイト一致は、新しい形で置いた版とだけ**成り立つ。`daily.parquet` は前のまま（推論は読まない）。

**配信の読み方（W6 の PR D）**：前日の版の**要る行群だけ**を Range 要求で読む（末尾 64 KiB → フッタの残り → 周期に要る 7〜8 行群）。**v5 の森を配る周期だけは、いまの枠から 180 分先の枠までの 13 行群**（FL の列が途中の枠を足すため。E5。`added_columns.short_cells`）。shadow だけが v5 なら、active の読みは 7〜8 行群のままで、残りの 5〜6 行群は配った後に読み足す（`serving_profiles.read_rest`）。**前の並びの版は末尾だけ読んで止める**（丸ごと落とさない）。応答は Cloudflare のキャッシュを通るので、応答を受け取るたびに ETag と大きさを最初の応答と比べ、揃わなければ 1 度だけ読み直す（W6 プランの所見 206）。

**作る時刻（W6 の PR C）**：`build-features.yml` が **1 日に 2 回**作る。**00:40 JST の回はプロファイルだけ**、**06:00 JST の回は学習サンプルと、まだ無ければプロファイル**。定時の回は **在れば作らず、`job_runs` にも残さない**（`--skip-if-exists`。有無は Storage の一覧で確かめる）。どちらの回も Actions の遅れで 2 時間前後遅れて始まる（W6 プランの所見 203）。**後に動く手順は `job_runs` の `ok` で始める。**

**`profile.parquet` は 35 日で消す**（D-28 の ③、W8 の PR D）：00:40 の回の最後に `build_profiles --prune` が、**35 日を越えた日の `profile.parquet` を古い順に 1 回 3 個まで**消す（記録は `job_runs` の `prune_profiles`）。**消すのは `profile.parquet` がまだ在ると確かめた日だけ**（W8 の PR H）：日付の階層は `daily.parquet` のために残るので、階層の名前だけで決めると消し終えた日で枠を使い切る（10/28 の定時の回は 09-07〜09-09 を狙って何も消さなかった）。新しい日から確かめ、**無い日が 3 日続いたら打ち切る**（消すのは古い順なので、その先は消し終えている。ふだんの回は 4 回の確かめで終わる）。記録の `found` はまだ在った日、`checked` は確かめた日の数。**`daily.parquet` は消さない**——`profile` は `daily` から作り直せる（`--from-dailies --compare` が本番の 3 日でバイト一致した。2026-09-24）。消した日の `profile` が要るとき（古い日の学習サンプルを作り直すなど）は、`--from-dailies` で作り直してから使う。

**84 日の表（`long.parquet`。E4、開発プランの D-54。2026-12-25 のマージから作る）**：v5 の森の LG の列（§7.4）の源。**列・並び・行群・書き方は `profile.parquet` とまったく同じ**（上の契約 28。`build_profiles.profile_bytes`）で、窓が 84 日（`D-83 … D`）なだけ。**毎時の観測は読まず、置いてある日次の表だけから作る**（`build_profiles --long`）：

- **作り方**：`long(D) = long(D-1) + daily(D) - daily(D-84)`（`profile.roll` をそのまま使う）。**前日の版が無ければ日次を 84 日足す**（`sum_from_dailies`）——最初の版と、作れなかった日の翌日（**その時に在る日次だけを足す**。作れなかった日は入らない）。**当日の `daily.parquet` が無ければ作らない**（足さずに置くと、84 日後に足していない日を引く）
- **日次をあとから置いた・作り直したら、最新の版を日次から足し直す**（`build_profiles --long --from-dailies --upload`。日付は既定の昨日）。転がした版は置いた時点の日次でできているので、あとから置いた日次は入らない。足し直さないと 84 日後の転がしが足していない日を引き、表が日次の和とずれたまま残る（当てはめは日次から和を作るので、森が学んだ値と配る値も食い違う。試験で固定した）。**読むのは最新の版だけ**なので、途中の版は直さない（35 日で消える）。`build-features.yml` を**日付を指定して手で起動した回は、この足し直しをする**（10 分）。昨日の日次がまだ無い時刻（00:40 の回の前）に起動すると、この段は落ちる
- **転がしても足しても同じバイト列**（試験で 84 日の境目と作れなかった日の後を固定した。本番の日次でも、12-17 の版から転がした 12-18 の版が、84 日を足した 12-18 の版とバイト単位で一致した。48,424,586 バイト、2026-12-22 に確かめた）。**当てはめ（E2。`jobs/profile_days.py`）が日次から作る LG の和と、この表から引く値はビット単位で同じ**（試験で固定）
- **型**：`n` は最大 252（1 日 3 × 84）、日数は 84 で、`int16` に収まる（本番の 09-26〜12-18 で `n` の最大 171・日数の最大 57（平日）・`sum_bikes_sq` の最大 169 万）。足し込みの型変換は溢れたら止まる
- **大きさと所要**（2026-12-22、本番の日次 09-26〜12-18 を手元の 8 GB の Mac で）：**649 万セル・48.4 MB**（28 日の表の 9/26 の版 33.6 MB の約 1.4 倍）。転がすと **11 秒**、84 日を足すと **10 分**（山はどちらも 6.1〜6.5 GB）。35 日ぶんで約 1.7 GB。**バケツ `gbfs-parquet` の 1 ファイルの上限（50 MiB。0017）の 92%**：11-29〜12-18 は、ポートが増えるにつれて 1 日約 2,800 セル（約 21 KB）太った。このままだと 2027 年の 5〜6 月に上限に届く。上限を上げるかは入賞の後に決める（`build_long_profiles` の `bytes` で見張れる）
- **作る時刻**：`build-features.yml` の**最後の段**（学習サンプル・28 日の表・ふだんの傾向の後。**28 日の表の段が通ったときだけ**、落ちても前の段を止めない）。1 日 2 回の起動の両方で試し、**定時の回は在れば作らず記録もしない**（`--skip-if-exists`）。手で起動した回は作り直す（**日付を指定した回は、昨日の版を日次から足し直す**。上）。**3 回まで試す**。足す回が長いので、ジョブの上限を 30 → 45 分にした
- **記録**：`job_runs` の **`build_long_profiles`**（`detail` は `date`・`carried`（転がしたか）・`expired`（引いた日。無ければ null）または `dailies`・`first_day`（足した日数と最初の日）・`from_dailies`（足し直しを頼まれた回だけ true）・`cells`・`days_max`（曜日種別ごとの日数の最大）・`bytes`）。失敗は `job_failed:build_long_profiles` で鳴る。**来なかった日を鳴らす行（`monitored_jobs`）は足していない**（翌日の回が日次を足して取り返す）。**日次の枠を起こす仕事（`dispatch_daily`）はこの表を待たない**（見るのは `build_profiles` の `ok`）
- **消す**：28 日の表と同じ **35 日**・1 回 3 個まで・00:40 の回だけ（`build_profiles --long --prune`、記録は **`prune_long_profiles`**）。`daily.parquet` と `profile.parquet` には触らない。**35 日より古い日の表は置かない**（掃除は新しい日から確かめ、無い日が 3 日続くと打ち切るので、窓の外に置いた表は見つけられない。手元に書き出すだけなら作れる）
- **確かめる**：`build_profiles --long --from-dailies --compare --date D` が、置いた版と 84 日を足した版をバイト単位で比べる（違えば終了コード 1）
- **読むのは推論**（E5。`jobs/serving_profiles.py` の `read_long`）：基準時刻の前日の版（`source_day`）の、到着の枠の 7〜8 行群。**v5 の森を歩く周期だけ**で、v4 の森だけの間は見に行かない。まだ無い朝は 1 つ古い版（28 日の表と同じ決まりで、別々に下がる）。**2 日とも無い・壊れている・引くセルがその系統のどのポートにも無いときは v5 の列を作らず、合成器は全セル B3**（契約 33。欠けのまま森を歩かない）。健全な版は、1 枠あたり HELLO 1.6 万・ドコモ 6.4 千ポートのセルを持つ（12-23 の版）
- **1 周期の下り**（2026-12-24 に本番の版と、手元で作った 12-23 の 84 日の表で測った。平日の昼と、土曜にまたがる金曜の夜）：いま（v4）は 28 日の表の 1.4〜1.7 MB。**v5 の森を配る周期**は 28 日の表 2.0〜2.5 MB ＋ 84 日の表 1.7〜1.9 MB で、2 系統 × 5 分毎なら月 **+40〜48 GB**（計画の §16.5 の見積りは +40〜50 GB）。**shadow だけが v5 の周期**は、いまの読みに 28 日の表の残り 0.9〜1.1 MB ＋ 84 日の表が加わる（1 周期 +2.6〜3.0 MB。shadow の 5 日で約 8 GB）

**前日の毎時 Parquet を 00:40 の回の後に埋め戻したら、`profile` を手で作り直す**：`build-features.yml` を日付つきで手で起動する（手で起動した回は在っても作り直す）。**転がしの鎖があるので、その後の日も古い日から順に**作り直す。前は 06:00 の回が拾っていたが、06:00 の回は在れば作らない。84 日の表は、日付を指定した回ごとに昨日の版を日次から足し直す（最後の回の足し直しで揃う）。

### 7.6 配った予測（`forecast-log`）

```
{system_id}/date=YYYY-MM-DD/hour=HH/{base_epoch_s}_{model_version}.parquet   ← 日付・時刻は UTC
例: hellocycling/date=2026-09-12/hour=14/1789224574_baseline-b3-v0-20260908.parquet
```

**1 サイクル 1 ファイル**（5 分毎 × 2 系統 ＝ **576 ファイル/日**）。**`features/` が JST なのに対し、ここは UTC** である——結合する相手が `gbfs-parquet` の実測だから（W4 プラン §6.8 の PR N）。

| 列 | 型 | 意味 |
|---|---|---|
| `station_id` | `string` | **昇順に並べて書く**（並びが圧縮に効く。実測 +24.7%） |
| `base_observed_at` | `string` | **結合の鍵。** ISO 8601・UTC。`station_forecasts` と同じ文字列 |
| `model_version` | `string` | `active` と `shadow` が同じ日に並ぶ |
| `horizons_min` | `list<int16>` | 配列の何番目が何分先か。**ファイル自身が言える** |
| `p_bike_x1000` / `p_dock_x1000` | `list<int16>` | 0〜1000。`station_forecasts` と同じ表現 |
| `confidence` | `int8` | 0〜3。信頼度で切った指標を出すために要る |

**定数は覚え書きではなく列に持つ。** 1 日ぶんを `concat_tables` した瞬間に覚え書きは消えるので、**どの行がどの基準時刻のものかが分からなくなる**。覚え書きに入れるのは**結合に使わないもの**だけ——`format_version` / `system_id` / `generated_at` / `feature_set`。

**実測**（2026-09-12 の 1 サイクル）：

| system | ポート | 1 サイクル | 1 日 | 1 年 |
|---|---:|---:|---:|---:|
| hellocycling | 14,851 | 92,978 B | 26.8 MB | 9.8 GB |
| docomo-cycle | 5,809 | 36,303 B | 10.5 MB | 3.8 GB |
| **合計** | 20,660 | **129,281 B** | **37.2 MB** | **13.6 GB** |

**書けなくても推論は落とさない**（W3-18）。成否は `inference_log.detail.forecast_log`（`"ok"` か `"failed:<例外の種類>"`）に残る。**試し打ち（`?model=`）は書かない**（W4-18）。

---

## 8. 天気予報の読み方

**ここは間違えやすいので独立させる。** 天気は「`t` 時点で入手できた**予報**」を使う決まりで、過去に遡って観測できない唯一の入力である。

### 8.1 ファイルの構造

最上位は**地点の配列**（1 ファイル 100 地点、最後の分割は端数）。

```json
[{
  "latitude": 36.05, "longitude": 136.1875, "elevation": 7.0,
  "timezone": "Asia/Tokyo", "utc_offset_seconds": 32400,
  "hourly": {
    "time": ["2026-09-08T00:00", "2026-09-08T01:00", ...],   ← 長さは可変（§8.2）
    "temperature_2m_jma_msm": [...],       "temperature_2m_best_match": [...],
    "precipitation_jma_msm": [...],        "precipitation_best_match": [...],
    "precipitation_probability_jma_msm": [...],  "precipitation_probability_best_match": [...],
    "wind_speed_10m_jma_msm": [...],       "wind_speed_10m_best_match": [...],
    "weather_code_jma_msm": [...],         "weather_code_best_match": [...]
  },
  "hourly_units": {...}
}]
```

### 8.2 `hourly.time` は **JST のナイーブ文字列**

`utc_offset_seconds` は **32400**（＝ JST）。`"2026-09-08T00:00"` は **JST の 0 時**であって UTC ではない。**UTC と取り違えると 9 時間ずれる。** 他のすべての時刻が UTC なので、ここだけが例外である。

配列は**取得日の JST 0 時から `forecast_days × 24` 時間**を覆う。パスの `hour_epoch` は取得した UTC の時刻なので、両者は一致しない。

例：`jma_msm_1788825600_05.json.gz` は UTC 2026-09-08 00:00（JST 09:00）に取得したファイルで、`time[0] = 2026-09-08T00:00`（JST）、`time[-1] = 2026-09-09T23:00`（JST）。

> **⚠️ `time` の長さを定数として扱わない。** 2026-09-09 に `forecast_days` を **2 → 3** に広げたので、**それより前のファイルは 48 点、以降は 72 点**である。読む側は必ず配列の長さを見る（W3 プラン §12 の 77）。広げたのは、`jma_msm` が値を返すのが**当日 0 時から 76 時間ちょうど**で、3 日 = 72 時間が「欠けない最大」だったため。4 日以上にすると系列の途中から `jma_msm` だけが null になる。

> **⚠️ `hour_epoch` は「入手できた時刻」ではない。** 取得時刻を「時」に丸めた値で、実際に保存されるのは cron の分（`17 * * * *`）＝ **常に `hour_epoch + 18 分**（実測でばらつき 0。**2026-11-25 から、その時間に 1 つも保存できなかった時間は 47 分の回が取り直し、`hour_epoch + 48 分`ごろになる**。W12 の PR T）。**「`hour_epoch <= t` の最新ファイル」で引くと、`t` が毎正時から 18 分の間にあるとき、まだ発行されていない予報を使うことになる**（5 分グリッド点の 30% が該当）。**`v_weather_files.available_at <= t` で引く**（§8.6）。記録が無い時間帯だけ `hour_epoch + 1 時間` に落とす。

→ **取得時刻が遅いほど、前向きの予報時間は短くなる。** `forecast_days = 2` のとき、JST 23 時に取ったファイルは 24 時間先までしか無かった。**3 に広げた後も性質は同じ**で、JST 23 時のファイルは約 49 時間先まで。予測の最大水平は 180 分なので**最悪でも十分に足りる**が、「常に 72 時間先まである」と思ってはいけない。

### 8.3 モデルが 2 本ある理由と、その違い

`jma_msm`（気象庁 MSM）だけを要求すると **`precipitation_probability` が全件 null** で返る。降水確率は予測の主要な特徴量なので、`models=jma_msm,best_match` の 2 本を 1 要求で取っている。

実測（13 時刻 × 595 格子 × 48 時間 = **371,280 点**。2026-09-08）：

| 系列 | 2 モデルが一致した割合 | null |
|---|---|---|
| `precipitation` | **97.81%** | 0 |
| `weather_code` | **96.10%** | 0 |
| `temperature_2m` | **94.77%** | 0 |
| `wind_speed_10m` | **94.67%** | 0 |
| `precipitation_probability_jma_msm` | — | **100% null**（371,280 件すべて） |
| `precipitation_probability_best_match` | — | 0 |

**食い違いはリード時間ではなく緯度で決まる**（降水量・リード 0〜35 時間）。

| 緯度帯 | 食い違い | 値の数 |
|---|---|---|
| 20〜25 度（先島） | 44.18% | 1,872 |
| 25〜30 度（沖縄・奄美） | 48.02% | 8,892 |
| **30〜35 度** | **0.00%** | 107,640 |
| **35〜40 度** | **0.00%** | 151,632 |
| 40〜45 度（北海道北部） | 20.57% | 8,424 |

**本州・四国・九州（緯度 30〜40 度）では 259,272 値がすべて一致する。** 分かれるのは沖縄・奄美と北海道北部だけで、該当するポートは**全 20,742 の 2% 前後**。おそらく MSM の領域の端で `best_match` が別のモデルを選んでいる。

> **訂正**：W2 プラン §12 の 47 は「日本では決定論的な値は両者一致する」と書いているが、**全域では成り立たない**（東京で測れば一致する）。`best_match` は `jma_msm` の別名ではなく、Open-Meteo が地点ごとに選ぶ別のモデル系列である。**どちらを特徴量に使うかは W4 で決める**（決めるまでは両方を保存し続ける）。本州域では選択が結果を変えない。
>
> 本表の一致率が v1.2（1 ファイル 4,560 点で 90.7〜97.0%）より高いのは、あちらの抽出が緯度帯に偏っていたため。緯度で層別すれば両者は矛盾しない。

### 8.4 格子

`jma_msm` は緯度 0.05°・経度 0.0625° の格子で、要求した座標は格子に丸められて返る（実測：35.681 → 35.7、139.767 → 139.75）。ポートは **595 格子**に分布する。同じ格子のポートは同じ予報になる。

**格子の鍵は整数の添字**（`round(lat / 0.05)`, `round(lon / 0.0625)`）にする。**度のまま突き合わせない**：応答の座標は float32 で、`26.2` が `26.199999` として返る（595 地点のうち 8 件）。

**要求した格子と返ってくる格子が食い違うことがある。** 595 のうち **2 件**で、Open-Meteo が自分の格子に丸め直した結果 1 格子ぶんずれる（毎回同じ）。そこに居る **4 ポート（0.019%）は天気が恒久的に NULL** になる（W4 プラン §12 の 119）。隣の格子で埋めない。

| 要求した格子 | 返ってきた格子 | ポート |
|---|---|---|
| (35.65, 138.75) | (35.65, **138.6875**) | 2 |
| (36.75, 139.5625) | (**36.70**, 139.5625) | 2 |

### 8.5 変数ごとに「その時刻が何を指すか」が違う

| 変数 | 値の意味 | 単位 | 特徴量での引き方 |
|---|---|---|---|
| `precipitation` | **直前 1 時間の合計**（Preceding hour sum） | mm | `t` を**含む**時間帯（`t` 以上で最小の毎正時） |
| `temperature_2m` | 瞬時 | °C | `t` に**最も近い**毎正時 |
| `wind_speed_10m` | 瞬時 | **km/h** | 同上 |
| `weather_code` | 瞬時 | WMO コード | 特徴量には使わない（`weather_hourly` には入っている） |
| `precipitation_probability` | — | — | **`jma_msm` は返さない**（210,630 値すべて null。`best_match` は返す） |

**同じ添字で全部を引くと、気温だけが最大 1 時間先の値になる**（W4 プラン §12 の 121）。

**アーカイブ開始前は埋められない。** 2026-09-07 15:17 UTC（＝ 9/08 00:17 JST）より前の期間は、Historical Forecast API の `previous_dayN` で近似する案があったが、実測で最新の予報と 1 日前の予報は降雨フラグが 15% 食い違う。**ライブのアーカイブだけが厳密に正しい**ので、**その期間は天気列を NULL のままにする**（`FEATURE_SET` が v2 と v3 で分かれる。§7.4）。

---

### 8.6 いつ入手できたか（`v_weather_files`）

```sql
select hour_epoch_s from public.v_weather_files
 where status = 'ok' and available_at <= $1   -- $1 = t
 order by available_at desc limit 1;
```

| 列 | 意味 |
|---|---|
| `hour_epoch_s` | パスに入っている値（取得を始めた時刻を「時」に丸めたもの） |
| `forecast_hour` | 同上を timestamptz にしたもの |
| **`available_at`** | **入手できた時刻**（`job_runs.finished_at`）。**引くのはこの列** |
| `n_saved` / `n_failed` / `n_cells` / `status` | その回の結果 |

> **⚠️ `hour_epoch_s <= t` で引いてはいけない。** 実際の入手は約 18 分後（実測 17.637〜17.658 分）で、`t` が毎正時から 18 分の間にあると**まだ発行されていない予報**を使う（5 分グリッド点の 30%。§8.2）。

完了していない実行（`finished_at is null`）は載らない。**入手できていないものを入手できたことにしない。**

**取り直しは同じ回の中だけで行う**（W7 プランの W7-01）。取り直して埋まった分割も、その回の `available_at`（回が終わった時刻）で入手できたことになる。**別の回で同じ発行を取り直さない**——1 つの発行に 2 つの `available_at` が混ざると、特徴量は遅いほうを採るので、配信で使った発行を学習で使えなくなる。回の記録（`job_runs.detail`）には `n_retried`（取り直した分割）・`n_recovered`（そのうち埋まった分割）・`n_skipped`（時間の予算が足りず投げなかった分割）が載る（PR A、2026-10 から）。閉じられなかった回（0056 の `never_finished`）は `hour_epoch_s` を持たないので載らない。

## 9. 値の分布（2026-09-07 の 1 日、全ポート × 全スナップショット）

**モデルの当たりを付ける前に、まずここを見る。**

| 指標 | HELLO | ドコモ |
|---|---|---|
| `bikes = 0` の割合 | **17.41%** | **21.98%** |
| `docks = 0` の割合 | **26.17%** | **25.00%** |
| `bikes = 0` かつ `docks = 0` | 0.138% | **4.047%** |
| `bikes` の平均 / 最大 | 3.56 / 55 | 3.88 / 140 |
| `docks` の平均 / 最大 | 3.87 / **1000** | 4.98 / 93 |
| 休止（`flags = 1`） | 2.553% | 0.410% |
| 未観測（`-1`） | 0.002% | 0.189% |

- **`docks` の最大 1000 は誤りではない。** HELLO には `capacity = 1000` を宣言するポートが **19 件**実在する（横浜の広場など。ほかに 116 が 1 件、100 が 3 件）。事実上「無制限」の意味で、**丸めてはいけない**。表示側で扱いを決める
- **ドコモの `docks = 9997` は実在しないポートである。** `5753`「【監視】メンテナンスポート」1 件だけで、`capacity = 9999`、座標は **lat 34.192 / lon 129.243**（対馬沖の海の上）。事業者が監視用に置いているもので、**学習からも地図からも外す**（§10.1）。`geo_suspect` では捕まらない（日本の外接矩形の内側にあるため）
- **ドコモの「両方 0」が 4.05% と高い**のは、`capacity = bikes + docks` が動的な帰結で、その瞬間に台数も枠も無いポートが常に一定数あるということ。**恒久的な休止ではないので学習から落とさない**（§10.1）

### `gap`（HELLO のみ）＝ `capacity − bikes − docks`

予約の代理指標（開発プラン §3.5）。**HELLO でだけ意味を持つ。**

| | HELLO | ドコモ |
|---|---|---|
| `gap = 0` | **78.88%** | 46.63% |
| `gap > 0` | **21.12%** | 28.64% |
| `gap < 0` | 0.01% | 24.73% |
| 平均 / 最小 / 最大 | 0.337 / −1 / 142 | 0.079 / −54 / 161 |

- HELLO は 8 割が 0、2 割が正。`gap < 0` はほぼ無い（負の `docks` を 0 に丸めた結果、`capacity < bikes` のときだけ −1 になる）
- **ドコモの数字は意味を持たない。** `capacity` が動的値なので `gap` はただの時刻ずれのノイズである（§4.3）。**計算してはいけない**
- **丸めの影響**：HELLO は 1 スナップショットあたり中央値 10 件で `docks` を 0 に丸めている。その行の `gap` は本来より 1 大きい。厳密に扱うなら生 JSON を読む

---

## 10. 学習で使うときの決まり

### 10.1 除外規則（**`t` 時点で判定できるものだけ**を使う）

| 除外する | 条件 |
|---|---|
| フィードの欠損 | `t` または `t+h` の as-of 状態が無い（`t − observed_at > 10 分`） |
| フィード全体の異常 | その時刻の `status_snapshots.is_anomalous`（実測 0 件） |
| ポートが観測されていない | 配列の値が **`-1`**、または **`idx >= array_length`** |
| 休止中のポート | `t` 時点の `flags` に該当ビットが立っていない（bike なら `is_renting`、dock なら `is_returning`）。**実際は `flags = 1` かどうかと同義**（§2 の (9)） |
| **実在しないポート** | ドコモの `5753`（`docks = 9997` / `capacity = 9999` / 座標が海の上）。事業者の監視用（EDA #1） |

**名前で弾いてはいけない。** 実測で「日本バプテスト京都教会」「北山バプテスト教会」が `%テスト%` に、「小林メンテナンス駐車場」が `%メンテナンス%` に一致した。いずれも実在するポートである。**値の妥当性**（`docks >= 2000` など）か、明示した ID の一覧で弾く。

**やってはいけない除外が 2 つある。**

- **`stations.is_active` で除外しない。** 日次ジョブが上書きする**現在の**状態なので、過去のサンプルに遡って効く。9 月に稼働していて 11 月に廃止されたポートは 9 月のサンプルまで消え、**生存者バイアス**が入る
- **`capacity = 0` で除外しない。** ドコモの `capacity` は動的値で、任意の一瞬に 0 のポートが常にある（実測 4.0%）。恒久的な休止ではない。休止の判定は `flags` で行う

**補間はしない。** 欠損は欠損のまま除外する。

### 10.2 as-of 結合

- 基準時刻 `t` は **5 分グリッド（JST 00:00 起点）**
- 状態は **`t` 以前の最新スナップショット**を引く（未来を覗かない）
- `t − observed_at > 10 分` なら欠損扱い。公開遅延の実測（最大 226 秒）に対して十分な余裕がある
- **HELLO は 5 分周期なので、水平 5 分がラベルの分解能の限界**

### 10.3 リークを作らない

| してはいけない | なぜ |
|---|---|
| ランダム split | 時系列。**日単位の時系列分割＋パージ（1 日）** |
| 基準時刻より後の観測を特徴量に使う | 自明なリーク |
| **「現在の」属性を過去のサンプルに使う** | `station_attributes` は `valid_from` / `valid_to` で時点を選べる。**必ず `t` 時点の版を引く** |
| ポート別プロファイルを当日のデータで作る | **前日まで**のデータで計算する |
| 天気の「実況」を使う | 使うのは**その時点で入手できた予報**。実況を使うと本番で再現できない |
| **as-of 結合を `observed_at` で切る** | 本番が使えるのは**取り込み済み**のものだけ。**Parquet の `fetched_at`**（§7.3）で `fetched_at <= t` と切る。HELLO は公開遅延が平均 72 秒・300 秒周期なので、**5 分グリッド点の約 24%** で「学習では見えるが本番ではまだ来ていない」値を掴む |
| **天気ファイルを `hour_epoch <= t` で引く** | 実際の入手は `hour_epoch + 18 分`。**5 分グリッド点の 30%** でまだ発行されていない予報を使う（§8.2） |

### 10.4 学習に使ってはいけない列

| 列 | 理由 |
|---|---|
| `stations.is_active` / `last_seen_at` | 現在の値（§10.1） |
| `station_status_latest.*` | 現在の値しか無い。**学習は `status_snapshots` か Parquet を読む** |
| `station_attributes.capacity`（ドコモ） | 動的値（§4.3） |
| `parking_type` / `parking_hoop` | 分散ゼロ（§3.2） |
| `vehicle_types_available` / `vehicle_docks_available` | `bikes` / `docks` と完全に冗長（§3.1） |
| `feed_fetch_log` / `job_runs` / `alert_state` | 運用ログ。ラベルとは無関係 |

---

## 11. 特徴量の在庫（いま何が作れるか）

**○ = 作れる／△ = 条件つき／✗ = 作れない。** 詳細な設計は開発プラン §6.3。

| 種類 | HELLO | ドコモ | 出どころ | 注意 |
|---|---|---|---|---|
| 現在の台数・返却枠 | ○ | ○ | `bikes` / `docks` | `-1` を落とす |
| 台数の履歴（ラグ・移動平均・傾き） | ○ | ○ | `status_snapshots` / Parquet | HELLO は 5 分粒度、ドコモは 81 秒粒度 |
| 運用停止 | ○ | ○ | `flags = 1` | 1 ビットしか無い（§2 の (9)） |
| 容量 | ○ | **△** | `station_attributes.capacity` | ドコモは `max(bikes+docks)` を推定する |
| `gap`（予約の代理） | ○ | **✗** | `capacity − bikes − docks` | ドコモでは意味を持たない |
| 充電ステーション | ○（1.8%） | ✗ | `raw->>'is_charging_station'` | HELLO 専用 |
| エリア | ✗ | ○（15+ 区分） | `raw->>'region_id'` | ドコモ専用。**名前は未収集**（§12） |
| 座標・地理特徴 | ○ | ○ | `lat` / `lon` | `geo_suspect` の 1 件に注意 |
| 行政区画（都道府県・市区町村） | ○ | **✗** | `stations.pref_code` / `muni_code` | 住所から導く（§4.9）。ドコモは住所が無く NULL |
| 近傍のポート（500 m / 300 m） | ○ | ○ | `station_neighbors` | **近傍 0 は実データ**。合計は 0、平均は NULL（§4.10） |
| 天気（気温・降水・降水確率・風速・天気コード） | ○ | ○ | `weather-raw` | 時刻は JST（§8.2）。モデル 2 本（§8.3） |
| 情報の鮮度 `reported_age_s` | ○ | **✗** | `reported_age_s` | ドコモは恒常的に 0 ＝**情報が無い** |
| 車種別の在庫 | **✗** | ✗ | — | 冗長で意味を持たない（§3.1） |
| 曜日・時刻・祝日 | ○ | ○ | `observed_at` ＋ `jp_holidays` | `day_type` 7 値・`dow_type` 3 値（§4.8） |
| 同時刻履歴（1 日前） | **△** | **△** | `features/` の `bikes_same_time_1d` | 蓄積が短く、いまは 66% が NULL（§7.4） |

---

## 12. まだ無いもの・未確定

| 項目 | 状態 | いつ |
|---|---|---|
| ドコモの `region_id` に対応する地域名 | `system_regions.json` を収集していない | 必要になったら |
| `vehicle_type_id` の意味 | `vehicle_types.json` を収集していない | 車種が増えたら |
| 天気のバックフィル近似 | **未確定**。アーカイブ開始（2026-09-08 00:17 JST）より前をどう埋めるか | W4 |
| どちらの天気モデルを使うか | **未確定**。両方を保存し続けている | W4 |
| イベントのカレンダー（花火・祭・スタジアム） | 無い（祝日は §4.8 で入った） | W5 以降 |
| モデル版（`model_versions`）・日次評価（`model_daily_metrics`） | **テーブルがまだ無い**（`station_forecasts` と `inference_log` は §4.11・§4.12 で作った） | W4 |
| 履歴プロファイル（`prof_*`）・再配置・天気の特徴量 | ~~**無い**（`features/` の v0 には列ごと入れていない）~~ → 天気は v3（§7.4）、**`prof_*` は v4（2026-09-24、W5 の PR J1）で入った**。**再配置はまだ無い** | 再配置は W8 |

---

## 13. すぐ使える問い合わせ

```sql
-- ある時刻の全ポートの状態（as-of 結合の最小形）
with snap as (
  select * from public.status_snapshots
   where system_id = 'hellocycling' and observed_at <= timestamptz '2026-09-07 12:00+09'
   order by observed_at desc limit 1
)
select s.station_id,
       (select bikes[s.idx + 1] from snap) as bikes,
       (select docks[s.idx + 1] from snap) as docks,
       (select flags[s.idx + 1] from snap) as flags
  from public.stations s
 where s.system_id = 'hellocycling'
   and s.idx < (select array_length(bikes, 1) from snap)   -- 未登録を落とす
   and (select bikes[s.idx + 1] from snap) >= 0;           -- 未観測を落とす

-- ある時点の属性（SCD2 を時点で引く）
select station_id, name, lat, lon, capacity
  from public.station_attributes
 where system_id = 'docomo-cycle'
   and valid_from <= timestamptz '2026-09-07 12:00+09'
   and (valid_to is null or valid_to > timestamptz '2026-09-07 12:00+09');

-- Parquet の欠落検査（**学習期間を切る前に必ず走らせる**）
-- スナップショットが在るのに Parquet が無い時間帯を出す
with pq as (
  select distinct split_part(name, '/', 1) as system_id,
         (substring(name from 'date=(\d{4}-\d{2}-\d{2})') || ' ' ||
          substring(name from 'hour=(\d{2})') || ':00:00+00')::timestamptz as hour_utc
    from storage.objects where bucket_id = 'gbfs-parquet'
),
snap as (
  select system_id, date_trunc('hour', observed_at) as hour_utc
    from public.status_snapshots group by 1, 2
)
select s.system_id, s.hour_utc
  from snap s left join pq p on p.system_id = s.system_id and p.hour_utc = s.hour_utc
 where p.hour_utc is null
 order by s.hour_utc;
-- 埋めるには：GET /ml/compact?hour=2026-09-07T20:00:00Z（正時・タイムゾーン必須）

-- 学習に使える日（品質でフィルタする）
select quality_date, system_id, n_snapshots, n_expected, max_gap_s
  from public.daily_quality
 where n_snapshots::numeric / nullif(n_expected, 0) >= 0.95
   and coalesce(max_gap_s, 0) <= 600
 order by quality_date;
```

```python
# 学習用 Parquet を読む（未観測を落とすところまで）
import pyarrow.dataset as ds
import pyarrow.compute as pc

dataset = ds.dataset("gbfs-parquet/hellocycling", format="parquet", partitioning="hive")
table = dataset.to_table(filter=(pc.field("bikes") >= 0))   # -1 を落とす
# ※ idx >= array_length の行はそもそも Parquet に入っていない（§7.3）

# 実際の列（Hive の date / hour が増えて 9 列になる）
# ['system_id', 'station_id', 'observed_at', 'bikes', 'docks', 'flags',
#  'reported_age_s', 'date', 'hour']
#
# 期間で切るときは Hive の列で絞ると、要らないファイルを開かずに済む
table = dataset.to_table(
    filter=(pc.field("date") >= "2026-09-07") & (pc.field("bikes") >= 0)
)
```
