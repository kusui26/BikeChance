/** プロジェクト全体で共有する定数。マジックナンバーはここに集約する（CLAUDE.md 3）。 */

/** 予測の水平（分）。短期モデルはこの 10 点を出力し、間は線形補間する。 */
export const HORIZONS_MIN = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180] as const;

/** 学習・推論の時間グリッド（分）。 */
export const GRID_INTERVAL_MIN = 5;

/**
 * ふだんの傾向（`/v1/stations/{system}/{station_id}` の `trend`。W9-05、開発プランの D-47）を
 * **今日から何日ぶん**返すか。1 日は JST の 0〜23 時の `TREND_HOURS_PER_DAY` 個。
 *
 * **168 時間を書き置かない。** DB に在るのはポートごとの「曜日種別 × 24 時間」の 72 個
 * （`station_trend`）だけで、この 7 日 × 24 時間は読む側が暦で組む（D-08 を直した）。
 */
export const TREND_DAYS = 7;

/** 傾向の 1 日の時間の数（JST の 0〜23 時）。 */
export const TREND_HOURS_PER_DAY = 24;

/**
 * これより古い版（`profile_date` から JST の今日までの日数）の傾向は出さない。
 *
 * ふだんは 1〜2 日（前日のプロファイルを未明に写す）。**28 日の統計なので数日の古さでは
 * ほとんど動かない**が、1 週間止まったまま出し続けると「ふだん」の窓が 1/4 ずれる。止まれば
 * `monitored_jobs` の `build_trend` が 30 時間で鳴る。
 */
export const TREND_MAX_AGE_DAYS = 7;

/** 確率の表示帯。境界値は §9.3 の表に対応する。 */
export const PROBABILITY_BAND_THRESHOLDS = {
  high_min: 0.85,
  medium_min: 0.6,
} as const;

/** 表示する確率の上限。100% とは言い切らない。 */
export const PROBABILITY_DISPLAY_MAX = 0.99;

/** 確率の表示刻み（過度な精度を見せない）。 */
export const PROBABILITY_DISPLAY_STEP = 0.05;

/**
 * 予測を「現在の予測」として出せなくなるまでの秒数（`base_observed_at` から）。
 *
 * 超えたら `/v1` は**予測の欄そのものを null にする**（行は返す。W4 の W4-01・W4-02）。
 * 応答の `stale` はフィードの鮮度であって、こちらとは別である。
 *
 * **`app_config.infer_alert_s` と同じ値**にしてある（migration 0029）。
 * **利用者に出せなくなった瞬間に、監視も鳴る。**
 */
export const FORECAST_STALE_AFTER_S = 15 * 60;

export const SYSTEM_IDS = ["hellocycling", "docomo-cycle"] as const;
export type SystemId = (typeof SYSTEM_IDS)[number];

export type SystemDefinition = {
  readonly system_id: SystemId;
  readonly display_name: string;
  /** クレジット表記に使う提供者名（CKAN のデータセットページの記載に従う）。 */
  readonly operator_name: string;
  /** HTTP ヘッダ用の ASCII 表記。ヘッダ値は Latin-1 しか運べない。 */
  readonly operator_name_ascii: string;
  /** クレジット表記に使うデータセット名。 */
  readonly dataset_name: string;
  readonly license_url: string;
  /** フィードの実測更新周期（秒）。監視の期待値に使う。 */
  readonly expected_cadence_s: number;
  /** 収集のポーリング間隔（秒）。 */
  readonly poll_interval_s: number;
  /**
   * `capacity` が固定のラック数ではなく `bikes + docks` の動的値であること（開発プラン §3.6）。
   *
   * **正は DB の `systems.capacity_is_dynamic`**（migration 0014）で、`/v1` は
   * `v1_feeds` から読む。ここは DB に届かないときの控えとして持つ。
   */
  readonly capacity_is_dynamic: boolean;
};

export const SYSTEMS: Readonly<Record<SystemId, SystemDefinition>> = {
  hellocycling: {
    system_id: "hellocycling",
    display_name: "HELLO CYCLING",
    operator_name: "OpenStreet株式会社 / 公共交通オープンデータ協議会",
    operator_name_ascii: "OpenStreet Corp.",
    dataset_name: "OpenStreet（ハローサイクリング） バイクシェア関連情報",
    license_url: "https://creativecommons.org/licenses/by/4.0/deed.ja",
    expected_cadence_s: 300,
    poll_interval_s: 60,
    // 非標準の vehicle_capacity（文字列）を数値化した固定の定員
    capacity_is_dynamic: false,
  },
  "docomo-cycle": {
    system_id: "docomo-cycle",
    display_name: "NOLL（ドコモ・バイクシェア）",
    operator_name: "株式会社ドコモ・バイクシェア / 公共交通オープンデータ協議会",
    operator_name_ascii: "DOCOMO BIKESHARE, INC.",
    dataset_name: "ドコモ・バイクシェア バイクシェア関連情報",
    license_url: "https://creativecommons.org/licenses/by/4.0/deed.ja",
    // 24 時間の実測で 1,068 回公開（86,400 ÷ 1,068 ＝ 80.9 秒）。中央値は 80 秒だが、
    // 1 周期とばす回が 16 回あり平均は 81 秒になる（W1 プラン §5.6 の 43）
    expected_cadence_s: 81,
    poll_interval_s: 60,
    // capacity は bikes + docks で毎回動く。SCD2 の比較から外してある（W1 プラン §5.6 の 45）
    capacity_is_dynamic: true,
  },
};

/** 日本の外接矩形。範囲外の座標は geo_suspect として扱う（§3.6）。 */
export const JAPAN_BBOX = {
  lat_min: 20,
  lat_max: 46,
  lon_min: 122,
  lon_max: 154,
} as const;

/**
 * 収集の設定。W1 プラン §6.2・§11.5 に対応する。
 * 単位は変数名に含める（CLAUDE.md 3）。
 */

/** GBFS のフィード名。W1 で収集するのは status（毎分）と information（日次）の 2 つ。 */
export const FEED_NAMES = ["station_status", "station_information"] as const;
export type FeedName = (typeof FEED_NAMES)[number];

/** ODPT の認証付きエンドポイント。キーはクエリ acl:consumerKey でしか受け付けない（開発プラン D-04）。 */
export const ODPT_TOKEN_BASE_URL = "https://api.odpt.org/api/v4/gbfs";

/** ODPT の公開エンドポイント。認証付きが失敗したときのフォールバック。応答は認証付きと同一。 */
export const ODPT_PUBLIC_BASE_URL = "https://api-public.odpt.org/api/v4/gbfs";

/** ODPT への 1 回の取得のタイムアウト。認証付き → 公開の 2 回で最悪 40 秒。 */
export const ODPT_FETCH_TIMEOUT_MS = 20_000;

/** 生データを置く Storage バケット。非公開で、サービスロールからのみ読み書きする。 */
export const RAW_BUCKET = "gbfs-raw";

/** 生データの gzip に付ける Content-Type。省略すると text/plain になる（W1 プラン §4.3 の 9）。 */
export const GZIP_CONTENT_TYPE = "application/gzip";

/** ODPT から見て誰の取得かが分かるようにする。連絡先は環境変数で差し替える（§5.1 の 18）。 */
export const USER_AGENT_PRODUCT = "BikeChance/0.1";

/** 収集ジョブの最大実行時間（秒）。Vercel の maxDuration に渡す。 */
export const COLLECT_MAX_DURATION_S = 60;

/**
 * 属性同期ジョブの最大実行時間（秒）。収集より長くとる。
 * station_information は HELLO で 7.8 MB あり、取得・展開・14,900 件の比較を 1 回で行うため。
 */
export const SYNC_STATIONS_MAX_DURATION_S = 120;

/** 属性同期の Cron（UTC）。04:00 JST。収集の毎分と重ならない時刻に置く。 */
export const SYNC_STATIONS_CRON = "0 19 * * *";

/**
 * 天気予報アーカイブの設定（W2 プラン §5.3、§9.1）。
 *
 * 学習で使うのは「その時刻に入手できた**予報**」で、過去に遡って観測できない。
 * ここは**保存だけ**を担い、解釈（テーブル化・特徴量）は W4 で行う。
 */

/** Open-Meteo のライブ予報。アーカイブの本体はここから取る。 */
export const OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast";

/**
 * 取得するモデル。**2 つ要求する。**
 *
 * `jma_msm` は気象庁 MSM（約 5 km・1 時間値。開発プラン §6.4）で、日本の陸上では
 * これが最も細かい。ただし**降水確率を返さない**（実測で `precipitation_probability`
 * が全件 null）。§6.3 の `precip_prob_fcst` はこれだけでは作れない。
 *
 * `best_match` は Open-Meteo が地域ごとに選ぶ混合で、**`jma_msm` の別名ではない**。
 * `precipitation_probability` はこちらにしか入らない。
 *
 * **決定論的な値の一致は緯度で決まる**（W3 プラン §12 の 78。371,280 値の実測）。
 *
 * | 緯度帯 | 降水量の食い違い |
 * |---|---|
 * | 20〜30 度（沖縄・奄美） | 44〜48% |
 * | **30〜40 度（本州・四国・九州）** | **0.00%**（259,272 値） |
 * | 40〜45 度（北海道北部） | 21% |
 *
 * つまり**ポートのほとんどが乗る本州域では両者は完全に一致し、端で分かれる**。
 * 該当するポートは全 20,742 の 2% 前後。**どちらを特徴量に使うかは W4 で決める**ので、
 * それまで両方を保存し続ける（後から遡って足せない）。
 */
export const OPEN_METEO_MODELS = ["jma_msm", "best_match"] as const;

/** アーカイブのパスに使う名前。モデルを増やしても保存先の規約は変えない。 */
export const OPEN_METEO_MODEL = "jma_msm";

/**
 * 取得する変数。**後から遡って足せない**ので、§6.3 の天気特徴量に要るものを最初から全部取る。
 * 複数モデルを要求すると、応答の系列名にモデル名の接尾辞が付く
 * （`precipitation_jma_msm` / `precipitation_best_match`）。
 */
export const OPEN_METEO_HOURLY_VARIABLES = [
  "precipitation",
  "precipitation_probability",
  "temperature_2m",
  "wind_speed_10m",
  "weather_code",
] as const;

/**
 * 予報の期間（日）。**「取得時刻から先の日数」ではなく「今日から数えた日数」**である。
 *
 * 窓は取得時刻によらず **JST の当日 0 時から始まる**ので、**先の覆いは時刻とともに縮む**
 * （データ辞書 §8.2）。`2` のときは 00:17 で 48 時間・23:17 で約 25 時間しか無かった。
 *
 * **`3` にする理由**（W3 プラン §12 の 77。100 格子で実測）。
 *
 * | 日数 | 時間数 | gzip | 所要 | `jma_msm` の欠損 |
 * |---|---|---|---|---|
 * | 2 | 48 | 30,001 B | 2.30 秒 | 0 |
 * | **3** | **72** | **43,423 B** | **2.44 秒** | **0** |
 * | 4 | 96 | 55,355 B | 2.50 秒 | 2,000（20.8%） |
 * | 7 | 168 | 78,789 B | 2.82 秒 | 9,200（54.8%） |
 *
 * **`jma_msm` が値を返すのは当日 0 時から 76 時間ちょうど**で、そこから先は全格子
 * いっせいに null になる（`forecast_days=4` で最初の欠損 index が全格子とも 76）。
 * **3 が「`jma_msm` が欠けない最大」**である。4 以上にすると `best_match` しか値の
 * 無い区間ができ、系列の途中でモデルが替わる。
 *
 * 費用は容量 +45%（4.4 → 約 6.4 MB/日、年 2.3 GB）、所要 +6%、呼び出し回数は不変。
 * **天気は唯一あとから遡って取れない入力**なので、安いうちに広げる。
 *
 * **`time` の長さを定数として扱わない。** この値を変えた前後でファイルの長さが変わる
 * （2026-09-09 より前は 48 点、以降は 72 点）。読む側は必ず配列の長さを見る。
 */
export const OPEN_METEO_FORECAST_DAYS = 3;

/**
 * `jma_msm` が値を返す最大の時間数（当日 0 時から数えて）。実測で 76 時間ちょうど。
 * `OPEN_METEO_FORECAST_DAYS` をこれ以上に広げると欠損が混じる。
 */
export const JMA_MSM_COVERAGE_HOURS = 76;

/**
 * jma_msm の格子の刻み。要求した座標はこの格子に丸められて返る
 * （実測：35.681 → 35.7、139.767 → 139.75）。**SQL 側にも同じ値を渡す**
 * （`weather_grid_cells` の引数）ので、値の出どころはここ 1 箇所。
 */
export const WEATHER_GRID_LAT_STEP = 0.05;
export const WEATHER_GRID_LON_STEP = 0.0625;

/**
 * 1 回の要求にまとめる格子の数。Open-Meteo は複数地点を配列で返す。
 * 実測で 100 地点は HTTP 200・214 KB・2.0 秒。595 格子なら 6 要求で済む。
 */
export const WEATHER_BATCH_SIZE = 100;

/**
 * **1 分あたりに投げてよい「地点」の数。**
 *
 * Open-Meteo の無料枠は**地点を 1 呼び出しとして数える**。実測の境界はきれいに 600 で、
 * `job_runs` にそのまま残っている（W5 プラン §12 の 173）。
 *
 * | 格子数 | 結果 |
 * |---|---|
 * | 600 | **ok 144 回中 144 回**（2026-09-11 04:17 〜 09-17 03:17） |
 * | 601 | **failed 24 回中 24 回**（09-17 04:17 〜 09-18 03:17） |
 * | 602 | failed 9 回中 9 回 |
 *
 * 601 になった瞬間に 7 分割目（残り 1〜2 地点）が 429 で落ちた。7 分割を約 5 秒で
 * 連射していたので、**1 分の枠を 1 地点ぶん超えた**のである。
 *
 * **500 にするのは、境界ちょうどに張り付けないため。** 100 地点の余裕があれば、
 * Open-Meteo 側の数え方が多少変わっても落ちない。
 */
export const WEATHER_LOCATIONS_PER_MINUTE = 500;

/**
 * 上の予算を数える窓。**実測より長めに取る。**
 *
 * 相手の窓が「直近 60 秒」なのか「毎分 0 秒でリセット」なのかは分からない。前者なら
 * 60 秒待てば足りるが、後者なら**待ち始めた時刻によっては 60 秒では足りない**。
 * 5 秒足しておけば、どちらでも枠をまたぐ。
 */
export const WEATHER_RATE_WINDOW_MS = 65_000;

/**
 * 1 要求のタイムアウト。**分割の数だけ時間切れを踏んでも、上の待ちと合わせて
 * `ARCHIVE_WEATHER_MAX_DURATION_S` に収まる**ことを検査で確かめている。
 */
export const WEATHER_FETCH_TIMEOUT_MS = 15_000;

/** 生の予報を置く Storage バケット。非公開で、サービスロールからのみ読み書きする。 */
export const WEATHER_BUCKET = "weather-raw";

/**
 * 天気アーカイブジョブの最大実行時間（秒）。Vercel の maxDuration に渡す。
 *
 * **最悪の所要に合わせる**（W6-38）：待ち `WEATHER_RATE_WINDOW_MS`（65 秒）＋ 分割の数
 * （617 格子で 7）× `WEATHER_FETCH_TIMEOUT_MS`（15 秒）＝ 170 秒に、保存と記録の余裕を
 * 足して 300。120 秒は待ちを足す前の計算のままで、Open-Meteo の応答が遅くなる 09 時台・
 * 21 時台（UTC の 00 時・12 時）に止められ、予報の発行が丸ごと欠けた（W6 プランの
 * 所見 220・223）。**ふだんの回（中央 71 秒）の所要と費用は変わらない。**
 */
export const ARCHIVE_WEATHER_MAX_DURATION_S = 300;

/**
 * 天気アーカイブが DB と Storage に投げる 1 要求の時間切れ（W7-03、W6 プランの所見 220 の ②）。
 * ふだんは 1 秒もかからない。**取得の時間切れと足した 1 分割の最悪**を、時間の予算が数える。
 */
export const WEATHER_DB_TIMEOUT_MS = 10_000;

/**
 * 最後の記録（`job_finished`）と応答に残しておく時間（W7-01）。分割を投げる前に、
 * 「投げて保存して、なおこれだけ残るか」を確かめる。
 */
export const WEATHER_RECORD_MARGIN_MS = 30_000;

/**
 * 取り直しの前に 1 度だけ待つ時間（W7-01）。**一時的な遅れをやり過ごす**ためで、
 * 速さの予算（`WEATHER_RATE_WINDOW_MS`）の待ちとは別に数える。
 */
export const WEATHER_RETRY_BACKOFF_MS = 10_000;

/**
 * 天気アーカイブの Cron（UTC）。毎時 17 分。
 * Parquet 化（毎時 9 分）と時刻の先頭を避け、重い処理が同時に走らないようにする。
 * **Web のサービスの仕事なので、推論（ML のサービス）とは同じ分でもインスタンスを共有しない**
 * ——ドコモの推論（2 分起点）の 17 分の回と同じ分になるが、メモリは重ならない（D-48、W11-01）。
 */
export const ARCHIVE_WEATHER_CRON = "17 * * * *";

/**
 * 天気の取り直しの Cron（UTC。`/api/jobs/weather-catch-up`）。毎時 47 分（W12 プランの W12-04・
 * §4.3、W11 プランの所見 247）。
 *
 * **その時間の定時の回（17 分）が 1 つも保存できなかったときだけ**、7 分割すべてを取る
 * （`catchUpWeather`）。保存できていれば何もしない。定時の回は時間の上限（5 分）までに必ず終わる
 * ので、47 分なら定時の回と重ならず、**同じ時間のうちに**取れる（発行の時刻は時に丸める。
 * 次の時に入ると、別の発行になる）。取った発行は、次の時間の取り込み（`LOAD_WEATHER_CRON`）が拾う。
 * Web のサービスの仕事なので、推論とインスタンスを共有しない（ドコモの 47 分の回と同じ分でよい）。
 */
export const WEATHER_CATCH_UP_CRON = "47 * * * *";

/**
 * 日次の枠を起こす Cron（UTC。`/api/jobs/daily-dispatch`。開発プランの D-50、W13 プランの W13-07）。
 * **10:15 JST と 10:35 JST の 2 回。**
 *
 * GitHub Actions の定時（`build-features.yml` の 00:40・06:00、`evaluate-daily.yml` の 06:40）は、
 * W12 の 5 日とも 4〜11 時間遅れた。来ていない枠だけを `workflow_dispatch` で起こす
 * （`lib/jobs/daily-dispatch.ts`）：1 回目は特徴量（日付を空で。プロファイル・傾向まで動く）、
 * 特徴量が済んでいれば日次評価。**2 回目は 20 分後**——特徴量（2〜3 分）が済んでから日次評価を
 * 起こす（どちらも Storage を重く読むので重ねない。`evaluate-daily.yml` の注記）。
 * **10:15 は W12-07 で手で起こしていた時刻**で、定時の回に来る余地を残す。
 * Web のサービスの仕事なので、推論（ML のサービス）とインスタンスを共有しない。
 */
export const DAILY_DISPATCH_CRONS = ["15 1 * * *", "35 1 * * *"] as const;

/** 日次の枠を起こすルートの上限（秒）。DB を 3 回・GitHub の API を最大 2 回呼ぶだけ。 */
export const DAILY_DISPATCH_MAX_DURATION_S = 60;

/**
 * 月曜の当てはめ直しを起こす Cron（UTC。`/api/jobs/weekly-dispatch`。開発プランの D-52、W15-06）。
 * **月曜 10:45 JST。**
 *
 * GitHub の定時（`weekly-refit.yml` の月曜 01:30 UTC＝10:30 JST）は 6 週続けて 15:00 までに来ず、
 * 何時間も遅れて来る（W15 プランの所見 258）。**日次の枠の 2 回目（10:35）の後**に、その日曜の回が
 * まだ済んでいなければ起こす（日曜の枠はワークフローの前提の門が待つ。D-45）。定時の回に来る余地を
 * 15 分だけ残す。Web のサービスの仕事なので、推論（ML のサービス）とインスタンスを共有しない。
 */
export const WEEKLY_DISPATCH_CRON = "45 1 * * 1";

/** 月曜の当てはめ直しを起こすルートの上限（秒）。DB を 3 回・GitHub の API を最大 2 回呼ぶだけ。 */
export const WEEKLY_DISPATCH_MAX_DURATION_S = 60;

/** GitHub の API の 1 要求の時間切れ（ミリ秒）。2 回呼んでも上限（60 秒）に十分収まる。 */
export const GITHUB_API_TIMEOUT_MS = 10_000;

/**
 * 毎時 Parquet 化の設定（W2 プラン §5.6、§9.2）。
 *
 * 実体は Python（`apps/ml`）にあり、この定数を import できない。値は
 * `apps/ml/bikechance_ml/io/supabase.py` と `supabase/migrations/..._0017_parquet_bucket.sql`
 * にも書かれている。**食い違いは `vercel-crons.test.ts` と本番の 404 で気づく**ので、
 * ここは「TypeScript 側から見た正」を置く場所として使う。
 */

/** 学習用 Parquet を置く Storage バケット。非公開で、サービスロールからのみ読み書きする。 */
export const PARQUET_BUCKET = "gbfs-parquet";

/**
 * Parquet 化の Cron（UTC）。毎時 9 分。
 *
 * 前 1 時間を畳むので、その時間帯の観測がすべて入り終わってから動かす必要がある。
 * ドコモの停滞閾値（W1-42）が最大 4 分強なので、9 分あれば取りこぼさない。
 * 天気アーカイブ（17 分）と時刻をずらし、重い処理を同時に走らせない。
 * **2026-11-17 に 7 分から移した**（D-48、W11 プランの W11-01）：ドコモの推論が 2 分起点
 * （2・7・12…分）になり、7 分の回と同じインスタンスで重なりうるため（W10 プランの所見 244）。
 * 9 分なら、分の中のどの秒に呼ばれても（最長 5 秒）、10 分 45 秒ごろの HELLO の前に終わる。
 */
export const COMPACT_CRON = "9 * * * *";

/**
 * **`ml` サービス全体の**最大実行時間（秒）。`vercel.json` の services.ml.functions に渡す。
 *
 * **Python には route segment config が無い**ので、`maxDuration` を指定できるのは
 * `vercel.json` の glob（`**\/*.py`）1 本だけである。**`/ml/compact` と `/ml/infer/*` に
 * 別々の上限は付けられない**——だから定数も 1 つにしてある（以前は
 * `COMPACT_MAX_DURATION_S` と `INFER_MAX_DURATION_S` の 2 つあり、**同じ物理量に名前が
 * 2 つ付いている**状態だった。食い違いを検査で見張るくらいなら、名前を 1 つにする）。
 *
 * **240 秒にした**（2026-09-13、W5 の PR A。Pro の上限は 300 秒）。
 *
 * | | 実測・見込み |
 * |---|---|
 * | 毎時 Parquet 化 | 1 回 3.1〜3.5 秒（44 万行） |
 * | 推論（ベースライン B3） | 1 サイクル **15〜17 秒**、p95 17 秒 |
 * | 推論（LightGBM を配ると） | HELLO **77.7 秒**（W4 プラン §12 の 127） |
 * | 推論（`active` と `shadow` が両方 LightGBM） | HELLO **約 144 秒**（同 §6.8 の PR N） |
 *
 * **上げても費用は増えない。** Vercel が課金するのは Active CPU で、`maxDuration` は
 * 「ここまでで打ち切る」という上限にすぎない（開発プラン §4.5）。**上げ忘れると
 * W6 の `shadow` が途中で切れる**ので、予測ログと一緒に先に上げておく。
 */
export const ML_MAX_DURATION_S = 240;

/**
 * 先回り推論の Cron（UTC。開発プラン §8.1・D-48、W9 プランの W9-14）。
 *
 * **格子の直後に走らせる。** 推論は基準時刻を 5 分の格子に切り下げ、特徴量は
 * **格子の時刻までに取り込んだ観測**だけを使う（学習と同じ as-of）。だから格子から遅れて
 * 走るほど、同じ予測を遅れて配ることになり、利用者が読む水平が延びる。
 *
 * **フィードの公開に位相を合わせない**（2026-11-03 まで HELLO は `4-59/5` で、「:04 なら
 * 最新の 1〜2 分後に予測できる」としていたが、切り下げで格子の時刻にはまだ無い観測を
 * 待っていただけだった。W9 プランの所見 239）。HELLO は `0-59/5`（:00, :05, …）。
 * **ドコモは `2-59/5`**（格子の 2 分後の分）——**HELLO の周期が終わってから始める**。
 * 2026-11-17 まではドコモが `1-59/5`（格子の 71 秒後）で、HELLO（格子の 45 秒後）と
 * 26 秒しか離れず、HELLO が長い周期で 2 つが同じインスタンスで重なり、`rss_mb` が
 * 積み上がった（直近 7 日の 5.3%、重なると平均 +195 MB、shadow 無しでも 1,615 MB。
 * W10 プランの所見 244）。HELLO は直近 7 日の最長（70 秒）でも格子の 116 秒後に終わるので、
 * **ドコモが 2 分の中のどの秒に呼ばれても重ならない**——Vercel Cron の分の中の起動の秒は、
 * スケジュールを変えると変わる（W11 プランの所見 246）。配る中身は変わらない（基準の観測は
 * 格子の時刻までの最新）。ドコモの公開は格子から約 88 秒 → 2 分 15 秒〜3 分 15 秒ほどになる
 * （D-48、W11-01）。
 *
 * **段階的に入れた（W3-19）。** HELLO だけを 11 時間 5 分・134 サイクル動かし、
 * 失敗 0・HOT 率 100.0%・`n_dead_tup` が 1 周期ぶんで頭打ちになることを確かめてから
 * ドコモを足した（W3 プラン §5.10）。**いまは両系が `vercel.json` に載っている。**
 */
export const INFER_CRON: Readonly<Record<SystemId, string>> = {
  hellocycling: "0-59/5 * * * *",
  "docomo-cycle": "2-59/5 * * * *",
};

/**
 * 天気を DB に取り込む Cron（UTC。`/ml/weather`、W4 プラン §6.4）。毎時 29 分。
 *
 * アーカイブ（`ARCHIVE_WEATHER_CRON`、17 分）の後。**推論と同じ時間に走らせない**——ML の
 * 仕事は同じインスタンスで重なると `rss_mb` が跳ねる（W6 プランの所見 212）。**推論の合間の
 * 毎 5 分の 4 分台に置く**（Parquet 化の 9 分・参照の 05:04 と同じ。W12 プランの W12-05）：
 * ドコモの 27 分の回（27 分 44〜48 秒に起動し、最長 36 秒）の後、30 分の HELLO（45 秒〜）の前。
 * 取り込みは最長 25 秒なので、**29 分の中のどの秒に呼ばれても**どちらとも重ならない（分の中の
 * 起動の秒はスケジュールを変えると変わる。W11 プランの所見 246）。
 *
 * 2026-11-03 に 25 分から 28 分へ（HELLO の推論が 0 分起点になり 25 分が重なるため。W9-14）、
 * **2026-11-26 に 29 分へ**移した——28 分 23 秒ごろからの取り込みは、ドコモが 27 分の後半に
 * 呼ばれて長引くと、その終わりにかかりうる（所見 246）。
 */
export const LOAD_WEATHER_CRON = "29 * * * *";

/**
 * 日次の参照スナップショット（UTC。W3 プラン §14.3）。
 *
 * **`rebuild_geo`（pg_cron `30 19 * * *` ＝ 04:30 JST）の後に走らせる。** 近傍と
 * 行政区画がその日ぶん更新された状態を固めたいので、順番が意味を持つ。属性同期
 * （04:00 JST）→ `rebuild_geo`（04:30 JST）→ ここ（**05:04 JST**）。
 *
 * 前日ぶんを書くので、当日 05:04 の時点で対象の 24 時間はすべて畳み終わっている
 * （毎時 :09 の Parquet 化）。**推論と同じ時間に走らせない**——**推論の合間の毎 5 分の 4 分台に
 * 置く**（天気の取り込みの 29 分・Parquet 化の 9 分と同じ。W12 プランの W12-05）。05:02 の
 * ドコモ（44〜48 秒に起動し、最長 36 秒）は 05:03 の 24 秒までに終わる。参照は最長 54 秒なので、
 * **05:04 の 51 秒までに起動すれば** 05:05 の HELLO（45 秒〜）の前に終わる——分の中の起動の秒は
 * スケジュールを変えると変わるので（W11 プランの所見 246）、マージの翌朝に測る。
 *
 * 2026-11-03 に 05:00 から 05:02 へ（W9-14）、2026-11-17 に 05:03 へ（ドコモが 2 分起点になり、
 * 05:02 の回と重なるため。W11-01）、**2026-11-26 に 05:04 へ**移した——05:03 の 16 秒に起動する
 * 参照は、05:02 のドコモが分の後半に呼ばれて長引くと、その終わりにかかりうる（所見 246）。
 */
export const REFERENCE_CRON = "4 20 * * *";

/**
 * 公開 API `/v1` の設定（開発プラン §8.3、W2 プラン §5.7）。
 */

/** `/v1` の応答の CDN キャッシュ。1 分保持し、その後 2 分は古い値を返しつつ裏で更新する。 */
export const V1_CACHE_CONTROL = "public, s-maxage=60, stale-while-revalidate=120";

/**
 * `/v1` のハンドラの最大実行時間（秒）。
 * DB が詰まったときに 300 秒（Vercel の既定）待たされないよう、短く切る。
 */
export const V1_MAX_DURATION_S = 10;

/** `/v1` から DB へ 1 回問い合わせるときのタイムアウト。maxDuration の内側に収める。 */
export const V1_QUERY_TIMEOUT_MS = 5_000;

/**
 * 「上限なし」とみなす大きさ（W7 プランの W7-05、W6 プラン §14.15・所見 221）。
 *
 * 事業者が番兵の値を宣言・報告するポートがある：HELLO の 26 ポートは宣言の容量 1000、
 * ドコモの 4161 は空き枠 32767、5753 は推定容量 9999。**それ以外の最大は、宣言の容量 116・
 * 空き枠 93（ドコモ）・推定容量 126（ドコモ）**（2026-10-20 の本番）で、はっきり分かれる。
 * 判定は `isCapacityUnbounded`（サーバーの 1 か所）。
 */
export const UNBOUNDED_CAPACITY_MIN = 1000;
