"""Supabase への読み書き（CLAUDE.md §3「副作用は `io/` に分離」）。

PostgREST と Storage の REST を httpx で直に叩く。**psycopg を入れない**理由は
`pyproject.toml` に書いたとおりで、1 時間ぶんは 60 行に満たず、経路を 2 本にしない。

秘密の扱い（CLAUDE.md §5）：
  * キーは**ヘッダにだけ**載せる。URL とクエリには決して入れない
  * 例外の文言は必ず `redact()` を通す。httpx の例外は要求 URL を抱えている
  * 失敗は `SupabaseError` に詰め替えて上げる。素の例外のままだと文脈が消える

**読むだけの要求（GET）は、一時的な不調のときに 1 度だけ取り直す**（W11 の PR S、W11 プランの
所見 245）。通信の例外（切断・時間切れ）と 5xx だけで、4xx（要求の誤り・権限・無い）は取り直さない。
**書く要求（POST の RPC・UPSERT・置く）は取り直さない**——同じものを 2 度書く道を作らない。
"""

import json
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Final

import httpx

from bikechance_ml.config import Config, StorageConfig
from bikechance_ml.features.reference import (
    NeighborRow,
    StationAttributeRow,
    StationGeoRow,
    StationStatusRow,
)
from bikechance_ml.features.weather import SERIES as WEATHER_SERIES
from bikechance_ml.features.weather import WeatherRow
from bikechance_ml.io.range_file import Piece
from bikechance_ml.jobs.drop_cells import DailyMetric
from bikechance_ml.jobs.snapshot_table import Snapshot, StationRow
from bikechance_ml.jobs.weather_archive import SERIES as ARCHIVE_SERIES
from bikechance_ml.jobs.weather_archive import PendingIssue
from bikechance_ml.json_shape import (
    ShapeError,
    as_bool,
    as_dict,
    as_float,
    as_int,
    as_int_list,
    as_list,
    as_str,
    field,
)
from bikechance_ml.models.registry import Registered
from bikechance_ml.redact import redact

#: Parquet を置くバケット。0017 で作る。値の出どころはマイグレーションと
#: `packages/shared/src/constants.ts`（`PARQUET_BUCKET`）と一致させる。
PARQUET_BUCKET: Final[str] = "gbfs-parquet"

#: Parquet の Content-Type。IANA 登録済みの型で、バケットの `allowed_mime_types` と揃える。
PARQUET_CONTENT_TYPE: Final[str] = "application/vnd.apache.parquet"

#: 予測ログを置くバケット。0042 で作る。**`gbfs-parquet` に相乗りさせない**——あちらは
#: 無期限で、こちらは 12 か月保持である（D-24）。中身は同じ Parquet でも、
#: **寿命と作り直し方が違うものを混ぜると保持を別々に決められない**
#: （W3 プラン §12 の 106 と同じ判断）。形は `jobs/forecast_log.py`。
FORECAST_LOG_BUCKET: Final[str] = "forecast-log"

#: 台帳の 1 ページ。14,900 件なら 4 往復（5,000 が 3 回と、空のページ 1 回）で済む。
STATION_PAGE_SIZE: Final[int] = 5_000

#: 近傍の 1 ページ。1 行が小さいので大きく取る（HELLO は約 8.6 万行）。
NEIGHBOR_PAGE_SIZE: Final[int] = 10_000

#: スナップショットの 1 ページ。1 行が 5,800〜14,900 要素の配列 4 本なので小さく刻む。
SNAPSHOT_PAGE_SIZE: Final[int] = 24

#: 基準の観測（`read_base_observed_at`）を遡る幅。**鮮度の判定ではない**（それは推論の
#: `MAX_STALENESS_S`）。月のパーティションを遡り続けないための区切りで、上流が 1 日より
#: 長く止まれば基準が無いとして飛ばす（止まっている間は新しい観測が無いので、どのみち飛ばす）。
BASE_LOOKBACK: Final[timedelta] = timedelta(days=1)

#: 予報の 1 ページ。1 行は 8 要素の配列 3 本なので、台帳と同じくらいの大きさで刻める。
WEATHER_PAGE_SIZE: Final[int] = 5_000

#: 日次評価を読むページの長さ（1 日 1 版 240 行。7 日 × 2 版で 3,360 行）。
METRICS_PAGE_SIZE: Final[int] = 1_000

#: ページ送りの上限。`offset` が効かない相手に当たっても無限に回らないための歯止め。
#: 台帳 14,900 件でも 4 往復で終わるので、100 は十分に余裕がある。
MAX_PAGES: Final[int] = 100

#: 応答本文をエラーに載せる上限。全部載せると 1 行が数 MB になり得る。
MAX_ERROR_CHARS: Final[int] = 200

#: 「無い」を正常系として扱うための状態コード。
HTTP_NOT_FOUND: Final[int] = 404

#: Range 要求に応えた（一部を返した）ときの状態コード。
HTTP_PARTIAL_CONTENT: Final[int] = 206

#: `Content-Range` の形（`bytes 始まり-終わり/全体`。終わりを含む）。**全体が `*` なら読まない。**
CONTENT_RANGE: Final[re.Pattern[str]] = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")

#: Storage が「無い」を表すときに本文へ入れる符号。**HTTP の状態コードは 400 で来る。**
STORAGE_NOT_FOUND_CODES: Final[frozenset[str]] = frozenset({"NoSuchKey", "NotFound"})

#: 1 要求のタイムアウト（秒）。maxDuration 120 秒の内側に収める。
REQUEST_TIMEOUT_S: Final[float] = 30.0
CONNECT_TIMEOUT_S: Final[float] = 10.0

#: 取り直す前の待ち（秒）。切れた直後にすぐ叩くと、同じ不調に当たりやすい。
RETRY_WAIT_S: Final[float] = 1.0

#: **取り直す回だけ**時間切れを短くする（秒）。1 度目は縮めない——本番では遅くても読めた周期が
#: ある（2026-11-08 17:25 の HELLO は観測 20.8 秒・プロファイル 33.0 秒で ok）。1 度目で応えなかった
#: 相手を、もう 30 秒は待たない：1 要求の最長は 30 + 1 + 15 = 46 秒で、周期（300 秒）と
#: maxDuration（240 秒）の内に収まる。
RETRY_READ_TIMEOUT_S: Final[float] = 15.0
RETRY_CONNECT_TIMEOUT_S: Final[float] = 5.0

#: これ以上の状態コードは相手の一時的な不調とみて取り直す（5xx）。
HTTP_SERVER_ERROR: Final[int] = 500

#: Parquet の取得は数 MB になるので長めに取る（分析用。Cron の経路では使わない）。
DOWNLOAD_TIMEOUT_S: Final[float] = 120.0


@dataclass(frozen=True)
class SupabaseFailure:
    """失敗の文脈。**URL と秘密は入らない。**"""

    phase: str
    status: int | None
    error_name: str
    message: str

    def describe(self) -> str:
        return f"{self.phase}/{self.error_name}: {self.message}"

    def label(self) -> str:
        """記録に残す短い名前（`段/例外の名前`、状態があれば添える）。**本文は入れない。**"""
        status = "" if self.status is None else f" {self.status}"
        return f"{self.phase}/{self.error_name}{status}"


class SupabaseError(RuntimeError):
    def __init__(self, failure: SupabaseFailure) -> None:
        self.failure = failure
        super().__init__(failure.describe())


def error_label(cause: BaseException) -> str:
    """失敗の記録の名前。**`SupabaseError` は段・例外の名前・状態を括弧に入れる**（所見 245）。

    例外の名前だけでは、切断か時間切れか 5xx かを記録から言えない。本文（応答・例外の文言）は
    入れない——伏せ字にしてあっても、記録の欄に長い文を置く理由が無い。
    """
    name = type(cause).__name__
    return f"{name}({cause.failure.label()})" if isinstance(cause, SupabaseError) else name


def is_missing_object(http_status: int, body: str) -> bool:
    """Storage の応答が「オブジェクトが無い」を表しているか。

    **Supabase Storage は 404 を HTTP 400 で返す**（実測 2026-09-08、本文は
    `{"statusCode":"404","error":"not_found","message":"Object not found",
    "code":"NoSuchKey"}`）。重複アップロードを 400 で返すのと同じ癖で、
    W3 プラン §12 の 84 と同じ形をしている。

    **状態コードだけで判断しない。** 400 をすべて「無い」と読むと、権限エラーや
    要求の誤りまで「無い」に化けて、欠測として静かに集計から抜ける。
    """
    if http_status == HTTP_NOT_FOUND:
        return True
    if http_status not in {400, 404}:
        return False
    try:
        document = json.loads(body)
    except ValueError:
        return False
    if not isinstance(document, dict):
        return False
    return str(document.get("statusCode")) == str(HTTP_NOT_FOUND) or (
        str(document.get("code")) in STORAGE_NOT_FOUND_CODES
    )


def _iso_z(at: datetime) -> str:
    """PostgREST に渡す時刻。**必ず UTC に直してから**、`+` を含まない形にする。

    `Z` を付けるだけだと、JST の値を渡されたときに 9 時間ずれた区間を読んでしまう。
    符号化の揺れ（`+` が空白になる）も避けられる。
    """
    return f"{at.astimezone(UTC):%Y-%m-%dT%H:%M:%S}Z"


class SupabaseIo:
    """PostgREST と Storage の入り口。呼ぶ側は `httpx` を知らなくてよい。"""

    def __init__(
        self, config: Config, client: httpx.Client, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self._config = config
        self._client = client
        self._secrets = (config.supabase_secret_key, config.cron_secret, config.supabase_url)
        self._sleep = sleep
        #: 取り直した要求（`段/理由`）。**並行に呼ばれる**（`io/fanout`）ので `append` だけで足す
        self._retried: list[str] = []

    def retries(self) -> tuple[str, ...]:
        """この口で取り直した要求（`段/理由`。古い順）。**1 回の推論ぶん**——口は要求ごとに作る。"""
        return tuple(self._retried)

    # ── 低レベル ────────────────────────────────────────────────
    def _headers(self) -> dict[str, str]:
        key = self._config.supabase_secret_key
        return {"apikey": key, "Authorization": f"Bearer {key}"}

    def _mask(self, text: str) -> str:
        return redact(text, self._secrets)[:MAX_ERROR_CHARS]

    def _get(
        self, url: str, phase: str, headers: Mapping[str, str], params: Mapping[str, str] | None
    ) -> httpx.Response:
        """読むだけの要求。**通信の例外と 5xx のときだけ、待ってから 1 度だけ取り直す。**

        2 度目の失敗（例外も 5xx も）は、呼ぶ側が今までどおり `SupabaseError` に詰め替える。
        """
        try:
            response = self._client.request("GET", url, params=params, headers=headers)
        except httpx.TransportError as cause:
            self._retried.append(f"{phase}/{type(cause).__name__}")
        else:
            if response.status_code < HTTP_SERVER_ERROR:
                return response
            self._retried.append(f"{phase}/HttpStatus {response.status_code}")
        self._sleep(RETRY_WAIT_S)
        timeout = httpx.Timeout(RETRY_READ_TIMEOUT_S, connect=RETRY_CONNECT_TIMEOUT_S)
        return self._client.request("GET", url, params=params, headers=headers, timeout=timeout)

    def _request(
        self,
        method: str,
        path: str,
        phase: str,
        *,
        params: Mapping[str, str] | None = None,
        json: object = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        merged = {**self._headers(), **(headers or {})}
        url = f"{self._config.supabase_url}{path}"
        try:
            if method == "GET":
                response = self._get(url, phase, merged, params)
            else:
                response = self._client.request(
                    method, url, params=params, json=json, content=content, headers=merged
                )
        except httpx.HTTPError as cause:
            # 例外の文言は要求 URL を含む。再送出せず、伏せ字にしてから詰め替える
            raise SupabaseError(
                SupabaseFailure(phase, None, type(cause).__name__, self._mask(str(cause)))
            ) from None
        if response.is_success:
            return response
        raise SupabaseError(
            SupabaseFailure(phase, response.status_code, "HttpStatus", self._mask(response.text))
        )

    def _rows(self, path: str, params: Mapping[str, str], where: str) -> list[object]:
        response = self._request("GET", path, "rest", params=params)
        try:
            return as_list(response.json(), where)
        except (ShapeError, ValueError) as cause:
            raise SupabaseError(
                SupabaseFailure("parse", None, type(cause).__name__, self._mask(str(cause)))
            ) from None

    def _paged(self, path: str, params: Mapping[str, str], page: int, where: str) -> list[object]:
        """`limit` / `offset` で全ページを読む。**空のページが来るまで続ける。**

        「ページ長未満なら終わり」にしない。PostgREST には `max-rows` という
        サーバ側の上限があり、これが要求した `limit` より小さいと**短いページが返り、
        そこで打ち切ると台帳が黙って欠ける**。1 往復増えるだけなので、0 件を見るまで回す。

        並び順は一意な列（`idx` / `observed_at`）で固定してあるので、`offset` で
        ずらしても行が飛んだり重複したりしない。
        """
        rows: list[object] = []
        for _ in range(MAX_PAGES):
            page_params = {**params, "limit": str(page), "offset": str(len(rows))}
            received = self._rows(path, page_params, where)
            if not received:
                return rows
            rows.extend(received)
        raise SupabaseError(
            SupabaseFailure("rest", None, "TooManyPages", f"{where}: ページが {MAX_PAGES} を超えた")
        )

    # ── 読み出し ────────────────────────────────────────────────
    def list_active_systems(self) -> tuple[str, ...]:
        """収集中のシステム。**Python 側に一覧を二重化しない**ため DB から読む。"""
        rows = self._rows(
            "/rest/v1/systems",
            {"select": "system_id", "is_active": "is.true", "order": "system_id.asc"},
            "systems",
        )
        return tuple(
            as_str(field(as_dict(row, "systems"), "system_id", "systems"), "system_id")
            for row in rows
        )

    def list_stations(self, system_id: str) -> tuple[StationRow, ...]:
        rows = self._paged(
            "/rest/v1/stations",
            {"select": "station_id,idx", "system_id": f"eq.{system_id}", "order": "idx.asc"},
            STATION_PAGE_SIZE,
            "stations",
        )
        return tuple(_to_station_row(row) for row in rows)

    def list_snapshots(
        self, system_id: str, start: datetime, end: datetime
    ) -> tuple[Snapshot, ...]:
        """半開区間 `[start, end)` のスナップショット。`observed_at` の昇順。"""
        rows = self._paged(
            "/rest/v1/status_snapshots",
            {
                "select": "observed_at,fetched_at,bikes,docks,flags,reported_age_s",
                "system_id": f"eq.{system_id}",
                # 同じ列に 2 つの条件を掛けるので `and` にまとめる。
                # `observed_at` を 2 回書くとクエリで衝突する
                "and": f"(observed_at.gte.{_iso_z(start)},observed_at.lt.{_iso_z(end)})",
                "order": "observed_at.asc",
            },
            SNAPSHOT_PAGE_SIZE,
            "status_snapshots",
        )
        return tuple(_to_snapshot(row) for row in rows)

    # ── 参照データ（特徴量パイプライン。W3 プラン §9.5）──────────
    def list_station_geo(self, system_id: str) -> tuple[StationGeoRow, ...]:
        """台帳と行政区画コード。**`is_active` は読まない**（生存者バイアス）。"""
        rows = self._paged(
            "/rest/v1/stations",
            {
                "select": "station_id,first_seen_at,pref_code,muni_code",
                "system_id": f"eq.{system_id}",
                "order": "station_id.asc",
            },
            STATION_PAGE_SIZE,
            "stations",
        )
        return tuple(_to_station_geo(row) for row in rows)

    def list_station_attributes(self, system_id: str) -> tuple[StationAttributeRow, ...]:
        """現行の属性。`raw` から HELLO / ドコモ固有の項目を取り出す。"""
        rows = self._paged(
            "/rest/v1/station_attributes",
            {
                "select": "station_id,lat,lon,capacity,raw",
                "system_id": f"eq.{system_id}",
                "valid_to": "is.null",
                "order": "station_id.asc",
            },
            STATION_PAGE_SIZE,
            "station_attributes",
        )
        return tuple(_to_station_attribute(row) for row in rows)

    def list_neighbors(self, system_id: str) -> tuple[NeighborRow, ...]:
        """半径 500 m の近傍（起点がこのシステムのもの）。相手は別システムでもよい。"""
        rows = self._paged(
            "/rest/v1/station_neighbors",
            {
                "select": "station_id,nb_system_id,nb_station_id,distance_m,same_system",
                "system_id": f"eq.{system_id}",
                "order": "station_id.asc,nb_station_id.asc",
            },
            NEIGHBOR_PAGE_SIZE,
            "station_neighbors",
        )
        return tuple(_to_neighbor(row) for row in rows)

    def list_holidays(self) -> tuple[date, ...]:
        """内閣府 CSV の祝日。**年末年始とお盆は入っていない**（暦の規則）。"""
        rows = self._paged(
            "/rest/v1/jp_holidays",
            {"select": "holiday_date", "order": "holiday_date.asc"},
            STATION_PAGE_SIZE,
            "jp_holidays",
        )
        return tuple(
            date.fromisoformat(
                as_str(field(as_dict(row, "jp_holidays"), "holiday_date", "jp_holidays"), "date")
            )
            for row in rows
        )

    # ── 推論（W3 プラン §5.10）────────────────────────────────
    def read_base_observed_at(self, system_id: str, at: datetime) -> datetime | None:
        """**格子の時刻 `at` までに取り込んだ最新の観測**の時刻。**予測の基準**になる。

        特徴量の as-of（`features/asof.py`：`fetched_at <= t` の中で `observed_at` が最大）と
        同じ規則。**`feed_state.last_observed_at`（いまの最新）ではない**——推論は格子に
        切り下げた時刻までの観測しか使わないので、その後に取り込んだ観測を基準と書くと、
        画面の「時点」と鮮度の切りが、使っていない観測を指す（W9 プランの所見 239）。

        遡るのは `BASE_LOOKBACK` まで（月のパーティションを遡り続けない）。それより前に
        しか観測が無ければ None で、推論は行を作らずに飛ばす。
        """
        rows = self._rows(
            "/rest/v1/status_snapshots",
            {
                "select": "observed_at",
                "system_id": f"eq.{system_id}",
                # 2 つの列の条件を `and` にまとめる（`list_snapshots` と同じ書き方）
                "and": (
                    f"(fetched_at.lte.{_iso_z(at)},observed_at.gte.{_iso_z(at - BASE_LOOKBACK)})"
                ),
                "order": "observed_at.desc",
                "limit": "1",
            },
            "status_snapshots",
        )
        if not rows:
            return None
        value = as_dict(rows[0], "status_snapshots").get("observed_at")
        return None if value is None else _to_datetime(as_str(value, "observed_at"))

    def list_station_status(self, system_id: str) -> tuple[StationStatusRow, ...]:
        """最新状態（1 ポート 1 行）。**`-1` は「一度も観測されていない」。**"""
        rows = self._paged(
            "/rest/v1/station_status_latest",
            {
                "select": "station_id,bikes,docks,flags,is_present",
                "system_id": f"eq.{system_id}",
                "order": "station_id.asc",
            },
            STATION_PAGE_SIZE,
            "station_status_latest",
        )
        return tuple(_to_station_status(row) for row in rows)

    def begin_inference(
        self, system_id: str, base_observed_at: datetime, model_version: str
    ) -> int | None:
        """推論を掴む。**既に同じ観測時刻があれば None**（二重推論を止める）。"""
        response = self._request(
            "POST",
            "/rest/v1/rpc/begin_inference",
            "rest",
            json={
                "p_system_id": system_id,
                "p_base_observed_at": _iso_z(base_observed_at),
                "p_model_version": model_version,
            },
        )
        fields = as_dict(response.json(), "begin_inference")
        if not as_bool(field(fields, "claimed", "begin_inference"), "claimed"):
            return None
        return as_int(field(fields, "id", "begin_inference"), "id")

    def finish_inference(
        self,
        run_id: int,
        status: str,
        n_rows: int,
        duration_ms: int,
        error: str | None = None,
        detail: Mapping[str, object] | None = None,
    ) -> None:
        self._request(
            "POST",
            "/rest/v1/rpc/finish_inference",
            "rest",
            json={
                "p_id": run_id,
                "p_status": status,
                "p_n_rows": n_rows,
                "p_duration_ms": duration_ms,
                "p_error": error,
                "p_detail": None if detail is None else dict(detail),
            },
        )

    def upsert_forecasts(self, rows: Sequence[Mapping[str, object]]) -> int:
        """予測をまとめて書く。**1 回の往復で送る量は呼ぶ側が刻む。**"""
        if not rows:
            return 0
        response = self._request(
            "POST", "/rest/v1/rpc/upsert_forecasts", "rest", json={"p_rows": list(rows)}
        )
        return as_int(response.json(), "upsert_forecasts")

    # ── モデルの登録簿（W4 プラン §6.5）──────────────────────
    def active_model(self) -> Registered | None:
        """いま配る版。**登録が無ければ None**（呼ぶ側が止める）。"""
        return self._one_model({"status": "eq.active"})

    def find_model(self, model_version: str) -> Registered | None:
        """版を名指しで引く（候補を手で試すとき）。"""
        return self._one_model({"model_version": f"eq.{model_version}"})

    def shadow_model(self) -> Registered | None:
        """いま shadow の版（W6 の PR E）。**無ければ None**——shadow は無いのが普通である。

        2 つ以上無いことは、0038 の部分一意索引（`model_versions_one_shadow`）が守る。
        """
        return self._one_model({"status": "eq.shadow"})

    def _one_model(self, where: Mapping[str, str]) -> Registered | None:
        rows = self._rows(
            "/rest/v1/model_versions",
            {
                "select": "model_version,kind,status,feature_set,artifact_path",
                **where,
                "limit": "1",
            },
            "model_versions",
        )
        return None if not rows else _to_registered(rows[0])

    def register_model_version(self, row: Mapping[str, object]) -> str:
        """候補を登録する。**`active` にはできない**（0038 の RPC が弾く）。"""
        response = self._request(
            "POST", "/rest/v1/rpc/register_model_version", "rest", json={"p_row": dict(row)}
        )
        fields = as_dict(response.json(), "register_model_version")
        return as_str(field(fields, "model_version", "register"), "model_version")

    def model_metrics(self, model_version: str) -> dict[str, object] | None:
        """その版の `metrics`（`--score-only` が測り直しと照らす。E3）。**無ければ None。**"""
        rows = self._rows(
            "/rest/v1/model_versions",
            {"select": "metrics", "model_version": f"eq.{model_version}", "limit": "1"},
            "model_versions",
        )
        if not rows:
            return None
        return as_dict(field(as_dict(rows[0], "model_versions"), "metrics", "model"), "metrics")

    def promoted_at(self, model_version: str) -> datetime | None:
        """その版を active にした時刻（0038 の `promoted_at`）。**無ければ None。**"""
        rows = self._rows(
            "/rest/v1/model_versions",
            {"select": "promoted_at", "model_version": f"eq.{model_version}", "limit": "1"},
            "model_versions",
        )
        if not rows:
            return None
        value = field(as_dict(rows[0], "model_versions"), "promoted_at", "model")
        return None if value is None else _to_datetime(as_str(value, "promoted_at"))

    # ── 当てはめ直しの自動化（W8 の PR G）──────────────────────
    def latest_ok_run(self, job_name: str, date_key: str, day: date) -> datetime | None:
        """`job_name` の `ok` で、`detail.<date_key>` が `day` の行の、いちばん新しい始まり。"""
        rows = self._rows(
            "/rest/v1/job_runs",
            {
                "select": "started_at",
                "job_name": f"eq.{job_name}",
                "status": "eq.ok",
                f"detail->>{date_key}": f"eq.{day.isoformat()}",
                "order": "started_at.desc",
                "limit": "1",
            },
            "job_runs",
        )
        if not rows:
            return None
        started = field(as_dict(rows[0], "job_runs"), "started_at", "job_runs")
        return _to_datetime(as_str(started, "started_at"))

    def list_daily_metrics(
        self, versions: Sequence[str], first: date, last: date
    ) -> tuple[DailyMetric, ...]:
        """日次評価（0050）の、版と日の範囲の行。**ページを空になるまで読む**（`_paged`）。"""
        rows = self._paged(
            "/rest/v1/model_daily_metrics",
            {
                "select": "model_version,metric_date,system_id,target,h_min,bucket,n,brier",
                "model_version": f"in.({','.join(versions)})",
                "and": f"(metric_date.gte.{first.isoformat()},metric_date.lte.{last.isoformat()})",
                "order": "model_version,metric_date,system_id,target,h_min,bucket",
            },
            METRICS_PAGE_SIZE,
            "model_daily_metrics",
        )
        return tuple(_to_daily_metric(row) for row in rows)

    # ── 天気（W4 プラン §6.4）────────────────────────────────
    def list_weather_pending(self, since: datetime, limit: int) -> tuple[PendingIssue, ...]:
        """まだ取り込んでいない発行を、古い順に。**下限を必ず渡す。**

        `v_weather_pending` は時刻で切っていない（保守の保持期間と二重管理にしない
        ため。0037）ので、**保持期間より短い窓を呼ぶ側が添える**。添えないと、
        30 日で消えた発行が「未処理」として蘇り、取り込みと削除を繰り返す。
        """
        rows = self._rows(
            "/rest/v1/v_weather_pending",
            {
                "select": "hour_epoch_s,issued_hour,available_at,n_cells,n_loaded",
                "available_at": f"gte.{_iso_z(since)}",
                "order": "available_at.asc",
                "limit": str(limit),
            },
            "v_weather_pending",
        )
        return tuple(_to_pending_issue(row) for row in rows)

    def list_weather(self, start: datetime, end: datetime) -> tuple[WeatherRow, ...]:
        """`available_at` が半開区間 `[start, end)` に入る予報。

        **これは読み込み量の都合であって、リークを止める規律ではない。**
        どの発行を使ってよいかを決めるのは `features/weather.py` の 1 か所である。
        """
        rows = self._paged(
            "/rest/v1/weather_hourly",
            {
                "select": "cell_lat_idx,cell_lon_idx,issued_hour,available_at,"
                + ",".join(WEATHER_SERIES),
                "and": f"(available_at.gte.{_iso_z(start)},available_at.lt.{_iso_z(end)})",
                "order": "available_at.asc,cell_lat_idx.asc,cell_lon_idx.asc",
            },
            WEATHER_PAGE_SIZE,
            "weather_hourly",
        )
        return tuple(_to_weather_row(row) for row in rows)

    def oldest_weather_issue(self) -> datetime | None:
        """`weather_hourly` にいちばん古く残っている発行。**次に消えるもの。**

        保持は 30 日なので、これが「あと何日で生アーカイブから戻すしかなくなるか」を
        表す（W4 プラン §6.8 の PR L）。1 行も無ければ `None`。
        """
        rows = self._rows(
            "/rest/v1/weather_hourly",
            {"select": "issued_hour", "order": "issued_hour.asc", "limit": "1"},
            "weather_hourly",
        )
        if not rows:
            return None
        fields = as_dict(rows[0], "weather_hourly")
        return _to_datetime(as_str(field(fields, "issued_hour", "weather"), "issued_hour"))

    def list_weather_issue(self, issued_hour: datetime) -> tuple[WeatherRow, ...]:
        """1 発行ぶんを**全系列**で読む（`weather_code` も含む）。

        `list_weather` が 3 系列に絞るのは読み込み量の都合だが、**生アーカイブと
        突き合わせるときは絞ってはいけない**——絞った先だけを比べると、比べていない
        列がずれていても「一致した」と言ってしまう（PR L）。
        """
        rows = self._paged(
            "/rest/v1/weather_hourly",
            {
                "select": "cell_lat_idx,cell_lon_idx,issued_hour,available_at,"
                + ",".join(ARCHIVE_SERIES),
                "issued_hour": f"eq.{_iso_z(issued_hour)}",
                "order": "cell_lat_idx.asc,cell_lon_idx.asc",
            },
            WEATHER_PAGE_SIZE,
            "weather_hourly",
        )
        return tuple(_to_weather_row(row, ARCHIVE_SERIES) for row in rows)

    def upsert_weather_hourly(self, rows: Sequence[Mapping[str, object]]) -> int:
        """予報をまとめて書く。**同じ発行を入れ直しても結果は変わらない。**"""
        if not rows:
            return 0
        response = self._request(
            "POST", "/rest/v1/rpc/upsert_weather_hourly", "rest", json={"p_rows": list(rows)}
        )
        return as_int(response.json(), "upsert_weather_hourly")

    def upsert_capacity_est(self, rows: Sequence[Mapping[str, object]]) -> int:
        """ポートの大きさをまとめて書く（0045）。**同じ日を入れ直しても結果は変わらない。**

        `/v1` はこの数を DB からしか読めない（Storage を読ませない。CLAUDE.md §5）。
        **数えるのは `features/reference_snapshot.py` の 1 か所**で、ここは写すだけである。
        """
        if not rows:
            return 0
        response = self._request(
            "POST", "/rest/v1/rpc/upsert_capacity_est", "rest", json={"p_rows": list(rows)}
        )
        return as_int(response.json(), "upsert_capacity_est")

    def upsert_station_trend(self, rows: Sequence[Mapping[str, object]]) -> int:
        """ふだんの傾向をまとめて書く（0059、D-47）。**1 回の往復で送る量は呼ぶ側が刻む。**

        **古い版では上書きしない**（関数の側で弾く）ので、戻り値は実際に書いた行の数。
        """
        if not rows:
            return 0
        response = self._request(
            "POST", "/rest/v1/rpc/upsert_station_trend", "rest", json={"p_rows": list(rows)}
        )
        return as_int(response.json(), "upsert_station_trend")

    # ── 書き込み ────────────────────────────────────────────────
    def upload_parquet(self, path: str, body: bytes) -> None:
        """同じパスに上書きする。同じ時間帯を 2 回処理しても結果が変わらない。"""
        self.upload(PARQUET_BUCKET, path, body, PARQUET_CONTENT_TYPE)

    def upload_forecast_log(self, path: str, body: bytes) -> None:
        """予測ログの 1 サイクルぶんを置く（D-24）。

        **同じパスに上書きする。** パスは `(基準時刻, 版)` で決まるので、同じ観測に
        対する 2 度目は同じ中身になる。
        """
        self.upload(FORECAST_LOG_BUCKET, path, body, PARQUET_CONTENT_TYPE)

    def list_forecast_log(self, prefix: str, limit: int) -> tuple[str, ...]:
        """予測ログの 1 階層を並べる（W5 プラン §6.12 の PR L）。"""
        return self.list_objects(FORECAST_LOG_BUCKET, prefix, limit)

    def list_objects(self, bucket: str, prefix: str, limit: int) -> tuple[str, ...]:
        """Storage の 1 階層を並べる。**無い階層は空**（例外にしない）。

        **返すのは `prefix` からの相対名**（Storage の list はそう返す）。`sortBy` を
        付けるのは**同じ入力から同じ並びを得る**ため——測り直したときに順序だけが
        違う要約が出ると、差分を読むのに手間がかかる。

        **有無を確かめるのにも使う**（`build_profiles --skip-if-exists`）。`HEAD` は、無い
        オブジェクトに本文の無い 400 を返すので、「無い」と別の誤りを見分けられない
        （2026-09-27 に本番で確かめた）。
        """
        response = self._request(
            "POST",
            f"/storage/v1/object/list/{bucket}",
            "storage",
            json={
                "prefix": prefix,
                "limit": limit,
                "sortBy": {"column": "name", "order": "asc"},
            },
        )
        rows = as_list(response.json(), "storage.list")
        return tuple(as_str(as_dict(one, "storage.list").get("name"), "name") for one in rows)

    def remove_objects(self, bucket: str, paths: Sequence[str]) -> tuple[str, ...]:
        """Storage のオブジェクトを消す（D-28 の ③、W8 の PR D）。**消えた名前を返す。**

        一括削除（`DELETE /storage/v1/object/{bucket}`、本文の `prefixes`）は、**消したものだけを
        フルパスで返し、無かった名前は返さない**（2026-10-27 に手元の Storage で確かめた）。
        **空なら呼ばない**——空の `prefixes` は 400 で断られる。
        """
        if not paths:
            return ()
        response = self._request(
            "DELETE", f"/storage/v1/object/{bucket}", "storage", json={"prefixes": list(paths)}
        )
        rows = as_list(response.json(), "storage.remove")
        return tuple(as_str(as_dict(one, "storage.remove").get("name"), "name") for one in rows)

    def download_forecast_log(self, path: str) -> bytes | None:
        """予測ログの 1 サイクルぶんを取る。**無ければ None。**"""
        return self.download(FORECAST_LOG_BUCKET, path)

    def download_parquet(self, path: str) -> bytes | None:
        """実測の Parquet を取る。**畳んでいない時間帯は単に無い。**"""
        return self.download(PARQUET_BUCKET, path)

    def upsert_model_daily_metrics(self, rows: Sequence[Mapping[str, object]]) -> int:
        """日次評価の結果をまとめて書く（0050）。**主キーで衝突させるので増えない。**"""
        if not rows:
            return 0
        response = self._request(
            "POST",
            "/rest/v1/rpc/upsert_model_daily_metrics",
            "rest",
            json={"p_rows": list(rows)},
        )
        return as_int(response.json(), "upsert_model_daily_metrics")

    def upload(self, bucket: str, path: str, body: bytes, content_type: str) -> None:
        """Storage の 1 オブジェクトを置く（上書き）。"""
        self._request(
            "POST",
            f"/storage/v1/object/{bucket}/{path}",
            "storage",
            content=body,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )

    def job_started(self, job_name: str) -> int:
        response = self._request(
            "POST", "/rest/v1/rpc/job_started", "rest", json={"p_job_name": job_name}
        )
        return as_int(response.json(), "job_started")

    def _object_url(self, bucket: str, path: str) -> str:
        return f"{self._config.supabase_url}/storage/v1/object/{bucket}/{path}"

    def download_range(self, bucket: str, path: str, byte_range: str) -> Piece | None:
        """Storage の 1 オブジェクトの**一部**を取る（Range 要求。W6 の PR D）。**無ければ None。**

        206 なら `Content-Range` から始まりと全体の大きさを読む。**範囲を無視して 200 で全体が
        返っても読める**（始まり 0・大きさは本文の長さ）。版は `ETag` で持ち、1 回の読みの中で
        揃っているかは `io/range_file.py` が確かめる（応答は Cloudflare のキャッシュを通る）。
        """
        headers = {**self._headers(), "Range": byte_range}
        try:
            response = self._get(self._object_url(bucket, path), "storage", headers, None)
        except httpx.HTTPError as cause:
            raise SupabaseError(
                SupabaseFailure("storage", None, type(cause).__name__, self._mask(str(cause)))
            ) from None
        if response.status_code == HTTP_PARTIAL_CONTENT:
            return _to_piece(response)
        if response.is_success:
            body = response.content
            return Piece(start=0, body=body, size=len(body), etag=response.headers.get("etag"))
        if is_missing_object(response.status_code, response.text):
            return None
        raise SupabaseError(
            SupabaseFailure(
                "storage", response.status_code, "HttpStatus", self._mask(response.text)
            )
        )

    def download(self, bucket: str, path: str) -> bytes | None:
        """Storage の 1 オブジェクトを取る。**無ければ None**（例外にしない）。

        分析（`analysis/`）が Parquet を読むために使う。畳んでいない時間帯は
        単に存在しないので、「無い」は正常系として扱えたほうがよい。
        """
        try:
            response = self._get(self._object_url(bucket, path), "storage", self._headers(), None)
        except httpx.HTTPError as cause:
            raise SupabaseError(
                SupabaseFailure("storage", None, type(cause).__name__, self._mask(str(cause)))
            ) from None
        if response.is_success:
            return response.content
        if is_missing_object(response.status_code, response.text):
            return None
        raise SupabaseError(
            SupabaseFailure(
                "storage", response.status_code, "HttpStatus", self._mask(response.text)
            )
        )

    def job_finished(self, run_id: int, status: str, detail: Mapping[str, object]) -> None:
        self._request(
            "POST",
            "/rest/v1/rpc/job_finished",
            "rest",
            json={"p_id": run_id, "p_status": status, "p_detail": dict(detail)},
        )


def _to_piece(response: httpx.Response) -> Piece:
    """206 の応答を `Piece` にする。**`Content-Range` と本文の長さが食い違えば止める。**"""
    matched = CONTENT_RANGE.match(response.headers.get("content-range", ""))
    if matched is None:
        raise SupabaseError(
            SupabaseFailure(
                "storage", response.status_code, "ContentRange", "Content-Range を読めない"
            )
        )
    start, last, size = (int(one) for one in matched.groups())
    body = response.content
    if last - start + 1 != len(body):
        raise SupabaseError(
            SupabaseFailure(
                "storage", response.status_code, "ContentRange", "本文の長さが範囲と違う"
            )
        )
    return Piece(start=start, body=body, size=size, etag=response.headers.get("etag"))


def _to_registered(row: object) -> Registered:
    fields = as_dict(row, "model_versions")
    return Registered(
        model_version=as_str(field(fields, "model_version", "model"), "model_version"),
        kind=as_str(field(fields, "kind", "model"), "kind"),
        feature_set=as_str(field(fields, "feature_set", "model"), "feature_set"),
        artifact_path=as_str(field(fields, "artifact_path", "model"), "artifact_path"),
        status=as_str(field(fields, "status", "model"), "status"),
    )


def _to_daily_metric(row: object) -> DailyMetric:
    fields = as_dict(row, "model_daily_metrics")
    return DailyMetric(
        model_version=as_str(field(fields, "model_version", "metrics"), "model_version"),
        metric_date=date.fromisoformat(as_str(field(fields, "metric_date", "metrics"), "date")),
        system_id=as_str(field(fields, "system_id", "metrics"), "system_id"),
        target=as_str(field(fields, "target", "metrics"), "target"),
        h_min=as_int(field(fields, "h_min", "metrics"), "h_min"),
        bucket=as_str(field(fields, "bucket", "metrics"), "bucket"),
        n=as_int(field(fields, "n", "metrics"), "n"),
        brier=as_float(field(fields, "brier", "metrics"), "brier"),
    )


def _to_pending_issue(row: object) -> PendingIssue:
    fields = as_dict(row, "v_weather_pending")
    return PendingIssue(
        hour_epoch_s=as_int(field(fields, "hour_epoch_s", "pending"), "hour_epoch_s"),
        issued_hour=_to_datetime(as_str(field(fields, "issued_hour", "pending"), "issued_hour")),
        available_at=_to_datetime(as_str(field(fields, "available_at", "pending"), "available_at")),
        n_cells=as_int(field(fields, "n_cells", "pending"), "n_cells"),
        n_loaded=as_int(field(fields, "n_loaded", "pending"), "n_loaded"),
    )


def _to_weather_row(row: object, names: Iterable[str] = WEATHER_SERIES) -> WeatherRow:
    """`weather_hourly` の 1 行。**どの系列を読むかは呼ぶ側が決める。**"""
    fields = as_dict(row, "weather_hourly")
    return WeatherRow(
        cell_lat_idx=as_int(field(fields, "cell_lat_idx", "weather"), "cell_lat_idx"),
        cell_lon_idx=as_int(field(fields, "cell_lon_idx", "weather"), "cell_lon_idx"),
        issued_hour=_to_datetime(as_str(field(fields, "issued_hour", "weather"), "issued_hour")),
        available_at=_to_datetime(as_str(field(fields, "available_at", "weather"), "available_at")),
        values={name: _nullable_floats(fields, name) for name in names},
    )


def _nullable_floats(fields: Mapping[str, object], name: str) -> list[float | None]:
    """`real[]` の 1 列。**要素の null は null のまま**（0 で埋めない）。"""
    items = as_list(field(fields, name, "weather"), name)
    return [None if one is None else as_float(one, f"weather.{name}") for one in items]


def _to_station_status(row: object) -> StationStatusRow:
    fields = as_dict(row, "station_status_latest")
    return StationStatusRow(
        station_id=as_str(field(fields, "station_id", "status"), "station_id"),
        bikes=as_int(field(fields, "bikes", "status"), "bikes"),
        docks=as_int(field(fields, "docks", "status"), "docks"),
        flags=as_int(field(fields, "flags", "status"), "flags"),
        is_present=as_bool(field(fields, "is_present", "status"), "is_present"),
    )


def _to_station_geo(row: object) -> StationGeoRow:
    fields = as_dict(row, "stations")
    return StationGeoRow(
        station_id=as_str(field(fields, "station_id", "stations"), "station_id"),
        first_seen_at=_to_datetime(as_str(field(fields, "first_seen_at", "stations"), "first")),
        pref_code=_optional_int(fields, "pref_code", "stations"),
        muni_code=_optional_int(fields, "muni_code", "stations"),
    )


def _to_station_attribute(row: object) -> StationAttributeRow:
    fields = as_dict(row, "station_attributes")
    raw = as_dict(field(fields, "raw", "station_attributes"), "raw")
    return StationAttributeRow(
        station_id=as_str(field(fields, "station_id", "station_attributes"), "station_id"),
        lat=_optional_float(fields, "lat", "station_attributes"),
        lon=_optional_float(fields, "lon", "station_attributes"),
        capacity=_optional_int(fields, "capacity", "station_attributes"),
        is_charging_station=_optional_bool(raw, "is_charging_station", "raw"),
        region_id=_optional_numeric_id(raw, "region_id", "raw"),
    )


def _to_neighbor(row: object) -> NeighborRow:
    fields = as_dict(row, "station_neighbors")
    return NeighborRow(
        station_id=as_str(field(fields, "station_id", "station_neighbors"), "station_id"),
        nb_system_id=as_str(field(fields, "nb_system_id", "station_neighbors"), "nb_system"),
        nb_station_id=as_str(field(fields, "nb_station_id", "station_neighbors"), "nb"),
        distance_m=as_int(field(fields, "distance_m", "station_neighbors"), "distance_m"),
        same_system=as_bool(field(fields, "same_system", "station_neighbors"), "same_system"),
    )


def _optional_int(fields: Mapping[str, object], name: str, where: str) -> int | None:
    """**無い**と**null**を同じに扱う。`raw` はシステムごとにキーの集合が違う。"""
    value = fields.get(name)
    return None if value is None else as_int(value, f"{where}.{name}")


def _optional_numeric_id(fields: Mapping[str, object], name: str, where: str) -> int | None:
    """GBFS の ID は**文字列**である（実測：ドコモの `region_id` は "1"〜"18"）。

    W3-07a は「整数のカテゴリとして使う」と決めたので、ここで数に直す。
    **数字でない ID が来たら止める。** 静かに NULL にすると、地域の情報が
    丸ごと消えたことに気づけない（`region_id` はドコモの地理特徴量の主役）。
    """
    value = fields.get(name)
    if value is None:
        return None
    if isinstance(value, bool):
        raise ShapeError(f"{where}.{name}: 真偽値は ID ではない")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise ShapeError(f"{where}.{name}: 数字の ID を期待した")


def _optional_float(fields: Mapping[str, object], name: str, where: str) -> float | None:
    value = fields.get(name)
    return None if value is None else as_float(value, f"{where}.{name}")


def _optional_bool(fields: Mapping[str, object], name: str, where: str) -> bool | None:
    value = fields.get(name)
    return None if value is None else as_bool(value, f"{where}.{name}")


def _to_station_row(row: object) -> StationRow:
    fields = as_dict(row, "stations")
    return StationRow(
        station_id=as_str(field(fields, "station_id", "stations"), "station_id"),
        idx=as_int(field(fields, "idx", "stations"), "idx"),
    )


def _to_snapshot(row: object) -> Snapshot:
    fields = as_dict(row, "status_snapshots")
    return Snapshot(
        observed_at=_to_datetime(as_str(field(fields, "observed_at", "snapshot"), "observed_at")),
        fetched_at=_to_datetime(as_str(field(fields, "fetched_at", "snapshot"), "fetched_at")),
        bikes=_ints(fields, "bikes"),
        docks=_ints(fields, "docks"),
        flags=_ints(fields, "flags"),
        reported_age_s=_ints(fields, "reported_age_s"),
    )


def _ints(fields: Mapping[str, object], name: str) -> Sequence[int]:
    return as_int_list(field(fields, name, "snapshot"), name)


def _to_datetime(text: str) -> datetime:
    """PostgREST の timestamptz。`+00:00` でも `Z` でも読めるようにする。"""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@contextmanager
def open_supabase(config: Config) -> Iterator[SupabaseIo]:
    """本番で使う組み立て。接続を確実に閉じる。"""
    timeout = httpx.Timeout(REQUEST_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
    with httpx.Client(timeout=timeout) as client:
        yield SupabaseIo(config, client)


@contextmanager
def open_storage(
    config: StorageConfig, timeout_s: float = DOWNLOAD_TIMEOUT_S
) -> Iterator[SupabaseIo]:
    """読み取りだけの組み立て。`CRON_SECRET` を要求しない（分析用）。

    `cron_secret` は伏せ字の対象に空文字を渡す。**空は `redact()` が無視する**ので、
    「短すぎる値で全部を伏せ字にする」事故は起きない。
    """
    full = Config(
        supabase_url=config.supabase_url,
        supabase_secret_key=config.supabase_secret_key,
        cron_secret="",
    )
    with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=CONNECT_TIMEOUT_S)) as client:
        yield SupabaseIo(full, client)
