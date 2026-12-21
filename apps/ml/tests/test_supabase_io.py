"""Supabase への読み書き（`bikechance_ml/io/supabase.py`）。

`httpx.MockTransport` で本物の Supabase 無しに要求と応答を検査する。守りたいのは 4 つ。
  * **キーは URL に載らない**（ヘッダにだけ載る。CLAUDE.md §5）
  * **例外の文言に秘密と URL が残らない**（`redact()` を必ず通す）
  * ページ送りと半開区間の指定が正しい（1 ページ目だけ読んで終わる事故を防ぐ）
  * **読むだけの要求だけを、一時的な不調のときに 1 度だけ取り直す**（W11 の PR S、所見 245）
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest

from bikechance_ml.config import Config
from bikechance_ml.io.range_file import Piece
from bikechance_ml.io.supabase import (
    CONNECT_TIMEOUT_S,
    FORECAST_LOG_BUCKET,
    PARQUET_BUCKET,
    PARQUET_CONTENT_TYPE,
    REQUEST_TIMEOUT_S,
    RETRY_CONNECT_TIMEOUT_S,
    RETRY_READ_TIMEOUT_S,
    RETRY_WAIT_S,
    STATION_PAGE_SIZE,
    SupabaseError,
    SupabaseFailure,
    SupabaseIo,
    error_label,
    is_missing_object,
)
from bikechance_ml.json_shape import ShapeError

URL = "https://project-ref.supabase.co"
KEY = "sb-secret-key-that-must-never-leak"
CONFIG = Config(supabase_url=URL, supabase_secret_key=KEY, cron_secret="cron-secret-value")
START = datetime(2026, 9, 8, 4, 0, tzinfo=UTC)
END = datetime(2026, 9, 8, 5, 0, tzinfo=UTC)


Handler = Callable[[httpx.Request], httpx.Response]


def io_with(handler: Handler) -> tuple[SupabaseIo, list[httpx.Request]]:
    """記録付きのクライアントを組み立てる。送った要求は `seen` に貯まる。"""
    io, seen, _ = io_with_sleeps(handler)
    return io, seen


def io_with_sleeps(
    handler: Handler,
) -> tuple[SupabaseIo, list[httpx.Request], list[float]]:
    """`io_with` に、**取り直す前の待ち**の記録を足したもの（本物の時間は使わない）。

    時間切れは本番と同じ値（`open_supabase`）にしておく——取り直す回だけ短くなるのを見るため。
    """
    seen: list[httpx.Request] = []
    slept: list[float] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    timeout = httpx.Timeout(REQUEST_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
    client = httpx.Client(transport=httpx.MockTransport(record), timeout=timeout)
    return SupabaseIo(CONFIG, client, sleep=slept.append), seen, slept


def answers(*steps: int | type[httpx.TransportError]) -> Handler:
    """**順に答える**応答役。数は状態コード（2xx は空の配列）、例外の型はその回の通信の例外。"""
    queue = list(steps)

    def handler(request: httpx.Request) -> httpx.Response:
        step = queue.pop(0)
        if isinstance(step, int):
            return json_response([]) if step < 300 else httpx.Response(step, text=f"down {URL}")
        raise step(f"failed: {request.url}", request=request)

    return handler


def json_response(payload: object) -> httpx.Response:
    return httpx.Response(200, json=payload)


def server_with(rows: list[object], max_rows: int | None = None) -> Handler:
    """`limit` / `offset` を本物と同じように解釈する応答役。

    `max_rows` は PostgREST のサーバ側上限を模す。要求した `limit` より小さいページが
    返る状況を作り、**そこで打ち切らない**ことを確かめるために使う。
    """

    def handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        limit = int(request.url.params["limit"])
        if max_rows is not None:
            limit = min(limit, max_rows)
        return json_response(rows[offset : offset + limit])

    return handler


# ── 秘密の扱い ────────────────────────────────────────────────
def test_key_travels_in_headers_only() -> None:
    io, seen = io_with(lambda request: json_response([{"system_id": "hellocycling"}]))
    io.list_active_systems()
    request = seen[0]
    assert request.headers["apikey"] == KEY
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)


def test_http_error_hides_the_key_and_keeps_the_status() -> None:
    body = f"permission denied (key={KEY})"
    io, _ = io_with(lambda request: httpx.Response(403, text=body))
    with pytest.raises(SupabaseError) as caught:
        io.list_active_systems()
    failure = caught.value.failure
    assert failure.status == 403
    assert failure.phase == "rest"
    assert KEY not in failure.message
    assert "***" in failure.message


def test_transport_error_hides_the_host() -> None:
    def explode(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("failed to connect", request=request)

    io, _ = io_with(explode)
    with pytest.raises(SupabaseError) as caught:
        io.list_active_systems()
    assert URL not in caught.value.failure.message
    assert caught.value.failure.error_name == "ConnectError"


def test_error_message_is_truncated() -> None:
    io, _ = io_with(lambda request: httpx.Response(500, text="x" * 5_000))
    with pytest.raises(SupabaseError) as caught:
        io.list_active_systems()
    assert len(caught.value.failure.message) <= 200


# ── 読み出し ──────────────────────────────────────────────────
def test_active_systems_filters_on_is_active() -> None:
    io, seen = io_with(lambda request: json_response([{"system_id": "docomo-cycle"}]))
    assert io.list_active_systems() == ("docomo-cycle",)
    assert seen[0].url.params["is_active"] == "is.true"


def ledger(count: int) -> list[object]:
    return [{"station_id": f"s{i}", "idx": i} for i in range(count)]


def test_stations_read_every_page() -> None:
    """1 ページ目が満杯なら次を読む。**ここを間違えると台帳が黙って欠ける。**"""
    io, seen = io_with(server_with(ledger(STATION_PAGE_SIZE + 1)))
    stations = io.list_stations("hellocycling")
    assert len(stations) == STATION_PAGE_SIZE + 1
    assert stations[-1].station_id == f"s{STATION_PAGE_SIZE}"
    # 満杯 → 1 件 → 空、の 3 往復。空を見るまで止まらない
    assert len(seen) == 3


def test_stations_survive_a_server_side_row_cap() -> None:
    """PostgREST の `max-rows` が要求より小さくても、最後まで読む。

    「ページ長未満なら終わり」と書くと、ここで**黙って 10 件しか読まない**。
    """
    io, seen = io_with(server_with(ledger(25), max_rows=10))
    assert len(io.list_stations("hellocycling")) == 25
    assert len(seen) == 4


def test_stations_of_an_empty_ledger() -> None:
    io, seen = io_with(server_with([]))
    assert io.list_stations("hellocycling") == ()
    assert len(seen) == 1


def test_snapshots_use_a_half_open_range() -> None:
    io, seen = io_with(lambda request: json_response([]))
    io.list_snapshots("hellocycling", START, END)
    condition = seen[0].url.params["and"]
    assert condition == "(observed_at.gte.2026-09-08T04:00:00Z,observed_at.lt.2026-09-08T05:00:00Z)"


def test_snapshot_range_is_converted_to_utc() -> None:
    """JST のまま渡されても 9 時間ずれない。"""
    jst = timezone(timedelta(hours=9))
    io, seen = io_with(lambda request: json_response([]))
    io.list_snapshots(
        "hellocycling",
        datetime(2026, 9, 8, 13, 0, tzinfo=jst),
        datetime(2026, 9, 8, 14, 0, tzinfo=jst),
    )
    condition = seen[0].url.params["and"]
    assert condition == "(observed_at.gte.2026-09-08T04:00:00Z,observed_at.lt.2026-09-08T05:00:00Z)"


def test_snapshots_are_parsed_into_arrays() -> None:
    row = {
        "observed_at": "2026-09-08T04:00:00+00:00",
        "fetched_at": "2026-09-08T04:01:10+00:00",
        "bikes": [1, -1],
        "docks": [2, 3],
        "flags": [7, 7],
        "reported_age_s": [30, 0],
    }
    io, _ = io_with(server_with([row]))
    snapshots = io.list_snapshots("hellocycling", START, END)
    assert snapshots[0].observed_at == START
    assert snapshots[0].fetched_at == START + timedelta(seconds=70)
    assert list(snapshots[0].bikes) == [1, -1]


def test_snapshot_select_asks_for_fetched_at() -> None:
    """**as-of はこの列で切る。** 取り忘れると Parquet に入らず、静かに古い規約に戻る。"""
    io, seen = io_with(server_with([]))
    io.list_snapshots("hellocycling", START, END)
    assert "fetched_at" in seen[0].url.params["select"]


# ── 推論の基準の観測（W9-14、W9 プランの所見 239）──────────────────
def test_the_base_is_the_latest_observation_fetched_by_the_grid_time() -> None:
    """**`fetched_at <= at` の中で `observed_at` が最大の 1 行**（特徴量の as-of と同じ規則）。

    `feed_state.last_observed_at`（いまの最新）を読んでいたときは、格子の時刻の後に
    取り込んだ観測を基準と書いていた。遡るのは 1 日まで。
    """
    at = datetime(2026, 11, 3, 0, 0, tzinfo=UTC)
    io, seen = io_with(
        lambda request: json_response([{"observed_at": "2026-11-02T23:55:47+00:00"}])
    )
    base = io.read_base_observed_at("hellocycling", at)
    assert base == datetime(2026, 11, 2, 23, 55, 47, tzinfo=UTC)
    request = seen[0]
    assert request.url.path == "/rest/v1/status_snapshots"
    params = request.url.params
    assert params["select"] == "observed_at"
    assert params["system_id"] == "eq.hellocycling"
    assert (
        params["and"]
        == "(fetched_at.lte.2026-11-03T00:00:00Z,observed_at.gte.2026-11-02T00:00:00Z)"
    )
    assert params["order"] == "observed_at.desc"
    assert params["limit"] == "1"


def test_the_base_read_converts_the_grid_time_to_utc() -> None:
    """JST の格子の時刻を渡されても 9 時間ずれない。"""
    jst = timezone(timedelta(hours=9))
    io, seen = io_with(lambda request: json_response([]))
    io.read_base_observed_at("docomo-cycle", datetime(2026, 11, 3, 9, 0, tzinfo=jst))
    assert seen[0].url.params["and"].startswith("(fetched_at.lte.2026-11-03T00:00:00Z,")


def test_no_observation_by_the_grid_time_is_none() -> None:
    """1 日のうちに取り込んだ観測が無ければ None（推論は行を作らずに飛ばす）。"""
    io, _ = io_with(lambda request: json_response([]))
    assert io.read_base_observed_at("hellocycling", START) is None


def test_snapshot_without_fetched_at_is_a_parse_failure() -> None:
    """列が返ってこなければ**止まる**。null で埋めて先に進まない。

    `ShapeError` は `compact_system` の外で拾われ、そのシステムだけ `ok=false` に
    なって `job_runs` に残る（`_run_all`）。API が 400 を返す経路には乗らない。
    """
    row = {
        "observed_at": "2026-09-08T04:00:00+00:00",
        "bikes": [1],
        "docks": [2],
        "flags": [7],
        "reported_age_s": [30],
    }
    io, _ = io_with(server_with([row]))
    with pytest.raises(ShapeError):
        io.list_snapshots("hellocycling", START, END)


def test_unexpected_shape_becomes_a_parse_failure() -> None:
    io, _ = io_with(lambda request: json_response({"message": "not a list"}))
    with pytest.raises(SupabaseError) as caught:
        io.list_active_systems()
    assert caught.value.failure.phase == "parse"


# ── 書き込み ──────────────────────────────────────────────────
def test_upload_overwrites_the_same_path() -> None:
    io, seen = io_with(lambda request: httpx.Response(200, json={"Key": "ok"}))
    io.upload_parquet("hellocycling/date=2026-09-08/hour=04/part.parquet", b"PAR1")
    request = seen[0]
    assert request.url.path == (
        f"/storage/v1/object/{PARQUET_BUCKET}/hellocycling/date=2026-09-08/hour=04/part.parquet"
    )
    assert request.headers["x-upsert"] == "true"
    assert request.headers["content-type"] == PARQUET_CONTENT_TYPE
    assert request.content == b"PAR1"


def test_upload_failure_is_labelled_storage() -> None:
    io, _ = io_with(lambda request: httpx.Response(413, text="too large"))
    with pytest.raises(SupabaseError) as caught:
        io.upload_parquet("a/part.parquet", b"PAR1")
    assert caught.value.failure.phase == "storage"


def test_job_started_returns_the_row_id() -> None:
    io, seen = io_with(lambda request: json_response(4321))
    assert io.job_started("compact_parquet") == 4321
    assert seen[0].url.path == "/rest/v1/rpc/job_started"


def test_job_finished_sends_the_detail() -> None:
    io, seen = io_with(lambda request: httpx.Response(204))
    io.job_finished(7, "ok", {"n_rows": 6})
    assert b'"p_status":"ok"' in seen[0].content.replace(b" ", b"")


# ── Storage の一覧（W5 の PR L・W6 の PR C）─────────────────────
def test_the_listing_asks_for_one_folder_in_name_order() -> None:
    """**1 階層を名前の昇順で**並べ、**`prefix` からの相対名**を返す（Storage がそう返す）。"""
    rows = [{"name": "daily.parquet"}, {"name": "profile.parquet"}]
    io, seen = io_with(lambda request: json_response(rows))
    names = io.list_objects(PARQUET_BUCKET, "profiles/date=2026-09-26/", 10)
    assert names == ("daily.parquet", "profile.parquet")
    request = seen[0]
    assert (request.method, request.url.path) == (
        "POST",
        f"/storage/v1/object/list/{PARQUET_BUCKET}",
    )
    assert json.loads(request.content) == {
        "prefix": "profiles/date=2026-09-26/",
        "limit": 10,
        "sortBy": {"column": "name", "order": "asc"},
    }


def test_a_missing_folder_lists_as_empty() -> None:
    """**無い階層は空で返る**（例外にならない。2026-09-27 に本番で確かめた）。

    `build_profiles --skip-if-exists` は、これで「まだ無い」を読む。
    """
    io, _ = io_with(lambda request: json_response([]))
    assert io.list_objects(PARQUET_BUCKET, "profiles/date=2030-01-01/", 10) == ()


def test_the_forecast_log_listing_goes_through_the_same_call() -> None:
    """**予測ログの一覧も同じ口を通る**（並べ方を 2 つ作らない）。"""
    io, seen = io_with(lambda request: json_response([{"name": "a.parquet"}]))
    assert io.list_forecast_log("hellocycling/date=2026-09-26/hour=00/", 500) == ("a.parquet",)
    assert seen[0].url.path == f"/storage/v1/object/list/{FORECAST_LOG_BUCKET}"


def test_a_listing_failure_is_labelled_storage() -> None:
    """**一覧が取れなければ止まる**（「無い」と読んで作り直しに進まない）。"""
    io, _ = io_with(lambda request: httpx.Response(500, text="boom"))
    with pytest.raises(SupabaseError) as caught:
        io.list_objects(PARQUET_BUCKET, "profiles/date=2026-09-26/", 10)
    assert caught.value.failure.phase == "storage"


# ── Storage の削除（D-28 の ③、W8 の PR D）──────────────────────
OLD_PROFILE = "profiles/date=2026-09-07/profile.parquet"


def test_removal_sends_the_exact_paths_in_one_call() -> None:
    """**名指しした名前だけを 1 回で消す**（一括削除の `prefixes`）。消えた名前を返す。"""
    io, seen = io_with(lambda request: json_response([{"name": OLD_PROFILE, "id": "x"}]))
    removed = io.remove_objects(PARQUET_BUCKET, [OLD_PROFILE])
    assert removed == (OLD_PROFILE,)
    request = seen[0]
    assert (request.method, request.url.path) == ("DELETE", f"/storage/v1/object/{PARQUET_BUCKET}")
    assert json.loads(request.content) == {"prefixes": [OLD_PROFILE]}
    assert KEY not in str(request.url)


def test_removal_returns_only_what_was_there() -> None:
    """**無かった名前は返らない**（Storage はそう返す。2026-10-27 に手元の Storage で確かめた）。"""
    gone = "profiles/date=2026-09-08/profile.parquet"
    io, _ = io_with(lambda request: json_response([{"name": OLD_PROFILE}]))
    assert io.remove_objects(PARQUET_BUCKET, [OLD_PROFILE, gone]) == (OLD_PROFILE,)


def test_an_empty_removal_does_not_call_storage() -> None:
    """**空なら呼ばない**——空の `prefixes` は 400 で断られる。"""
    io, seen = io_with(lambda request: httpx.Response(400, text="must NOT have fewer than 1 items"))
    assert io.remove_objects(PARQUET_BUCKET, []) == ()
    assert seen == []


def test_a_removal_failure_is_labelled_storage_and_hides_the_key() -> None:
    """**消せなければ止まる**。例外の文言にキーを残さない。"""
    io, _ = io_with(lambda request: httpx.Response(500, text=f"boom {KEY}"))
    with pytest.raises(SupabaseError) as caught:
        io.remove_objects(PARQUET_BUCKET, [OLD_PROFILE])
    assert caught.value.failure.phase == "storage"
    assert KEY not in caught.value.failure.describe()


# ── 登録簿の shadow（W6 の PR E）──────────────────────────────
SHADOW_ROW: dict[str, object] = {
    "model_version": "baseline-b3-v0-20260928",
    "kind": "baseline",
    "status": "shadow",
    "feature_set": "v4",
    "artifact_path": "baseline/baseline-b3-v0-20260928.json.gz",
}


def test_the_shadow_row_is_asked_by_its_status() -> None:
    """**shadow の行は `status = shadow` の 1 行**（2 つ無いことは 0038 の部分一意索引が守る）。"""
    io, seen = io_with(lambda request: json_response([SHADOW_ROW]))
    found = io.shadow_model()
    assert found is not None
    assert (found.model_version, found.status) == ("baseline-b3-v0-20260928", "shadow")
    request = seen[0]
    assert request.url.path == "/rest/v1/model_versions"
    assert (request.url.params["status"], request.url.params["limit"]) == ("eq.shadow", "1")
    assert KEY not in str(request.url)


def test_no_shadow_is_none() -> None:
    """**shadow は無いのが普通**——空の応答は None で、例外にしない。"""
    io, _ = io_with(lambda request: json_response([]))
    assert io.shadow_model() is None


def test_the_metrics_of_a_version_are_read_by_name() -> None:
    """**`--score-only` が照らす `metrics` は、版を名指しした 1 行**（E3）。無ければ None。"""
    metrics = {"n_eval": 12, "gates": {"sha256": "a" * 64}}
    io, seen = io_with(lambda request: json_response([{"metrics": metrics}]))
    assert io.model_metrics("lgbm-v1-20261220") == metrics
    request = seen[0]
    assert request.url.path == "/rest/v1/model_versions"
    assert request.url.params["select"] == "metrics"
    assert request.url.params["model_version"] == "eq.lgbm-v1-20261220"
    empty, _ = io_with(lambda request: json_response([]))
    assert empty.model_metrics("lgbm-v1-x") is None


# ── Range 要求（W6 の PR D）──────────────────────────────────
PROFILE: str = "profiles/date=2026-09-26/profile.parquet"


def test_a_range_request_sends_the_range_and_reads_the_content_range() -> None:
    """**`Range` を見出しで送り、`Content-Range` から始まりと全体の大きさを読む**（本番の形）。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206, content=b"PAR1", headers={"content-range": "bytes 96-99/100", "etag": '"e1"'}
        )

    io, seen = io_with(handler)
    piece = io.download_range(PARQUET_BUCKET, PROFILE, "bytes=-4")
    assert piece == Piece(start=96, body=b"PAR1", size=100, etag='"e1"')
    request = seen[0]
    assert request.headers["range"] == "bytes=-4"
    assert request.url.path == f"/storage/v1/object/{PARQUET_BUCKET}/{PROFILE}"
    assert KEY not in str(request.url)


def test_a_server_that_ignores_the_range_is_read_as_the_whole() -> None:
    """**200 で全体が返っても読める**（始まり 0・大きさは本文の長さ）。"""
    io, _ = io_with(lambda request: httpx.Response(200, content=b"whole", headers={"etag": '"e1"'}))
    assert io.download_range(PARQUET_BUCKET, PROFILE, "bytes=0-1") == Piece(
        start=0, body=b"whole", size=5, etag='"e1"'
    )


def test_a_missing_object_in_a_range_request_is_none() -> None:
    """**無い物は None**（本番は 400 と `NoSuchKey` の本文で返す）。朝の穴の確かめはこれを通る。"""
    body = (
        '{"statusCode":"404","error":"not_found","message":"Object not found","code":"NoSuchKey"}'
    )
    io, _ = io_with(lambda request: httpx.Response(400, text=body))
    assert io.download_range(PARQUET_BUCKET, PROFILE, "bytes=-65536") is None


@pytest.mark.parametrize(
    ("content_range", "body"),
    [("bytes */100", b""), ("bytes 0-9/100", b"short"), ("", b"x")],
)
def test_a_content_range_that_does_not_fit_stops(content_range: str, body: bytes) -> None:
    """**読めない `Content-Range`、本文の長さと食い違う範囲は止める**（ずれた位置で読まない）。"""
    io, _ = io_with(
        lambda request: httpx.Response(206, content=body, headers={"content-range": content_range})
    )
    with pytest.raises(SupabaseError) as caught:
        io.download_range(PARQUET_BUCKET, PROFILE, "bytes=0-9")
    assert (caught.value.failure.phase, caught.value.failure.error_name) == (
        "storage",
        "ContentRange",
    )


def test_a_range_failure_keeps_the_status_and_hides_the_url() -> None:
    """**範囲外（416）などの失敗は状態コードを持って止まり、URL と鍵を出さない。**"""
    io, _ = io_with(lambda request: httpx.Response(416, text=f"no ({URL}, {KEY})"))
    with pytest.raises(SupabaseError) as caught:
        io.download_range(PARQUET_BUCKET, PROFILE, "bytes=99999999-")
    failure = caught.value.failure
    assert (failure.phase, failure.status) == ("storage", 416)
    assert URL not in failure.message
    assert KEY not in failure.message


def test_a_range_transport_error_hides_the_host() -> None:
    def explode(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("failed to connect", request=request)

    io, _ = io_with(explode)
    with pytest.raises(SupabaseError) as caught:
        io.download_range(PARQUET_BUCKET, PROFILE, "bytes=-65536")
    assert URL not in caught.value.failure.message
    assert caught.value.failure.error_name == "ConnectError"


# ── 一時的な不調の取り直し（W11 の PR S、W11 プランの所見 245）────────
def test_a_read_is_retried_once_after_a_server_error() -> None:
    """**5xx の読み込みは、待ってから 1 度だけ取り直す**。取り直したことは `retries` に残る。"""
    io, seen, slept = io_with_sleeps(answers(503, 200))
    assert io.list_active_systems() == ()
    assert len(seen) == 2
    assert slept == [RETRY_WAIT_S]
    assert io.retries() == ("rest/HttpStatus 503",)


def test_a_read_is_retried_once_after_a_transport_error() -> None:
    """**切断・時間切れ（通信の例外）も取り直す**（11/14 03:21 のドコモは 280 ms で切れた）。"""
    io, seen, _ = io_with_sleeps(answers(httpx.ConnectError, 200))
    assert io.list_active_systems() == ()
    assert len(seen) == 2
    assert io.retries() == ("rest/ConnectError",)


def test_only_the_retry_has_a_shorter_timeout() -> None:
    """**1 度目は時間切れを縮めない**（遅くても読めた周期がある）。取り直す回だけ短くする。"""
    io, seen, _ = io_with_sleeps(answers(httpx.ReadTimeout, 200))
    io.list_active_systems()
    first, second = (request.extensions["timeout"] for request in seen)
    assert (first["read"], first["connect"]) == (REQUEST_TIMEOUT_S, CONNECT_TIMEOUT_S)
    assert (second["read"], second["connect"]) == (RETRY_READ_TIMEOUT_S, RETRY_CONNECT_TIMEOUT_S)


def test_a_read_that_fails_twice_raises_the_second_failure() -> None:
    """**2 度目も失敗すれば今までどおり `SupabaseError`**（状態は 2 度目のもの）。3 度目は無い。"""
    io, seen, _ = io_with_sleeps(answers(503, 502))
    with pytest.raises(SupabaseError) as caught:
        io.list_active_systems()
    assert len(seen) == 2
    assert caught.value.failure.status == 502
    assert io.retries() == ("rest/HttpStatus 503",)


def test_a_second_transport_error_still_hides_the_host() -> None:
    io, _, _ = io_with_sleeps(answers(httpx.ReadTimeout, httpx.ReadTimeout))
    with pytest.raises(SupabaseError) as caught:
        io.list_active_systems()
    assert caught.value.failure.error_name == "ReadTimeout"
    assert URL not in caught.value.failure.message


@pytest.mark.parametrize("status", [400, 401, 403, 404, 416])
def test_client_errors_are_not_retried(status: int) -> None:
    """**4xx は取り直さない**（要求の誤り・権限・無い。もう一度送っても同じ答えになる）。"""
    io, seen, slept = io_with_sleeps(answers(status))
    with pytest.raises(SupabaseError):
        io.list_active_systems()
    assert (len(seen), slept, io.retries()) == (1, [], ())


def test_writes_are_not_retried() -> None:
    """**書く要求は取り直さない**——同じものを 2 度書く道を作らない（RPC は POST）。"""
    io, seen, slept = io_with_sleeps(answers(503, 200))
    with pytest.raises(SupabaseError):
        io.upsert_forecasts([{"station_id": "x"}])
    assert (len(seen), slept, io.retries()) == (1, [], ())


def test_a_range_read_is_retried_with_the_same_range() -> None:
    """**Storage の範囲の読み込みも取り直す**（プロファイルの読み込み。11/13 03:05 の HELLO）。"""
    piece = httpx.Response(
        206, content=b"PAR1", headers={"content-range": "bytes 96-99/100", "etag": '"e1"'}
    )
    steps: list[httpx.Response | None] = [None, piece]

    def handler(request: httpx.Request) -> httpx.Response:
        step = steps.pop(0)
        if step is None:
            raise httpx.ReadTimeout("timed out", request=request)
        return step

    io, seen, _ = io_with_sleeps(handler)
    assert io.download_range(PARQUET_BUCKET, PROFILE, "bytes=-4") == Piece(
        start=96, body=b"PAR1", size=100, etag='"e1"'
    )
    assert [request.headers["range"] for request in seen] == ["bytes=-4", "bytes=-4"]
    assert io.retries() == ("storage/ReadTimeout",)


def test_a_whole_download_is_retried_once() -> None:
    steps = [httpx.Response(500, text="busy"), httpx.Response(200, content=b"whole")]
    io, seen, _ = io_with_sleeps(lambda request: steps.pop(0))
    assert io.download(PARQUET_BUCKET, PROFILE) == b"whole"
    assert (len(seen), io.retries()) == (2, ("storage/HttpStatus 500",))


def test_a_missing_object_is_not_retried() -> None:
    """**「無い」は正常系**（朝の穴の確かめ）。取り直さずに None。"""
    body = (
        '{"statusCode":"404","error":"not_found","message":"Object not found","code":"NoSuchKey"}'
    )
    io, seen, slept = io_with_sleeps(lambda request: httpx.Response(400, text=body))
    assert io.download_range(PARQUET_BUCKET, PROFILE, "bytes=-65536") is None
    assert (len(seen), slept, io.retries()) == (1, [], ())


def test_retry_names_carry_neither_url_nor_key() -> None:
    io, _, _ = io_with_sleeps(answers(httpx.ConnectError, 200, 503, 200))
    io.list_active_systems()
    io.list_active_systems()
    assert io.retries() == ("rest/ConnectError", "rest/HttpStatus 503")
    assert all(URL not in one and KEY not in one for one in io.retries())


def test_the_error_label_names_the_phase_cause_and_status() -> None:
    """**記録の名前は段・例外の名前・状態だけ**（本文は入れない。所見 245）。"""
    with_status = SupabaseError(SupabaseFailure("storage", 503, "HttpStatus", f"down {URL}"))
    timed_out = SupabaseError(SupabaseFailure("rest", None, "ReadTimeout", f"read {KEY}"))
    assert error_label(with_status) == "SupabaseError(storage/HttpStatus 503)"
    assert error_label(timed_out) == "SupabaseError(rest/ReadTimeout)"
    assert error_label(ValueError("x")) == "ValueError"


# ── Storage の「無い」の読み方（W3 プラン §12 の 84 と同じ癖）──
def test_missing_object_is_reported_as_http_400() -> None:
    """**Supabase Storage は 404 を HTTP 400 で返す**（実測 2026-09-08）。"""
    body = (
        '{"statusCode":"404","error":"not_found","message":"Object not found","code":"NoSuchKey"}'
    )
    assert is_missing_object(400, body)
    assert is_missing_object(404, body)


def test_plain_404_is_still_missing() -> None:
    """相手が素直に 404 を返すようになっても壊れない。"""
    assert is_missing_object(404, "")


def test_other_failures_are_not_read_as_missing() -> None:
    """**400 をすべて「無い」と読むと、権限エラーが欠測に化ける。**"""
    assert not is_missing_object(403, '{"statusCode":"403","code":"AccessDenied"}')
    assert not is_missing_object(500, "boom")
    assert not is_missing_object(400, '{"statusCode":"409","code":"KeyAlreadyExists"}')
    assert not is_missing_object(400, "これは JSON ではない")
    assert not is_missing_object(400, "[]")


# ── 当てはめ直しの自動化（W8 の PR G）──────────────────────────
def test_the_gate_asks_for_an_ok_row_of_that_day() -> None:
    """**`detail` の日付の欄で絞る**（PostgREST の `detail->>date=eq.…`）。"""
    io, seen = io_with(lambda request: json_response([{"started_at": "2026-11-02T00:08:56Z"}]))
    found = io.latest_ok_run("build_features", "date", datetime(2026, 11, 1).date())
    assert found == datetime(2026, 11, 2, 0, 8, 56, tzinfo=UTC)
    params = seen[0].url.params
    assert seen[0].url.path == "/rest/v1/job_runs"
    assert (params["job_name"], params["status"]) == ("eq.build_features", "eq.ok")
    assert params["detail->>date"] == "eq.2026-11-01"
    assert (params["order"], params["limit"]) == ("started_at.desc", "1")


def test_the_gate_reads_a_missing_run_as_none() -> None:
    io, seen = io_with(lambda request: json_response([]))
    assert io.latest_ok_run("evaluate_daily", "metric_date", datetime(2026, 11, 1).date()) is None
    assert seen[0].url.params["detail->>metric_date"] == "eq.2026-11-01"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            [{"promoted_at": "2026-10-26T01:32:32.123+00:00"}],
            datetime(2026, 10, 26, 1, 32, 32, 123000, tzinfo=UTC),
        ),
        ([{"promoted_at": None}], None),
        ([], None),
    ],
)
def test_the_promotion_time_is_read_or_none(
    payload: list[object], expected: datetime | None
) -> None:
    io, seen = io_with(lambda request: json_response(payload))
    assert io.promoted_at("composite-v1-20261025") == expected
    assert seen[0].url.params["model_version"] == "eq.composite-v1-20261025"


def _metric(version: str, index: int) -> dict[str, object]:
    return {
        "model_version": version,
        "metric_date": "2026-10-28",
        "system_id": "hellocycling",
        "target": "bike",
        "h_min": 30,
        "bucket": str(index),
        "n": 100 + index,
        "brier": 0.05,
    }


def test_daily_metrics_read_every_page_for_both_versions() -> None:
    """**ページを空になるまで読む**（7 日 × 2 版で 3,360 行。サーバ側の上限より長い）。"""
    rows: list[object] = [_metric("composite-v1-x", index) for index in range(2_500)]
    io, seen = io_with(server_with(rows, max_rows=1_000))
    first, last = datetime(2026, 10, 27).date(), datetime(2026, 11, 1).date()
    found = io.list_daily_metrics(["composite-v1-x", "baseline-b3-v0-y"], first, last)
    assert len(found) == 2_500
    assert found[7].bucket == "7" and found[7].n == 107 and found[7].h_min == 30
    params = seen[0].url.params
    assert params["model_version"] == "in.(composite-v1-x,baseline-b3-v0-y)"
    assert params["and"] == "(metric_date.gte.2026-10-27,metric_date.lte.2026-11-01)"
