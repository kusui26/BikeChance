"""先回り推論（`jobs/infer.py`、W3 プラン §5.10、W4 プラン §6.3）。

**この 1 ファイルの主題は 3 つ。**

  * **同じ観測時刻に対する 2 度目は何もしない**（Vercel Cron の二重起動を無害にする）
  * **出せないポートは行を作らない**（0 や 0.5 で埋めない。**学習と同じ `features/exclude.py`**）
  * 学習した成果物と**同じ関数**で確率を出す

PR C から、除外も暦も**学習と同じ経路**（`build_now`）が決める。だからここには
「推論だけの除外規則」は無く、仕込んだ観測がそのまま効くかどうかを見る。
"""

import dataclasses
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Final

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from bikechance_ml.api import build_app
from bikechance_ml.baselines.artifact import Artifact, artifact_path, to_bytes
from bikechance_ml.baselines.climatology import FromSamples
from bikechance_ml.eval.dataset import to_samples
from bikechance_ml.features import profile
from bikechance_ml.features.build import NowStats
from bikechance_ml.features.calendar import DOW_TYPE_ORDER
from bikechance_ml.features.constants import (
    FEATURE_SET,
    GRID_MINUTES,
    HORIZONS_MIN,
    MAX_STALENESS_S,
)
from bikechance_ml.features.grid import JST, profile_path
from bikechance_ml.features.schema import PROFILE_COLUMNS
from bikechance_ml.features.weather import WeatherRow
from bikechance_ml.io.range_file import TAIL_PROBE_B, Piece
from bikechance_ml.io.supabase import SupabaseError, SupabaseFailure
from bikechance_ml.jobs import forecast_log
from bikechance_ml.jobs.build_features import to_parquet_bytes
from bikechance_ml.jobs.build_profiles import profile_bytes
from bikechance_ml.jobs.fit_baseline import build_artifact
from bikechance_ml.jobs.infer import (
    IN_COLUMNS,
    NO_OBSERVATION,
    SHADOW_NO_PROFILE,
    Forecast,
    InferSummary,
    ProfileRequiredError,
    batches,
    confidence_of,
    forget_references,
    grid_time,
    predict,
    read_features,
    reference_for,
    run_inference,
    to_detail,
    to_payload,
    to_record,
    to_x1000,
)
from bikechance_ml.jobs.serving_profiles import PROFILE_FALLBACK_DAYS
from bikechance_ml.jobs.snapshot_table import Snapshot, StationRow
from bikechance_ml.models import composite, registry
from bikechance_ml.models.predictor import BaselinePredictor
from bikechance_ml.models.registry import (
    MODEL_BUCKET,
    FeatureSetMismatchError,
    MissingArtifactError,
    Registered,
    UnknownModelError,
    forget,
)
from tests import composite_fixture, range_fixture
from tests import eval_fixture as fixture
from tests import infer_fixture as serving


@pytest.fixture(autouse=True)
def _clean_cache() -> Iterator[None]:
    """**成果物と参照のキャッシュはモジュールに残る。** 検査ごとに捨てる。

    本番では版が変われば入れ替わるので問題にならないが、検査は同じ版名（同じ日付）で
    中身の違う口を使うので、持ち越すと前の検査の答えが出る。
    """
    forget()
    forget_references()
    yield
    forget()
    forget_references()


OPEN, SUSPENDED, MISSING = 7, 1, -1
NOW = datetime(2026, 9, 9, 10, 4, tzinfo=JST).astimezone(UTC)
#: 基準時刻は **5 分格子に落ちる**（`grid_time`）。特徴量も予測もこの時刻で作る。
AT = grid_time(NOW)
BASE = AT - timedelta(minutes=2)

STATIONS = serving.STATIONS
STATION_IDS = tuple(one[0] for one in STATIONS)


def scenario() -> list[dict[str, object]]:
    return [
        fixture.row(day, system, station, horizon, bikes, 9 - bikes, 1 if bikes else 0, 1)
        for day in fixture.DAYS
        for system in ("hellocycling", "docomo-cycle")
        for horizon in HORIZONS_MIN
        for station, bikes in (("a", 0), ("b", 1), ("c", 7))
    ]


def artifact() -> Artifact:
    samples = to_samples(fixture.to_table(scenario()))
    # **下限は 2 に下げる**（既定の 30 行はフィクスチャでは立たない。§12 の 167）
    return build_artifact(samples, fixture.DAYS, FromSamples(min_samples=2))


ARTIFACT = artifact()


# ── 予測 ──────────────────────────────────────────────────────
def features(port: "FakePort", system_id: str = "hellocycling") -> pa.Table:
    """**本番と同じ経路**で特徴量を作る（参照スナップショットと 2 つの窓）。"""
    return read_features(port, system_id, AT, frozenset()).ready.table


def forecasts(
    rows: Sequence[tuple[str, int, int, int]] = STATIONS,
    *,
    base: datetime = BASE,
    system_id: str = "hellocycling",
) -> tuple[Forecast, ...]:
    port = ready_port(rows)
    stale = (AT - base).total_seconds() > MAX_STALENESS_S
    return predict(BaselinePredictor(ARTIFACT), system_id, AT, features(port, system_id), stale)


def test_one_row_per_port_with_all_horizons() -> None:
    result = forecasts()
    assert len(result) == len(STATIONS)
    for one in result:
        assert len(one.p_bike_x1000) == len(HORIZONS_MIN)
        assert len(one.p_dock_x1000) == len(HORIZONS_MIN)


def test_probabilities_are_integers_in_range() -> None:
    """0026 の検査（0〜1000）に落ちない値だけを出す。"""
    for one in forecasts():
        assert all(0 <= value <= 1000 for value in one.p_bike_x1000)
        assert all(isinstance(value, int) for value in one.p_bike_x1000)


def test_more_bikes_means_a_higher_chance_of_renting() -> None:
    """**バケツで条件づけているので単調になる。** 逆転したら参照表の引き方を疑う。"""
    result = {one.station_id: one for one in forecasts()}
    assert result["c"].p_bike_x1000[0] >= result["b"].p_bike_x1000[0]
    assert result["b"].p_bike_x1000[0] >= result["a"].p_bike_x1000[0]


def test_unobserved_ports_have_no_row() -> None:
    """**観測されなかったポートは行を作らない**（`-1` を 0 と読まない）。"""
    rows = (*STATIONS, ("d", MISSING, MISSING, OPEN))
    assert [one.station_id for one in forecasts(rows)] == ["a", "b", "c"]


def test_suspended_ports_have_no_row() -> None:
    """**貸出も返却も止まっていれば出さない**（学習の除外規則そのまま）。"""
    rows = (*STATIONS, ("d", 3, 3, SUSPENDED))
    assert [one.station_id for one in forecasts(rows)] == ["a", "b", "c"]


def test_the_phantom_station_has_no_row() -> None:
    """実在しないポート（ドコモ `5753`）。**名前ではなく ID で弾く。**"""
    rows = (*STATIONS, ("5753", 3, 3, OPEN))
    assert "5753" not in [one.station_id for one in forecasts(rows, system_id="docomo-cycle")]
    # HELLO の同じ ID は落とさない（ID だけで弾くのは 1 系統ぶん）
    assert "5753" in [one.station_id for one in forecasts(rows)]


def test_no_usable_port_gives_no_forecast() -> None:
    assert forecasts((("a", 3, 3, SUSPENDED),)) == ()


def test_stale_feed_lowers_the_confidence() -> None:
    """鮮度が落ちたら confidence を下げる（0026 の列）。"""
    old = AT - timedelta(seconds=MAX_STALENESS_S + 1)
    assert {one.confidence for one in forecasts(base=old)} == {1}


def test_confidence_rules() -> None:
    """**過半の水平で本来の情報が使えたら 3**（B3 では気候値が効いた水平）。"""
    half = len(HORIZONS_MIN) // 2
    assert confidence_of(stale=True, informed_horizons=len(HORIZONS_MIN)) == 1
    assert confidence_of(stale=False, informed_horizons=0) == 2
    assert confidence_of(stale=False, informed_horizons=half) == 2
    assert confidence_of(stale=False, informed_horizons=half + 1) == 3


def test_probability_rounding_stays_in_range() -> None:
    import numpy as np

    values = np.array([-0.1, 0.0, 0.0004, 0.5, 0.9999, 1.0, 1.2])
    assert to_x1000(values).tolist() == [0, 0, 0, 500, 1000, 1000, 1000]


# ── 書き出す形 ────────────────────────────────────────────────
def test_payload_matches_the_table() -> None:
    payload = to_payload(forecasts(), AT, BASE, "m1")
    assert len(payload) == len(STATIONS)
    first = payload[0]
    assert first["horizons_min"] == list(HORIZONS_MIN)
    assert first["model_version"] == "m1"
    # **書き込む `generated_at` は 5 分格子の基準時刻**（水平の起点。§12 の 114）
    assert first["generated_at"] == AT.isoformat()
    assert first["base_observed_at"] == BASE.isoformat()


def test_batches_split_without_losing_rows() -> None:
    rows = [{"n": index} for index in range(2500)]
    chunks = list(batches(rows, 1000))
    assert [len(one) for one in chunks] == [1000, 1000, 500]
    assert [one for chunk in chunks for one in chunk] == rows


def test_model_path_uses_the_version() -> None:
    """**バケットは `models`**（`gbfs-parquet` は Parquet の MIME しか許さない）。"""
    assert MODEL_BUCKET == "models"
    assert artifact_path("baseline-b3-v0-20260909") == "baseline/baseline-b3-v0-20260909.json.gz"


# ── 実行 ──────────────────────────────────────────────────────
@dataclass
class FakePort:
    """`InferPort` の代役。**掴んだ回数と書いた行を覚える。**

    読ませるものは本番と同じ 3 つ：成果物・**前日の参照スナップショット**・観測の窓。
    """

    base: datetime | None = BASE
    rows: Sequence[tuple[str, int, int, int]] = STATIONS
    claims: list[tuple[str, datetime]] = field(default_factory=list)
    finished: list[tuple[int, str, int]] = field(default_factory=list)
    details: list[Mapping[str, object] | None] = field(default_factory=list)
    written: list[Mapping[str, object]] = field(default_factory=list)
    reads: list[tuple[str, datetime, datetime]] = field(default_factory=list)
    weather_reads: list[tuple[datetime, datetime]] = field(default_factory=list)
    downloads: list[str] = field(default_factory=list)
    body: bytes | None = None
    next_id: int = 1
    #: `model_versions` の `active` の行。**推論はここから版を引く**
    registered: Registered | None = field(
        default_factory=lambda: Registered(
            model_version=ARTIFACT.model_version,
            kind="baseline",
            feature_set=ARTIFACT.feature_set,
            artifact_path=artifact_path(ARTIFACT.model_version),
            status="active",
        )
    )
    #: 候補（`?model=` で名指しするときだけ引かれる）
    candidate: Registered | None = None
    #: LightGBM の成果物（`lightgbm/` のパスに置かれたことにする）
    lightgbm_body: bytes | None = None
    #: 置いた予測ログ（パス → バイト列）。**1 サイクル 1 ファイル**（D-24）
    logs: dict[str, bytes] = field(default_factory=dict)
    #: 予測ログだけを失敗させる。**落ちても配信は続く**ことを確かめるため
    fail_forecast_log: bool = False
    #: 置いてあるプロファイル（パス → バイト列）。**既定は無い**（2 日とも無い朝と同じ）
    profiles: dict[str, bytes] = field(default_factory=dict)
    #: Range 要求の記録（パス・範囲）。**どの版のどこを取りに来たか**が分かる
    ranges: list[tuple[str, str]] = field(default_factory=list)
    #: Range 要求を失敗させる（Storage の不調）
    fail_range: bool = False
    #: 祝日（`list_holidays`）
    holidays: tuple[date, ...] = ()
    #: `model_versions` の `shadow` の行（W6 の PR E）。**既定は無い**（いまの本番と同じ）
    shadow: Registered | None = None
    #: shadow の行を引くのを失敗させる（登録簿の不調）
    fail_shadow_lookup: bool = False
    #: パスごとに置く成果物（shadow の成果物など）。**無いパスは `body`・`lightgbm_body` の決まり**
    model_bodies: dict[str, bytes] = field(default_factory=dict)
    #: 成果物を取りに来たパス。**2 周期目に取り直さない**ことを数える（契約 31）
    model_downloads: list[str] = field(default_factory=list)
    #: 書いた順（`upsert` と `log`）。**shadow は配って記録してから**を見る（契約 34）
    events: list[str] = field(default_factory=list)
    #: 基準の観測を読んだ時刻（`read_base_observed_at` の `at`）。**格子の時刻で読む**（W9-14）
    base_reads: list[datetime] = field(default_factory=list)
    #: 記録した失敗の文（`finish_inference` の `error`）。**段と例外の名前が残る**（所見 245）
    errors: list[str | None] = field(default_factory=list)
    #: 口が取り直した読み込み（`SupabaseIo.retries`）。**既定は無い**
    retried: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # **新しい口は新しい世界。** 参照のキャッシュは日付で引くので、同じ日付で中身の違う版を
        # 持つ口を 1 つの検査に並べると、前の口の参照が出る（本番では版の中身は日付で決まる）
        forget_references()

    def read_base_observed_at(self, system_id: str, at: datetime) -> datetime | None:
        self.base_reads.append(at)
        return self.base

    def list_stations(self, system_id: str) -> tuple[StationRow, ...]:
        return serving.ledger([one[0] for one in self.rows])

    def list_snapshots(
        self, system_id: str, start: datetime, end: datetime
    ) -> tuple[Snapshot, ...]:
        """**頼まれた窓を埋めて返す。** どの窓を読みに来たかは `reads` に残る。"""
        self.reads.append((system_id, start, end))
        return serving.fill(start, end, self.rows)

    def list_holidays(self) -> tuple[date, ...]:
        return self.holidays

    def download_range(self, bucket: str, path: str, byte_range: str) -> Piece | None:
        """**本番と同じ規則で範囲を返す**（`range_fixture.serve`）。無い版は None。"""
        self.ranges.append((path, byte_range))
        if self.fail_range:
            raise SupabaseError(SupabaseFailure("storage", 503, "HttpStatus", "unavailable"))
        body = self.profiles.get(path)
        return None if body is None else range_fixture.serve(body, byte_range)

    def active_model(self) -> Registered | None:
        """**登録簿がいまの版を返す**（W4-08。環境変数からの移行）。"""
        return self.registered

    def shadow_model(self) -> Registered | None:
        if self.fail_shadow_lookup:
            raise SupabaseError(SupabaseFailure("rest", 503, "HttpStatus", "unavailable"))
        return self.shadow

    def find_model(self, model_version: str) -> Registered | None:
        if self.registered is not None and self.registered.model_version == model_version:
            return self.registered
        return (
            self.candidate
            if (self.candidate is not None and self.candidate.model_version == model_version)
            else None
        )

    def list_weather(self, start: datetime, end: datetime) -> tuple[WeatherRow, ...]:
        """**頼まれた窓だけ**返す（どの窓を読みに来たかは `weather_reads` に残る）。"""
        self.weather_reads.append((start, end))
        return serving.weather_within(serving.weather_rows(AT), start, end)

    def download(self, bucket: str, path: str) -> bytes | None:
        if bucket == MODEL_BUCKET:
            self.model_downloads.append(path)
            if path in self.model_bodies:
                return self.model_bodies[path]
            return self.lightgbm_body if path.startswith("lightgbm/") else self.body
        # **頼まれた日の版**を返す（どの日を読みに来たかは `downloads` に残る）
        self.downloads.append(path)
        return serving.reference_files(serving.day_of(path), self.rows).get(path)

    def begin_inference(
        self, system_id: str, base_observed_at: datetime, model_version: str
    ) -> int | None:
        if (system_id, base_observed_at) in self.claims:
            return None
        self.claims.append((system_id, base_observed_at))
        self.next_id += 1
        return self.next_id

    def finish_inference(
        self,
        run_id: int,
        status: str,
        n_rows: int,
        duration_ms: int,
        error: str | None = None,
        detail: Mapping[str, object] | None = None,
    ) -> None:
        self.finished.append((run_id, status, n_rows))
        self.details.append(detail)
        self.errors.append(error)

    def upsert_forecasts(self, rows: Sequence[Mapping[str, object]]) -> int:
        self.events.append("upsert")
        self.written.extend(rows)
        return len(rows)

    def upload_forecast_log(self, path: str, body: bytes) -> None:
        self.events.append("log")
        if self.fail_forecast_log:
            raise TimeoutError("storage が応答しない")
        self.logs[path] = body

    def retries(self) -> tuple[str, ...]:
        return self.retried


def ready_port(rows: Sequence[tuple[str, int, int, int]] = STATIONS) -> FakePort:
    return FakePort(body=to_bytes(ARTIFACT), rows=rows)


#: 仕込みのポート全部（2 系統 × 3 ポート）の、**全セル**を持つプロファイル。セルごとに値が違う。
PROFILE_TABLE: Final[pa.Table] = range_fixture.full_profile(
    tuple((system, station) for system in serving.SYSTEMS for station in STATION_IDS)
)


def put_profile(port: FakePort, day: date, body: bytes | None = None) -> FakePort:
    """その日の版を置く。**既定は本番の書き手（契約 28）で書いたもの。**"""
    path = profile_path(day, profile.PROFILE_NAME)
    port.profiles[path] = profile_bytes(PROFILE_TABLE) if body is None else body
    return port


def test_a_full_cycle_writes_one_row_per_port() -> None:
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert summary.n_rows == len(STATIONS)
    assert len(port.written) == len(STATIONS)
    assert port.finished == [(2, "ok", len(STATIONS))]


def test_the_same_observation_is_not_inferred_twice() -> None:
    """**Vercel Cron の二重起動は無害**（`inference_log` の一意制約で掴む）。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    again = run_inference(port, "hellocycling", NOW)
    assert again.status == "skipped"
    assert again.n_rows == 0
    assert len(port.written) == len(STATIONS)


def test_a_new_observation_is_inferred() -> None:
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    port.base = BASE + timedelta(minutes=5)
    later = run_inference(port, "hellocycling", NOW)
    assert later.status == "ok"


def test_no_observation_yet_is_skipped_without_claiming() -> None:
    port = FakePort(base=None, body=to_bytes(ARTIFACT))
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "skipped"
    assert summary.error == NO_OBSERVATION
    assert port.claims == []


def test_the_base_is_read_as_of_the_grid_time() -> None:
    """**基準の観測は、格子の時刻までに取り込んだ最新のもの**（W9-14、所見 239）。

    推論は基準時刻を格子に切り下げ、特徴量はその時刻までに取り込んだ観測だけを使う。
    基準をいまの最新（実行の時点の `feed_state`）で読むと、**使っていない観測**を
    「予測が基づく観測」として書く——HELLO は 11/2 の 288 周期すべてでそうなっていた。
    """
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert port.base_reads == [AT]
    assert NOW > AT, "実行の時刻ではなく、切り下げた格子の時刻で読む"
    assert port.claims == [("hellocycling", BASE)]
    assert summary.base_observed_at == BASE
    assert {row["base_observed_at"] for row in port.written} == {BASE.isoformat()}


def test_a_dry_run_reads_the_base_as_of_the_grid_time_too() -> None:
    """試し打ちも同じ時刻で読む（確度 1 の判定 `at − base` が本番と同じになる）。"""
    port = ready_port()
    port.candidate = Registered(
        model_version="baseline-candidate",
        kind="baseline",
        feature_set=ARTIFACT.feature_set,
        artifact_path=artifact_path("baseline-candidate"),
        status="candidate",
    )
    summary = run_inference(port, "hellocycling", NOW, "baseline-candidate")
    assert summary.status == "dry_run"
    assert port.base_reads == [AT]


def test_a_missing_artifact_is_recorded_as_failed() -> None:
    """**代わりの値をでっち上げない。** 失敗として記録する。

    登録簿には在るが Storage に無い、という食い違い。掴んだあとで落ちるので、
    `inference_log` に `failed` が残る。
    """
    port = FakePort(body=None)
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "failed"
    assert summary.error == MissingArtifactError.__name__
    assert port.finished == [(2, "failed", 0)]


def test_an_unknown_version_is_refused_before_claiming() -> None:
    """**登録簿に無い版は掴む前に止める**（`inference_log` に行を作らない）。"""
    port = ready_port()
    with pytest.raises(UnknownModelError):
        run_inference(port, "hellocycling", NOW, "知らない版")
    assert port.claims == []


def test_detail_is_json_safe() -> None:
    port = ready_port()
    detail = to_detail(run_inference(port, "hellocycling", NOW))
    assert detail["ok"] is True
    assert detail["system"] == "hellocycling"
    assert isinstance(detail["base_observed_at"], str)


def test_detail_carries_only_the_exception_name() -> None:
    """**例外の文言は要求 URL を抱えていることがある**（CLAUDE.md §5）。"""
    detail = to_detail(run_inference(FakePort(body=None), "hellocycling", NOW))
    assert detail["error"] == "MissingArtifactError"
    assert "http" not in str(detail).lower()


def test_a_port_with_history_gets_the_normal_confidence() -> None:
    """**W5-06：2 の意味が変わった。** 気候値が引ければ 3（ふつうの状態）。

    ここは station a（いつも 0 台）で、**気候値の率も B1 の率も 0.0** である。以前は
    配信側が `b2.probability != b1` で「引けたか」を決めていたので、**値が一致する
    この行は 2 になっていた**（W5 プラン §12 の 144）。プロファイルから作ると率が
    ちょうど 0.0 や 1.0 になるセルが過半で、そこが全部 2 に落ちる。
    """
    assert forecasts((("a", 0, 9, OPEN),))[0].confidence == 3


def test_unknown_port_still_gets_a_baseline() -> None:
    """成果物に無いポートは**気候値だけ引けない**。B1 には落とせる。"""
    result = forecasts((("zzz", 2, 7, OPEN),))
    assert len(result) == 1
    assert result[0].confidence == 2


def test_unknown_port_does_not_borrow_another_ports_climatology() -> None:
    """**知らないポートは `port = -1` になり、負の添字は表の末尾に回り込む**（§12 の 110）。

    末尾は `hellocycling/c`＝いつも 7 台あるポートなので、直す前は**空のポートが
    「41.7% の確率で借りられる」**と言われていた。気候値の層が外れれば、同じ 0 台の
    既知ポート `a` とまったく同じ値になる。

    **上の検査（`confidence == 2`）はこれを捕まえられなかった。** 信頼度は「過半の水平で
    気候値が効いたか」しか見ておらず、**引いた先が別のポートでも 2 のまま**だったからで
    ある。確率そのものを見ないと分からない。
    """
    known = forecasts((("a", 0, 9, OPEN),))
    fresh = forecasts((("zzz", 0, 9, OPEN),))
    assert fresh[0].p_bike_x1000 == known[0].p_bike_x1000
    assert fresh[0].p_dock_x1000 == known[0].p_dock_x1000
    assert max(fresh[0].p_bike_x1000) < 100  # 直す前は 417


# ── 成果物のドリフトを数える（§12 の 110、§14.2 の 3）─────────
def test_unknown_ports_counts_only_what_is_predicted() -> None:
    """**成果物に無い、予測対象のポート**だけを数える。

    止まっているポートや幻のポートは、そもそも成果物に無くてよい。数に入れると
    「ドリフトが増えた」と誤読する。
    """
    rows = (
        ("zzz", 2, 7, OPEN),  # 予測対象で成果物に無い ← 数える
        ("a", 2, 7, OPEN),  # 成果物に在る
        ("yyy", 2, 7, SUSPENDED),  # 止まっている ← 行が作られないので数えない
    )
    table = features(ready_port(rows))
    assert BaselinePredictor(ARTIFACT).unknown_ports("hellocycling", table) == 1


def test_the_phantom_station_is_not_counted_as_drift() -> None:
    """幻のポート（ドコモ `5753`）は成果物に無くて当たり前である。"""
    table = features(ready_port((("5753", 2, 7, OPEN),)), "docomo-cycle")
    assert BaselinePredictor(ARTIFACT).unknown_ports("docomo-cycle", table) == 0


def test_no_drift_when_every_port_is_in_the_artifact() -> None:
    predictor = BaselinePredictor(ARTIFACT)
    assert predictor.unknown_ports("hellocycling", features(ready_port())) == 0


def test_the_count_reaches_the_response_and_the_record() -> None:
    """**応答にも記録にも出す。** 数えても出さなければ気づけない。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.n_unknown_ports == 0
    assert to_detail(summary)["unknown_ports"] == 0
    assert len(port.details) == 1
    recorded = port.details[0]
    assert recorded is not None
    assert recorded["stations"] == 3
    assert recorded["skipped"] == 0
    assert recorded["unknown_ports"] == 0


def test_the_record_does_not_repeat_the_columns() -> None:
    """`inference_log` に列で在るものを jsonb にも並べない（0030 の冒頭）。

    `cpu_ms` だけは列にしない側に置く。開発プラン §5.3 の DDL には在るが、実装では
    `detail` に入れる（列を足さずに済む。§13.7 の判断）。
    """
    assert set(to_record(_summary(cpu_ms=42))) == {
        "stations",
        "skipped",
        "unknown_ports",
        "cpu_ms",
        "features_ms",
        "excluded",
        "reference_date",
        "weather_issues",
        "stations_without_weather",
        "stations_unreferenced",
        "feature_set",
        "model_kind",
        "model_feature_set",
        "profile_date",
        # **J2 で足した**（W6 の PR D。完了条件 2・3 の材料と、読めなかった理由）
        "profile_bytes",
        "profile_load_ms",
        "profile_reason",
        "model_load_ms",
        "rss_mb",
        # **PR G で足した**（W6-20。`features_ms` の内訳と、参照を使い回せたか）
        "reference_ms",
        "reference_cache",
        "observations_ms",
        "build_ms",
    }
    assert to_record(_summary(cpu_ms=42))["cpu_ms"] == 42


def test_the_record_is_the_response_minus_the_columns() -> None:
    """**一覧は 1 つだけ。** 記録は応答から列に在るものを落としたものである。

    以前は応答と記録で別々に欄を並べていたので、**片方に足してもう片方を忘れる道**が
    あった（W4 プラン §8.5.8）。ここで「射影である」ことを固定しておけば、
    次に欄を足したときも両方に入る。
    """
    summary = _summary(cpu_ms=42)
    detail = to_detail(summary)
    assert set(to_record(summary)) == set(detail) - IN_COLUMNS
    assert set(detail) >= IN_COLUMNS, "列の側の鍵が応答に無い（名前を変えたら両方直す）"


def _summary(*, cpu_ms: int) -> InferSummary:
    return InferSummary(
        system_id="hellocycling",
        status="ok",
        base_observed_at=BASE,
        model_version="m1",
        n_stations=10,
        n_skipped=1,
        n_unknown_ports=2,
        n_rows=9,
        duration_ms=123,
        cpu_ms=cpu_ms,
    )


# ── 所要 CPU（§13.7 の判断）─────────────────────────────────
def test_features_ms_is_reported() -> None:
    """**推論の所要の大半は特徴量づくり**（W4 プラン §6.3 の完了条件）。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.features_ms > 0
    assert to_detail(summary)["features_ms"] == summary.features_ms
    recorded = port.details[0]
    assert recorded is not None and recorded["features_ms"] == summary.features_ms
    # 除外の内訳も残す（なぜ出せなかったかが分かる）
    assert isinstance(recorded["excluded"], dict)
    # **どの版の参照データを使ったか**も残す（00:00〜05:00 JST は 1 つ古い版になる）
    yesterday = (AT.astimezone(JST).date() - timedelta(days=1)).isoformat()
    assert recorded["reference_date"] == yesterday


# ── 予測ログ（`forecast-log/`。D-24、W5 プラン §6.1）──────────
def test_a_cycle_writes_exactly_one_log_file() -> None:
    """**1 サイクル 1 ファイル。** 欠落を数えられるのはこの約束があるから。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.forecast_log == "ok"
    assert list(port.logs) == [forecast_log.log_path("hellocycling", BASE, ARTIFACT.model_version)]


def test_the_log_holds_every_port_that_was_served() -> None:
    """**配った行がそのまま残る。** `station_forecasts` と同じ数・同じ確率になる。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    table = pq.read_table(pa.BufferReader(next(iter(port.logs.values()))))
    assert table.num_rows == len(port.written) == len(STATIONS)
    logged = dict(
        zip(table.column("station_id").to_pylist(), table.column("p_bike_x1000"), strict=True)
    )
    for row in port.written:
        assert logged[row["station_id"]].as_py() == row["p_bike_x1000"]


def test_the_log_can_be_joined_to_the_measurements() -> None:
    """**結合の鍵は `base_observed_at`。** `station_forecasts` と同じ文字列にする。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    table = pq.read_table(pa.BufferReader(next(iter(port.logs.values()))))
    assert set(table.column("base_observed_at").to_pylist()) == {BASE.isoformat()}
    assert {row["base_observed_at"] for row in port.written} == {BASE.isoformat()}


def test_the_log_records_which_feature_set_made_it() -> None:
    """覚え書きは**当てはめたときの版ではなく、いま作った特徴量の版**（W4-17）。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    metadata = pq.read_table(pa.BufferReader(next(iter(port.logs.values())))).schema.metadata
    assert metadata[b"feature_set"] == FEATURE_SET.encode()
    assert metadata[b"system_id"] == b"hellocycling"


def test_a_storage_failure_does_not_stop_the_serving() -> None:
    """**配ることのほうが大事で、ログは作り直せる**（W3-18、D-24）。

    Storage が落ちても `station_forecasts` は埋まり、`inference_log` は `ok` のまま。
    """
    port = ready_port()
    port.fail_forecast_log = True
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert summary.n_rows == len(STATIONS)
    assert port.finished == [(2, "ok", len(STATIONS))]
    assert port.logs == {}


def test_a_storage_failure_is_still_written_down() -> None:
    """**黙って落とさない。** 失敗は `detail` にしか出ないので、種類まで残す。"""
    port = ready_port()
    port.fail_forecast_log = True
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.forecast_log == "failed:TimeoutError"
    recorded = port.details[0]
    assert recorded is not None and recorded["forecast_log"] == "failed:TimeoutError"


def test_the_failure_note_carries_no_message() -> None:
    """**例外の文言は接続先や鍵を抱えうる**（CLAUDE.md §5）。種類だけにする。"""
    port = ready_port()
    port.fail_forecast_log = True
    detail = to_detail(run_inference(port, "hellocycling", NOW))
    assert "storage が応答しない" not in str(detail)


def test_a_dry_run_writes_no_log() -> None:
    """**試し打ちはどこにも書かない**（W4-18）。予測ログも例外ではない。

    書けば `forecast-log/` に候補の確率が混ざり、**実運用 Brier が配っていない
    モデルを測る**ことになる（`station_forecasts` に書かないのと同じ理由）。
    """
    port = ready_port()
    port.candidate = Registered(
        model_version="baseline-candidate",
        kind="baseline",
        feature_set=ARTIFACT.feature_set,
        artifact_path=artifact_path("baseline-candidate"),
        status="candidate",
    )
    summary = run_inference(port, "hellocycling", NOW, "baseline-candidate")
    assert summary.status == "dry_run"
    assert port.logs == {}
    assert "forecast_log" not in to_detail(summary)


def test_a_skipped_cycle_writes_no_log() -> None:
    """**2 度目は掴めないので何も起きない。** ログも増えない。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    run_inference(port, "hellocycling", NOW)
    assert len(port.logs) == 1


def test_the_same_observation_overwrites_the_same_path() -> None:
    """パスは `(基準時刻, 版)` で決まる。**作り直しても増えない。**"""
    first = ready_port()
    run_inference(first, "hellocycling", NOW)
    second = ready_port()
    run_inference(second, "hellocycling", NOW)
    assert list(first.logs) == list(second.logs)
    assert next(iter(first.logs.values())) == next(iter(second.logs.values()))


# ── 内訳がぜんぶ記録に届くこと（W4 プラン §8.5.8）───────────────
#: `NowStats` の欄のうち、**わざと記録に出さないもの**と、その理由。
#:
#: **ここに書いていない欄は、記録に出ていなければならない。** 下の検査がそれを固定する。
#: 出さない judgement をこの表に書かせることで、「うっかり落ちた」と「出さないと決めた」を
#: 区別する——`stations_without_weather` が 1 度も記録に出なかったのは前者だった。
NOT_RECORDED: Final[Mapping[str, str]] = {
    "at": "基準時刻は `base_observed_at` と `generated_at` が列で持っている",
    "predictable": "`stations - skipped` で出る（同じ数を 2 か所に置かない）",
    "rows": "`n_rows` として列に在る",
}


class TroubledPort(FakePort):
    """**0 でない内訳が出る代役。**

    値が 0 のままだと、「本当に 0 だった」のか「配線を忘れて既定値のまま」なのかを
    検査が区別できない。**本番で実際に起きている 2 つの状況**を作る。

      * **天気を別の格子へずらす**（§12 の 119。要求した格子と計算した格子が食い違い、
        4 ポートが恒久的に NULL になっている）→ 全ポートが「天気なし」になる
      * **参照スナップショットから 1 ポート落とす**（§6.3c。新しいポートは載るまで
        予測が出ない）→ 1 ポートが「未掲載」になる
    """

    def list_weather(self, start: datetime, end: datetime) -> tuple[WeatherRow, ...]:
        rows = super().list_weather(start, end)
        return tuple(replace(one, cell_lat_idx=one.cell_lat_idx + 10) for one in rows)

    def download(self, bucket: str, path: str) -> bytes | None:
        if bucket == MODEL_BUCKET:
            return super().download(bucket, path)
        self.downloads.append(path)
        # 台帳の最後の 1 ポートを参照に載せない
        return serving.reference_files(serving.day_of(path), self.rows[:-1]).get(path)


def test_every_now_stat_reaches_the_record() -> None:
    """**`NowStats` が計算した内訳は、出さないと決めたもの以外すべて記録に届く。**

    `stations_without_weather`（PR D）も `stations_unreferenced`（PR C）も、
    計算されて `as_dict()` にも入っていたのに、**`inference_log` には 1 度も出て
    いなかった**（W4 プラン §8.5.8）。§6.3c は「数は `stations_unreferenced` に出る」と
    書いていたが、出ていなかった。

    **数え上げで固定する。** 欄を足して転送を忘れれば、ここが落ちる。
    """
    port = TroubledPort(body=to_bytes(ARTIFACT))
    run_inference(port, "hellocycling", NOW)
    recorded = port.details[0]
    assert recorded is not None
    missing = [
        name
        for name in NowStats.__dataclass_fields__
        if name not in recorded and name not in NOT_RECORDED
    ]
    assert missing == [], f"計算しているのに記録に出ていない内訳: {missing}"


def test_the_ports_without_weather_and_reference_are_recorded() -> None:
    """**2 つの数が、0 でない値で記録に届く。**

    **0 のままの代役では検査にならない**（配線を忘れても既定の 0 と区別できない）。
    `TroubledPort` が本番で起きている 2 つの状況を作り、**その数がそのまま出る**ことを
    確かめる。
    """
    port = TroubledPort(body=to_bytes(ARTIFACT))
    summary = run_inference(port, "hellocycling", NOW)
    recorded = port.details[0]
    assert recorded is not None

    # **計算元と突き合わせる。** 要約どうしで比べると、2 つを取り違えていても
    # 記録と要約が同じ値になるので気づけない
    ready = read_features(
        TroubledPort(body=to_bytes(ARTIFACT)), "hellocycling", AT, frozenset()
    ).ready
    stats = ready.stats

    # 仕込みが効いていること。**2 つが違う数**でなければ取り違えを見抜けない
    assert stats.stations_without_weather > 0, "天気なしのポートを作れていない（仕込みの誤り）"
    assert stats.stations_unreferenced > 0, "未掲載のポートを作れていない（仕込みの誤り）"
    assert stats.stations_without_weather != stats.stations_unreferenced, (
        "2 つが同じ数だと取り違えを見抜けない"
    )

    assert recorded["stations_without_weather"] == stats.stations_without_weather
    assert recorded["stations_unreferenced"] == stats.stations_unreferenced
    assert to_detail(summary)["stations_without_weather"] == stats.stations_without_weather
    assert to_detail(summary)["stations_unreferenced"] == stats.stations_unreferenced


def test_the_diagnostics_are_zero_when_nothing_is_wrong() -> None:
    """**何も起きていなければ 0。** 常に 0 でない数を出しているのではないことを見る。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.n_without_weather == 0
    assert summary.n_unreferenced == 0


def test_both_feature_sets_are_recorded() -> None:
    """**作った版と、当てはめたときの版は別物で、両方要る**（W4-17）。

    ベースラインが読む 6 列は v0 から v4 まで変わっていないので、`model_feature_set`
    が古いまま `feature_set` が v4 になるのが正常である。**片方しか出さないと、
    版を上げたことが記録から読めない。**
    """
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    recorded = port.details[0]
    assert recorded is not None
    assert recorded["feature_set"] == FEATURE_SET
    assert recorded["model_feature_set"] == summary.model_feature_set
    assert "feature_set" in recorded and "model_feature_set" in recorded


def test_the_dry_run_reports_the_same_diagnostics() -> None:
    """**試し打ちでも同じ内訳が出る。** 組み立てが 1 か所になっている証拠になる。

    以前は試し打ちと本番で要約を別々に組み立てていた。**片方だけに欄を足す道**が
    在ったので、ここで両方が同じ経路を通ることを固定する。
    """
    from bikechance_ml.models import artifact as lightgbm_artifact
    from tests.test_model_artifact import ARTIFACT as LGBM

    port = put_profile(ready_port(), _yesterday())
    port.candidate = Registered(
        model_version=LGBM.model_version,
        kind="lightgbm",
        feature_set=LGBM.feature_set,
        artifact_path=lightgbm_artifact.artifact_path(LGBM.model_version),
        status="candidate",
    )
    port.lightgbm_body = lightgbm_artifact.to_bytes(LGBM)

    summary = run_inference(port, "hellocycling", NOW, LGBM.model_version)
    assert summary.status == "dry_run"
    detail = to_detail(summary)
    for name in ("stations_without_weather", "stations_unreferenced", "feature_set"):
        assert name in detail, f"試し打ちの応答に {name} が無い"
    assert detail["feature_set"] == FEATURE_SET
    # **試し打ちは記録しない**ので、`inference_log` には行が増えない（W4-18）
    assert port.details == []


def test_cpu_time_is_measured_and_reported() -> None:
    """**費用は実時間ではなく Active CPU で決まる**（開発プラン §4.5a）。

    `duration_ms` は Storage の取得と PostgREST の往復を含むので、計算に使った時間を
    分けて記録する。
    """
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.cpu_ms >= 0
    assert to_detail(summary)["cpu_ms"] == summary.cpu_ms
    recorded = port.details[0]
    assert recorded is not None and recorded["cpu_ms"] == summary.cpu_ms


def test_cpu_time_is_reported_even_when_nothing_was_inferred() -> None:
    """掴めなかった回も測る。**二重起動の抑止にも CPU は使っている。**"""
    port = ready_port()
    port.base = None
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "skipped"
    assert summary.cpu_ms >= 0


def test_horizons_are_ordered_as_the_contract_says() -> None:
    payload = to_payload(forecasts(), AT, BASE, "m1")
    assert payload[0]["horizons_min"] == sorted(HORIZONS_MIN)
    assert HORIZONS_MIN[0] == 5


def test_probabilities_decay_with_the_horizon_for_an_empty_port() -> None:
    """**台数 0 のポートは、先に行くほど「借りられる」確率が上がる。**

    5 分後に誰かが返す確率より、3 時間後に誰かが返す確率のほうが高い。
    ここが逆なら水平の並びが崩れている。
    """
    result = {one.station_id: one for one in forecasts()}
    empty = result["a"].p_bike_x1000
    assert empty[-1] >= empty[0]


@pytest.mark.parametrize("system", ["hellocycling", "docomo-cycle"])
def test_both_systems_can_be_predicted(system: str) -> None:
    assert len(forecasts(system_id=system)) == len(STATIONS)


def test_it_falls_back_to_an_older_reference_before_dawn() -> None:
    """**00:00〜05:00 JST は前日の版がまだ無い**（05:00 に書かれる。§12 の 118）。

    そこで止めると 1 日の 5 分の 1 で予測が出なくなる。1 つ古い版に下がり、
    **どちらを使ったかを記録する**。
    """

    @dataclass
    class OnlyOlder(FakePort):
        """前日の版がまだ置かれていない朝。"""

        def download(self, bucket: str, path: str) -> bytes | None:
            if bucket != MODEL_BUCKET and serving.day_of(path) == _yesterday():
                return None
            return super().download(bucket, path)

    port = OnlyOlder(body=to_bytes(ARTIFACT))
    features = read_features(port, "hellocycling", AT, frozenset())
    assert features.reference_day == _yesterday() - timedelta(days=1)
    assert features.ready.table.num_rows > 0


def _yesterday() -> date:
    return AT.astimezone(JST).date() - timedelta(days=1)


def test_it_reads_yesterdays_reference() -> None:
    """**学習と同じ規則で「前日の版」を読む**（W3 プラン §14.3）。

    「学習は前日、推論は最新」にすると、そこが新しい train/serve skew になる。
    """
    port = ready_port()
    features(port)
    yesterday = (AT.astimezone(JST).date() - timedelta(days=1)).isoformat()
    assert port.downloads, "参照スナップショットを読んでいない"
    assert all(f"date={yesterday}" in path for path in port.downloads)


# ── 参照の使い回し（W6 の PR G の⑤、W6-20）─────────────────────
@dataclass
class SomeDaysMissing(FakePort):
    """参照の版が、日によってまだ置かれていない（05:00 JST の `/ml/reference` の前）。"""

    missing_days: set[date] = field(default_factory=set)

    def download(self, bucket: str, path: str) -> bytes | None:
        if bucket != MODEL_BUCKET and serving.day_of(path) in self.missing_days:
            self.downloads.append(path)
            return None
        return super().download(bucket, path)


def _reads_of(port: FakePort, day: date) -> int:
    """その日の参照を読みに行った回数（無かった版を確かめた往復も数える）。"""
    return sum(1 for one in port.downloads if serving.day_of(one) == day)


def _ipc(table: pa.Table) -> bytes:
    """表のバイト列（Arrow IPC）。**NaN も NULL の位置も型も含めて**比べるため。"""
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table.combine_chunks())
    return bytes(sink.getvalue())


def test_a_reused_reference_gives_the_same_features() -> None:
    """**使い回しても答えは 1 バイトも変わらない**（契約 40）。2 周期目は読みも組み立てもしない。"""
    port = ready_port()
    fresh = read_features(port, "hellocycling", AT, frozenset())
    reused = read_features(port, "hellocycling", AT, frozenset())
    assert (fresh.stages.reference_cache, reused.stages.reference_cache) == ("miss", "hit")
    assert _reads_of(port, _yesterday()) == 2, "2 周期目に参照を読み直した（2 本は 1 周期目）"
    assert _ipc(reused.ready.table) == _ipc(fresh.ready.table)
    assert reused.ready.stats == fresh.ready.stats


def test_before_dawn_it_still_checks_for_yesterdays_reference() -> None:
    """**朝の穴でも、前日の版が置かれたかを毎周期確かめる**（使い回す前と同じ往復）。

    持っているのが前々日の版でも、前日の版が置かれた次の周期から移る。使い回したせいで
    「05:00 を過ぎても古い版のまま」にならない。
    """
    older = _yesterday() - timedelta(days=1)
    port = SomeDaysMissing(body=to_bytes(ARTIFACT), missing_days={_yesterday()})
    first = read_features(port, "hellocycling", AT, frozenset())
    second = read_features(port, "hellocycling", AT, frozenset())
    assert (first.reference_day, second.reference_day) == (older, older)
    assert (first.stages.reference_cache, second.stages.reference_cache) == ("miss", "hit")
    assert (_reads_of(port, _yesterday()), _reads_of(port, older)) == (2, 2)
    # 05:00 JST：前日の版が置かれた
    port.missing_days = set()
    third = read_features(port, "hellocycling", AT, frozenset())
    assert (third.reference_day, third.stages.reference_cache) == (_yesterday(), "miss")


def test_after_midnight_the_held_reference_serves_as_the_older_one() -> None:
    """**日付が変わると、持っている版は「1 つ古い版」になる。**

    前日の版が置かれるまでは、持っている版をそのまま使い、読み直さない。
    """
    today = AT.astimezone(JST).date()
    port = SomeDaysMissing(body=to_bytes(ARTIFACT), missing_days={today})
    before = read_features(port, "hellocycling", AT, frozenset())
    midnight = datetime.combine(today + timedelta(days=1), time(0, 30), tzinfo=JST)
    after = read_features(port, "hellocycling", midnight.astimezone(UTC), frozenset())
    assert (before.reference_day, after.reference_day) == (_yesterday(), _yesterday())
    assert after.stages.reference_cache == "hit"
    assert _reads_of(port, _yesterday()) == 2, "持っている版を読み直した"


def test_a_failed_read_is_not_taken_as_missing() -> None:
    """**読めなかった版を「無い」と読み替えない**（黙って古い版に下がらない。使い回す前と同じ）。"""

    @dataclass
    class Broken(FakePort):
        def download(self, bucket: str, path: str) -> bytes | None:
            if bucket != MODEL_BUCKET:
                raise SupabaseError(SupabaseFailure("storage", 503, "HttpStatus", "unavailable"))
            return super().download(bucket, path)

    with pytest.raises(SupabaseError):
        read_features(Broken(body=to_bytes(ARTIFACT)), "hellocycling", AT, frozenset())


def test_the_held_reference_cannot_be_written() -> None:
    """**使い回す配列は書き込めない。** 書き換える道があれば、次の周期の答えが黙って変わる。"""
    port = ready_port()
    held, reused = reference_for(port, AT.astimezone(JST).date())
    assert not reused
    arrays = [
        getattr(record, one.name)
        for record in (held.facts, held.links)
        for one in dataclasses.fields(record)
    ]
    assert all(not one.flags.writeable for one in arrays if isinstance(one, np.ndarray))
    with pytest.raises(ValueError, match="read-only"):
        held.facts.lat[0] = 0.0


def test_the_stages_of_the_features_are_recorded() -> None:
    """**段ごとの所要を残す**（W6 の PR G、W6-20）。内訳の和は `features_ms` を超えない。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    run_inference(port, "docomo-cycle", NOW)
    first, second = port.details
    assert first is not None and second is not None
    stages = [first[name] for name in ("reference_ms", "observations_ms", "build_ms")]
    numbers = [one for one in stages if isinstance(one, int) and one >= 0]
    assert len(numbers) == len(stages)
    assert sum(numbers) <= summary.features_ms
    # 2 系統目は、1 系統目が組み立てた参照を使い回す
    assert (first["reference_cache"], second["reference_cache"]) == ("miss", "hit")


def test_it_reads_the_two_windows_of_its_own_system_and_one_of_the_other() -> None:
    """**他系統は近傍のためだけに居る。** 履歴まで読むと所要が倍になる（§6.3）。"""
    port = ready_port()
    features(port)
    own = [one for one in port.reads if one[0] == "hellocycling"]
    other = [one for one in port.reads if one[0] == "docomo-cycle"]
    assert len(own) == 2
    assert len(other) == 1
    # 他系統の窓は、自系統のどの窓よりも短い
    span = min((end - start) for _, start, end in own)
    assert (other[0][2] - other[0][1]) < span


# ── 入口（`/ml/infer/{system}`）────────────────────────────────
@contextmanager
def lend(port: FakePort) -> Iterator[FakePort]:
    yield port


def client_for(port: FakePort, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    return TestClient(build_app(make_infer_port=lambda: lend(port)))


AUTH = {"Authorization": "Bearer s3cret"}


def test_route_requires_the_cron_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """**DB にもログにも何も書かずに弾く。**"""
    port = ready_port()
    response = client_for(port, monkeypatch).get("/ml/infer/hellocycling")
    assert response.status_code == 401
    assert port.claims == []


def test_route_rejects_an_unknown_system(monkeypatch: pytest.MonkeyPatch) -> None:
    """**DB に問い合わせる前に弾く。**"""
    port = ready_port()
    response = client_for(port, monkeypatch).get("/ml/infer/nope", headers=AUTH)
    assert response.status_code == 400
    assert response.json()["title"] == "unknown_system"
    assert port.claims == []


def test_route_needs_an_active_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """**配る版は登録簿が決める**（W4-08）。登録が無ければ 500 で、黙って配らない。"""
    port = ready_port()
    port.registered = None
    response = client_for(port, monkeypatch).get("/ml/infer/hellocycling", headers=AUTH)
    assert response.status_code == 500
    assert response.json()["title"] == "misconfigured"
    assert port.claims == []


def test_route_can_try_a_candidate_without_writing(monkeypatch: pytest.MonkeyPatch) -> None:
    """**候補は試し打ちになる。** どこにも書かず、確率だけ返す（W4-07）。"""
    port = ready_port()
    port.candidate = Registered(
        model_version="lgbm-v0-test",
        kind="baseline",  # 中身はベースラインの成果物を使い回す（配線だけ見る）
        feature_set=ARTIFACT.feature_set,
        artifact_path=artifact_path(ARTIFACT.model_version),
        status="candidate",
    )
    response = client_for(port, monkeypatch).get(
        "/ml/infer/hellocycling?model=lgbm-v0-test", headers=AUTH
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "dry_run"
    assert body["rows"] == 0
    assert body["predicted"] == len(STATIONS)
    assert len(body["sample"]["p_bike_x1000"]) == len(HORIZONS_MIN)
    # **掴んでいない・書いていない**（本物の推論を邪魔しない）
    assert port.claims == []
    assert port.written == []
    assert port.finished == []


def test_route_runs_and_returns_the_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    port = ready_port()
    response = client_for(port, monkeypatch).get("/ml/infer/hellocycling", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["status"] == "ok"
    assert body["rows"] == len(STATIONS)


def test_route_is_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    """**Cron の二重起動でも 200。** 2 度目は何も書かない。"""
    port = ready_port()
    client = client_for(port, monkeypatch)
    client.get("/ml/infer/hellocycling", headers=AUTH)
    again = client.get("/ml/infer/hellocycling", headers=AUTH)
    assert again.status_code == 200
    assert again.json()["status"] == "skipped"
    assert len(port.written) == len(STATIONS)


def test_route_reports_a_missing_artifact_as_500(monkeypatch: pytest.MonkeyPatch) -> None:
    """**500 を返し、失敗として記録する。**

    500 にするのは Vercel Observability のエラー率検知を効かせるため（CLAUDE.md §3）。
    掴んだ後の失敗なので、`inference_log` にも `failed` が残る。
    """
    port = FakePort(body=None)
    response = client_for(port, monkeypatch).get("/ml/infer/hellocycling", headers=AUTH)
    assert response.status_code == 500
    body = response.json()
    assert body["status"] == "failed"
    assert body["error"] == "MissingArtifactError"
    assert port.finished == [(2, "failed", 0)]


# ── 成果物のキャッシュ ────────────────────────────────────────
def test_artifact_is_fetched_once_per_version() -> None:
    """**3.2 MB を 5 分毎に取り直さない**（開発プラン §8.2）。"""
    port = CountingPort(body=to_bytes(ARTIFACT))
    registry.load(port, _registered(ARTIFACT.model_version))
    registry.load(port, _registered(ARTIFACT.model_version))
    assert port.fetches == 1


def test_a_new_version_replaces_the_cache() -> None:
    port = CountingPort(body=to_bytes(ARTIFACT))
    registry.load(port, _registered(ARTIFACT.model_version))
    registry.load(port, _registered("another-version"))
    assert port.fetches == 2


def _registered(model_version: str) -> Registered:
    return Registered(
        model_version=model_version,
        kind="baseline",
        feature_set=ARTIFACT.feature_set,
        artifact_path=artifact_path(model_version),
        status="active",
    )


@dataclass
class CountingPort(FakePort):
    """成果物を取りに行った回数を数えるだけの口。"""

    fetches: int = 0

    def download(self, bucket: str, path: str) -> bytes | None:
        self.fetches += 1
        return self.body


# ── LightGBM の版で通す（W4 プラン §6.5 の完了条件）─────────
def test_a_lightgbm_candidate_produces_probabilities() -> None:
    """**特徴量 → 行列 → 木 → 確率**が 1 本で通る。

    完了条件の「候補の版で確率が出る」をここで固定する。成果物は
    `tests/test_model_artifact.py` が作った小さな森で、**中身は乱数**なので値に意味は
    無い——見るのは**経路が通ること**と、**確率が 0〜1000 に収まること**である。
    """
    from bikechance_ml.models import artifact as lightgbm_artifact
    from tests.test_model_artifact import ARTIFACT as LGBM

    port = put_profile(ready_port(), _yesterday())
    port.candidate = Registered(
        model_version=LGBM.model_version,
        kind="lightgbm",
        feature_set=LGBM.feature_set,
        artifact_path=lightgbm_artifact.artifact_path(LGBM.model_version),
        status="candidate",
    )
    port.lightgbm_body = lightgbm_artifact.to_bytes(LGBM)

    summary = run_inference(port, "hellocycling", NOW, LGBM.model_version)
    assert summary.status == "dry_run"
    assert summary.model_kind == "lightgbm"
    assert summary.n_predicted == len(STATIONS)
    # **全ポート共通のモデルなので「知らないポート」が無い**（B2 と違う）
    assert summary.n_unknown_ports == 0
    probabilities = summary.sample["p_bike_x1000"]
    assert isinstance(probabilities, list)
    assert len(probabilities) == len(HORIZONS_MIN)
    assert all(0 <= one <= 1000 for one in probabilities)
    # **どこにも書いていない**
    assert port.claims == []
    assert port.written == []


def test_a_lightgbm_model_refuses_another_feature_set() -> None:
    """**61 列すべてを読むので、版が違えば配らない**（W4-17）。"""
    from dataclasses import replace as _replace

    from bikechance_ml.models import artifact as lightgbm_artifact
    from tests.test_model_artifact import ARTIFACT as LGBM

    stale = _replace(LGBM, feature_set="v1")
    port = ready_port()
    port.candidate = Registered(
        model_version=stale.model_version,
        kind="lightgbm",
        feature_set="v1",
        artifact_path=lightgbm_artifact.artifact_path(stale.model_version),
        status="candidate",
    )
    port.lightgbm_body = lightgbm_artifact.to_bytes(stale)
    with pytest.raises(FeatureSetMismatchError):
        run_inference(port, "hellocycling", NOW, stale.model_version)


# ── ポートプロファイル（W6 の PR D、J2）──────────────────────────
def _recorded(port: FakePort) -> Mapping[str, object]:
    recorded = port.details[0]
    assert recorded is not None
    return recorded


def test_the_inference_reads_yesterdays_profile() -> None:
    """**前日の版を読む**（J2 の完了条件 1。学習と同じ `source_day`）。日付は記録に出る。"""
    port = put_profile(ready_port(), _yesterday())
    run_inference(port, "hellocycling", NOW)
    recorded = _recorded(port)
    assert recorded["profile_date"] == _yesterday().isoformat()
    assert recorded["profile_reason"] is None
    assert recorded["feature_set"] == "v4"


def test_the_profile_columns_are_filled_from_the_edition() -> None:
    """**読めたら `prof_*` が埋まる**（学習と同じ値。セルが在るのに NULL で配らない）。"""
    features = read_features(
        put_profile(ready_port(), _yesterday()), "hellocycling", AT, frozenset()
    )
    table = features.ready.table
    assert table.num_rows > 0
    assert table.column("prof_p_bike").null_count == 0
    assert min(table.column("prof_n_days").to_pylist()) > 0
    assert features.ready.stats.profile_date == _yesterday().isoformat()


def test_the_morning_hole_reads_the_edition_before() -> None:
    """**前日の版がまだ無い朝は、1 つ古い版を読む**（W6-04、契約 32）。まず前日の版を見に行く。"""
    older = _yesterday() - timedelta(days=1)
    port = put_profile(ready_port(), older)
    run_inference(port, "hellocycling", NOW)
    assert _recorded(port)["profile_date"] == older.isoformat()
    assert port.ranges[0][0] == profile_path(_yesterday(), profile.PROFILE_NAME)


def test_two_days_without_a_profile_still_serve_the_baseline() -> None:
    """**2 日とも無くても配る**（B3 は `prof_*` を読まない）。理由は記録に残る（W6-05）。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert len(port.written) == len(STATIONS)
    recorded = _recorded(port)
    assert (recorded["profile_date"], recorded["profile_reason"]) == (None, "missing")
    assert len({path for path, _ in port.ranges}) == PROFILE_FALLBACK_DAYS, "2 日前まで探して止める"


def test_an_edition_in_the_old_order_is_neither_read_nor_skipped() -> None:
    """**前の並びの版は読まない**（丸ごと落とさない）。**1 つ古い版にも下がらない**——在るのに
    読めない版を飛ばすと、読むはずの版と記録が食い違う。"""
    old_body = to_parquet_bytes(
        PROFILE_TABLE.sort_by([(one, "ascending") for one in profile.KEY_COLUMNS])
    )
    port = put_profile(ready_port(), _yesterday(), old_body)
    put_profile(port, _yesterday() - timedelta(days=1))
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    recorded = _recorded(port)
    assert (recorded["profile_date"], recorded["profile_reason"]) == (None, "failed:LayoutError")
    # **止まっても、落としたぶんは記録に出る**（末尾の 1 回だけ。行群は取っていない）
    assert summary.profile_bytes == min(len(old_body), TAIL_PROBE_B)


def test_a_storage_failure_is_recorded_not_fatal() -> None:
    """**Storage が不調でも配る**（その周期の `prof_*` が NULL になるだけ）。"""
    port = put_profile(ready_port(), _yesterday())
    port.fail_range = True
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert len(port.written) == len(STATIONS)
    # 段・例外の名前・状態まで残る（W11 の PR S、所見 245。以前は `failed:SupabaseError` だけ）
    assert _recorded(port)["profile_reason"] == "failed:SupabaseError(storage/HttpStatus 503)"


@dataclass
class DownPort(FakePort):
    """観測の読み込みが時間切れで落ちる口（Supabase の一時的な不調。所見 245）。"""

    def list_snapshots(
        self, system_id: str, start: datetime, end: datetime
    ) -> tuple[Snapshot, ...]:
        raise SupabaseError(SupabaseFailure("rest", None, "ReadTimeout", "timed out (***)"))


def test_a_failed_cycle_records_where_supabase_failed() -> None:
    """**落ちた周期の記録に、段・例外の名前が残る**（W11 の PR S、所見 245）。本文は残さない。

    以前は `SupabaseError` だけで、切断か時間切れか 5xx かを記録から言えなかった。
    """
    port = DownPort(body=to_bytes(ARTIFACT))
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "failed"
    assert summary.error == "SupabaseError(rest/ReadTimeout)"
    assert port.errors == ["SupabaseError(rest/ReadTimeout)"]
    assert port.details == [None], "取り直しが無ければ、落ちた周期の detail は今までどおり null"


def test_a_failed_cycle_keeps_the_retries_it_made() -> None:
    """**取り直しても落ちた周期は、取り直したことも残す**（2 度目も落ちたと分かる）。"""
    port = DownPort(body=to_bytes(ARTIFACT), retried=("rest/ReadTimeout",))
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.supabase_retries == ("rest/ReadTimeout",)
    assert port.details == [{"supabase_retries": ["rest/ReadTimeout"]}]


def test_retries_are_recorded_only_in_cycles_that_had_them() -> None:
    """**取り直した周期だけ `detail.supabase_retries` が出る**（いつもの周期の記録は同じ）。"""
    quiet = ready_port()
    run_inference(quiet, "hellocycling", NOW)
    assert "supabase_retries" not in _recorded(quiet)
    retried = ready_port()
    retried.retried = ("storage/ReadTimeout", "rest/HttpStatus 503")
    summary = run_inference(retried, "hellocycling", NOW)
    assert summary.status == "ok"
    assert _recorded(retried)["supabase_retries"] == ["storage/ReadTimeout", "rest/HttpStatus 503"]


def test_an_unknown_failure_is_recorded_not_fatal() -> None:
    """**知らない失敗でも配る**（W6-05）。種類は `profile_reason` に残る（握り潰しにならない）。"""

    @dataclass
    class Buggy(FakePort):
        def download_range(self, bucket: str, path: str, byte_range: str) -> Piece | None:
            raise ValueError("読み口の不具合")

    port = Buggy(body=to_bytes(ARTIFACT))
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert len(port.written) == len(STATIONS)
    assert _recorded(port)["profile_reason"] == "failed:ValueError"


def test_a_broken_edition_is_caught_before_the_build() -> None:
    """**同じセルが 2 行ある版は、組み立ての前に止めて配る**（途中で止まると B3 まで止まる）。

    重ねるのは**その周期が要るセルの行**——要らない行群は読まないので、そこが壊れていても見えない。
    """
    kind, slot = profile.serving_cells(AT, frozenset())[0]
    needed = PROFILE_TABLE.filter(
        pc.and_(
            pc.equal(PROFILE_TABLE.column("dow_type"), kind),
            pc.equal(PROFILE_TABLE.column("slot15"), slot),
        )
    )
    doubled = pa.concat_tables([PROFILE_TABLE, needed.slice(0, 1)])
    ordered = doubled.sort_by([(one, "ascending") for one in profile.PROFILE_ORDER])
    port = put_profile(ready_port(), _yesterday(), profile_bytes(ordered))
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert _recorded(port)["profile_reason"] == "failed:CorruptProfileError"


def test_only_the_needed_groups_are_fetched() -> None:
    """**要る行群だけを取る**（J2 の完了条件 3。1 周期 2 MB 未満の土台）。"""
    port = put_profile(ready_port(), _yesterday())
    summary = run_inference(port, "hellocycling", NOW)
    body = port.profiles[profile_path(_yesterday(), profile.PROFILE_NAME)]
    assert 0 < summary.profile_bytes < len(body)
    assert len(port.ranges) <= 2 + len(HORIZONS_MIN), "末尾・フッタの残り・行群（多くて 8 範囲）"


def test_the_record_carries_the_profile_costs() -> None:
    """**J2 の完了条件 2・3 の材料が記録に出る**（下り・読み・成果物の読み・プロセスの山）。"""
    port = put_profile(ready_port(), _yesterday())
    run_inference(port, "hellocycling", NOW)
    recorded = _recorded(port)
    numbers = {
        name: recorded[name]
        for name in ("profile_bytes", "profile_load_ms", "model_load_ms", "rss_mb")
    }
    assert all(isinstance(value, int) and value >= 0 for value in numbers.values()), numbers
    assert numbers["profile_bytes"] != 0
    assert numbers["rss_mb"] != 0


#: 読み比べる基準時刻と祝日。**曜日種別の変わり目（金曜の夜・23:55）と祝日の前夜**を含む。
PARITY_TIMES: Final[tuple[tuple[datetime, tuple[date, ...]], ...]] = (
    (AT, ()),
    (datetime(2026, 9, 11, 21, 30, tzinfo=JST).astimezone(UTC), ()),
    (datetime(2026, 9, 11, 23, 55, tzinfo=JST).astimezone(UTC), ()),
    (datetime(2026, 9, 22, 23, 0, tzinfo=JST).astimezone(UTC), (date(2026, 9, 23),)),
)

#: 全セル（3 曜日種別 × 96 枠）。**全部を読んだ版**を作るのに使う。
ALL_CELLS: Final[tuple[tuple[str, int], ...]] = tuple(
    (kind, slot) for kind in DOW_TYPE_ORDER for slot in range(profile.SLOTS_PER_DAY)
)


def _profile_port(at: datetime, holidays: tuple[date, ...]) -> FakePort:
    port = put_profile(ready_port(), at.astimezone(JST).date() - timedelta(days=1))
    port.holidays = holidays
    return port


@pytest.mark.parametrize(("at", "holidays"), PARITY_TIMES)
def test_reading_only_the_needed_cells_gives_the_same_features(
    at: datetime, holidays: tuple[date, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """**要るセルだけを読んでも、全部を読んだときと同じ特徴量が出る**（`serving_cells` の約束）。

    全部を読んだ版は、`serving_cells` を全セルに差し替えて作る。**引くセルが 1 つでも漏れて
    いれば、ここで違う表になる**（次の検査が、それが本当に起きることを確かめる）。
    """
    partial = read_features(_profile_port(at, holidays), "hellocycling", at, frozenset(holidays))
    monkeypatch.setattr(profile, "serving_cells", lambda at, holidays: ALL_CELLS)
    full = read_features(_profile_port(at, holidays), "hellocycling", at, frozenset(holidays))
    assert partial.ready.table.num_rows > 0
    assert partial.ready.table.column("prof_p_bike").null_count == 0
    assert full.ready.table.equals(partial.ready.table)
    assert full.profile.bytes_read > partial.profile.bytes_read


def test_a_missing_cell_would_change_the_features(monkeypatch: pytest.MonkeyPatch) -> None:
    """**上の検査が空振りしていない**：要るセルを 1 つ抜くと、表が変わる。"""
    full = read_features(_profile_port(AT, ()), "hellocycling", AT, frozenset())
    needed = profile.serving_cells(AT, frozenset())
    monkeypatch.setattr(profile, "serving_cells", lambda at, holidays: needed[:-1])
    short = read_features(_profile_port(AT, ()), "hellocycling", AT, frozenset())
    assert not short.ready.table.equals(full.ready.table)


def test_the_baseline_serves_the_same_probabilities_with_or_without_the_profile() -> None:
    """**J2 のマージで配る確率は 1 つも変わらない**（B3 は `prof_*` を読まない。戻し方の根拠）。"""
    with_profile = put_profile(ready_port(), _yesterday())
    without = ready_port()
    run_inference(with_profile, "hellocycling", NOW)
    run_inference(without, "hellocycling", NOW)
    assert with_profile.written == without.written


def _lightgbm_port(status: str) -> FakePort:
    """**`prof_*` を読む版**（v4 の森）を、`active` か候補として登録した代役。"""
    from bikechance_ml.models import artifact as lightgbm_artifact
    from tests.test_model_artifact import ARTIFACT as LGBM

    port = ready_port()
    row = Registered(
        model_version=LGBM.model_version,
        kind="lightgbm",
        feature_set=LGBM.feature_set,
        artifact_path=lightgbm_artifact.artifact_path(LGBM.model_version),
        status=status,
    )
    port.registered, port.candidate = (row, None) if status == "active" else (port.registered, row)
    port.lightgbm_body = lightgbm_artifact.to_bytes(LGBM)
    return port


def test_a_model_that_reads_the_profile_is_not_served_without_it() -> None:
    """**`prof_*` を読む版は、プロファイルを読めなかった周期に配らない**（W6-05、契約 29・33）。

    黙って NULL で配ると、例外を出さずに確率だけがずれる。**その周期は failed と記録する。**
    """
    port = _lightgbm_port("active")
    summary = run_inference(port, "hellocycling", NOW)
    assert (summary.status, summary.error) == ("failed", "ProfileRequiredError")
    assert port.written == []


def test_the_same_model_is_served_when_the_profile_is_read() -> None:
    port = put_profile(_lightgbm_port("active"), _yesterday())
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert len(port.written) == len(STATIONS)


def test_a_dry_run_of_such_a_model_needs_the_profile_too() -> None:
    """**試し打ちでも止める**（プロファイル無しの `prof_*` で出した確率は、見ても意味が無い）。"""
    port = _lightgbm_port("candidate")
    assert port.candidate is not None
    with pytest.raises(ProfileRequiredError):
        run_inference(port, "hellocycling", NOW, port.candidate.model_version)


def test_without_a_profile_the_profile_columns_are_empty() -> None:
    """**読めなければ `prof_*` は NULL、`prof_n_days` は 0**（0 で埋めない。版の無い日と同じ）。"""
    ready = read_features(ready_port(), "hellocycling", AT, frozenset()).ready
    table = ready.table
    assert table.num_rows > 0
    for name in PROFILE_COLUMNS:
        if name == "prof_n_days":
            assert set(table.column(name).to_pylist()) == {0}
        else:
            assert table.column(name).null_count == table.num_rows, name
    assert ready.stats.profile_date is None


def test_the_baseline_does_not_read_the_profile_columns() -> None:
    """**B3 の確率は `prof_*` に左右されない**（J1 の完了条件 4）。

    J1 のマージで配る確率が変わらない根拠はこれである。`prof_*` を**でたらめな値で埋めた
    表**と NULL のままの表で、**確率も「気候値が引けたか」も 1 ビットも変わらない**ことを
    見る。B3 が読むのは 6 列（システム・ポート・日・水平・日内分・目標の曜日種別）と台数だけ。
    """
    served = read_features(ready_port(), "hellocycling", AT, frozenset()).ready.table
    filled = served
    for index, name in enumerate(PROFILE_COLUMNS):
        position = filled.schema.get_field_index(name)
        values = [0.123 * (index + 1) + row % 7 for row in range(served.num_rows)]
        field = filled.schema.field(name)
        column = pa.array(
            [int(one) + 1 for one in values] if name == "prof_n_days" else values, type=field.type
        )
        filled = filled.set_column(position, field, column)
    assert not filled.equals(served), "埋めたつもりの表が元のまま（仕込みの誤り）"

    predictor = BaselinePredictor(artifact=ARTIFACT)
    plain = predictor.predict("hellocycling", AT, served)
    noisy = predictor.predict("hellocycling", AT, filled)
    for target in ("bike", "dock"):
        assert plain.probability[target].tobytes() == noisy.probability[target].tobytes()
        assert plain.informed[target].tobytes() == noisy.informed[target].tobytes()


# ── shadow（W6 の PR E、契約 31・33・34）───────────────────────────
#: shadow に置く B3 の版の名前。
SHADOW_VERSION: Final[str] = "baseline-b3-v0-shadow"


def shadow_artifact() -> Artifact:
    """**確率が active と違う** B3（ポートの台数を入れ替えた実績で当てはめる）。

    active と同じ確率だと、shadow が active の口で歩いていても、予測ログの中身で見分けられない。
    """
    rows = [
        fixture.row(day, system, station, horizon, bikes, 9 - bikes, 1 if bikes else 0, 1)
        for day in fixture.DAYS
        for system in ("hellocycling", "docomo-cycle")
        for horizon in HORIZONS_MIN
        for station, bikes in (("a", 7), ("b", 0), ("c", 1))
    ]
    built = build_artifact(
        to_samples(fixture.to_table(rows)), fixture.DAYS, FromSamples(min_samples=2)
    )
    return replace(built, model_version=SHADOW_VERSION)


SHADOW_ARTIFACT: Final[Artifact] = shadow_artifact()


def _shadow_row() -> Registered:
    return Registered(
        model_version=SHADOW_VERSION,
        kind="baseline",
        feature_set=SHADOW_ARTIFACT.feature_set,
        artifact_path=artifact_path(SHADOW_VERSION),
        status="shadow",
    )


def shadow_port(body: bytes | None = None) -> FakePort:
    """active（B3）に、**確率の違う B3 を shadow として**足した代役。`body` で中身を差し替える。"""
    port = ready_port()
    port.shadow = _shadow_row()
    port.model_bodies[port.shadow.artifact_path] = (
        to_bytes(SHADOW_ARTIFACT) if body is None else body
    )
    return port


def _log_path(model_version: str) -> str:
    return forecast_log.log_path("hellocycling", BASE, model_version)


def _logged_bikes(port: FakePort, model_version: str) -> dict[str, list[int]]:
    """予測ログに残った `p_bike_x1000`（ポート → 水平ごと）。"""
    table = pq.read_table(pa.BufferReader(port.logs[_log_path(model_version)]))
    return dict(
        zip(
            table.column("station_id").to_pylist(),
            table.column("p_bike_x1000").to_pylist(),
            strict=True,
        )
    )


def _shadow_detail(port: FakePort) -> Mapping[str, object]:
    shadow = _recorded(port)["shadow"]
    assert isinstance(shadow, dict)
    return shadow


def _served_alone() -> FakePort:
    """shadow の無い同じ周期（**比べる相手**。active の結果はこれと同じでなければならない）。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    return port


def test_without_a_shadow_the_record_is_what_it_was() -> None:
    """**shadow が無い本番では、記録がデプロイの前と同じ**（PR E の完了条件 1）。欄も出さない。"""
    port = ready_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.shadow is None
    assert "shadow" not in _recorded(port)
    assert list(port.logs) == [_log_path(ARTIFACT.model_version)]


def test_the_shadow_writes_only_its_forecast_log() -> None:
    """**shadow は予測ログにだけ書く**（契約 34）。`station_forecasts` と記録の列は active のもの。

    shadow の結果は `detail.shadow` にだけ出る。
    """
    alone = _served_alone()
    port = shadow_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert (summary.status, summary.model_version) == ("ok", ARTIFACT.model_version)
    assert port.written == alone.written
    assert port.finished == alone.finished
    assert list(port.logs) == [_log_path(ARTIFACT.model_version), _log_path(SHADOW_VERSION)]
    shadow = _shadow_detail(port)
    assert (shadow["model_version"], shadow["status"], shadow["forecast_log"]) == (
        SHADOW_VERSION,
        "ok",
        "ok",
    )
    assert set(shadow) == {"model_version", "status", "forecast_log", "model_load_ms", "predict_ms"}


def test_the_shadow_predicts_as_it_would_if_it_were_active() -> None:
    """**shadow の確率は、同じ版を active にしたときと同じ**——同じ特徴量の表から、自分の口で出す。

    予測ログの 2 つの時刻（`generated_at`・`base_observed_at`）も active と同じになる。
    """
    port = shadow_port()
    run_inference(port, "hellocycling", NOW)
    as_active = FakePort(body=to_bytes(SHADOW_ARTIFACT))
    as_active.registered = replace(_shadow_row(), status="active")
    run_inference(as_active, "hellocycling", NOW)
    shadow_bikes = _logged_bikes(port, SHADOW_VERSION)
    assert shadow_bikes == {row["station_id"]: row["p_bike_x1000"] for row in as_active.written}
    assert shadow_bikes != _logged_bikes(port, ARTIFACT.model_version), "仕込みの確率が同じ"
    active_log, shadow_log = (
        pq.read_table(pa.BufferReader(port.logs[_log_path(one)]))
        for one in (ARTIFACT.model_version, SHADOW_VERSION)
    )
    assert shadow_log.schema.metadata == active_log.schema.metadata
    assert shadow_log.column("base_observed_at").equals(active_log.column("base_observed_at"))


def test_the_shadow_walks_after_the_active_is_served_and_logged() -> None:
    """**配って予測ログを置いてから shadow を歩く**（契約 34。配ってから記録する、を崩さない）。"""
    port = shadow_port()
    run_inference(port, "hellocycling", NOW)
    first_log = port.events.index("log")
    assert set(port.events[:first_log]) == {"upsert"}
    assert port.events[first_log:] == ["log", "log"]


def _missing_shadow() -> Registered:
    """成果物が Storage に無い shadow（`lightgbm/` に何も置いていない）。"""
    return Registered(
        model_version="lgbm-v1-missing",
        kind="lightgbm",
        feature_set=FEATURE_SET,
        artifact_path="lightgbm/lgbm-v1-missing.json.gz",
        status="shadow",
    )


def test_a_failing_shadow_leaves_the_active_as_it_is() -> None:
    """**shadow の例外で active は変わらない**（W6-06）。理由は `detail.shadow` にだけ残る。"""
    alone = _served_alone()
    port = ready_port()
    port.shadow = _missing_shadow()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert (port.written, port.logs, port.finished) == (alone.written, alone.logs, alone.finished)
    shadow = _shadow_detail(port)
    assert (shadow["model_version"], shadow["status"], shadow["forecast_log"]) == (
        "lgbm-v1-missing",
        "failed:MissingArtifactError",
        "",
    )


def test_a_shadow_lookup_failure_leaves_the_active_as_it_is() -> None:
    """**shadow の行を引けなくても配る**。引けなかったことは `detail.shadow` に残る（黙らない）。"""
    alone = _served_alone()
    port = ready_port()
    port.fail_shadow_lookup = True
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert (port.written, port.logs) == (alone.written, alone.logs)
    assert _shadow_detail(port) == {
        "model_version": None,
        "status": "failed:SupabaseError(rest/HttpStatus 503)",
        "forecast_log": "",
        "model_load_ms": 0,
        "predict_ms": 0,
    }


def test_a_shadow_claiming_the_active_version_does_not_overwrite_its_log() -> None:
    """**成果物が active と同じ版を名乗る shadow は歩かない**——予測ログの置き場所が重なる。

    行の名前は主キーなので重ならないが、成果物の中の版は登録簿が確かめていない。
    """
    alone = _served_alone()
    port = shadow_port(body=to_bytes(ARTIFACT))
    run_inference(port, "hellocycling", NOW)
    assert port.logs == alone.logs
    assert _shadow_detail(port)["status"] == "failed:ShadowSameAsActiveError"


def _lightgbm_shadow_port() -> FakePort:
    """**`prof_*` を読む版**（v4 の森）を shadow にした代役。active は B3 のまま。"""
    from bikechance_ml.models import artifact as lightgbm_artifact
    from tests.test_model_artifact import ARTIFACT as LGBM

    port = ready_port()
    port.shadow = Registered(
        model_version=LGBM.model_version,
        kind="lightgbm",
        feature_set=LGBM.feature_set,
        artifact_path=lightgbm_artifact.artifact_path(LGBM.model_version),
        status="shadow",
    )
    port.lightgbm_body = lightgbm_artifact.to_bytes(LGBM)
    return port


def test_a_shadow_that_reads_the_profile_waits_for_it() -> None:
    """**`prof_*` を読む shadow は、プロファイルを読めなかった周期に歩かない**（契約 33、W6-05）。

    NULL のまま歩くと、例外を出さずに確率だけがずれた予測ログが残り、実運用 Brier を汚す。
    """
    port = _lightgbm_shadow_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    assert _shadow_detail(port)["status"] == SHADOW_NO_PROFILE
    assert list(port.logs) == [_log_path(ARTIFACT.model_version)]


def test_the_same_shadow_walks_once_the_profile_is_read() -> None:
    from tests.test_model_artifact import ARTIFACT as LGBM

    port = put_profile(_lightgbm_shadow_port(), _yesterday())
    run_inference(port, "hellocycling", NOW)
    assert _shadow_detail(port)["status"] == "ok"
    assert list(port.logs) == [_log_path(ARTIFACT.model_version), _log_path(LGBM.model_version)]


def _next_cycle(port: FakePort, cycles: int) -> None:
    """`cycles` 周期あとの推論（観測も同じだけ進める。掴めるように）。"""
    step = timedelta(minutes=GRID_MINUTES * cycles)
    port.base = BASE + step
    run_inference(port, "hellocycling", NOW + step)


def test_the_second_cycle_fetches_no_artifact() -> None:
    """**2 周期目は成果物を取りに行かない**——active と shadow を版ごとに持つ（契約 31、所見 189）。

    1 つだけ持つキャッシュでは、互いを追い出して毎周期 2 つとも落とし直す。
    """
    port = shadow_port()
    run_inference(port, "hellocycling", NOW)
    assert sorted(port.model_downloads) == sorted(
        artifact_path(one) for one in (ARTIFACT.model_version, SHADOW_VERSION)
    )
    port.model_downloads.clear()
    _next_cycle(port, 1)
    assert port.model_downloads == []
    assert [status for _, status, _ in port.finished] == ["ok", "ok"]


def test_a_retired_shadow_leaves_the_cache() -> None:
    """**下ろした shadow はキャッシュから捨てる**（その周期に使う版だけを残す。W6-02）。"""
    port = shadow_port()
    run_inference(port, "hellocycling", NOW)
    row = port.shadow
    port.shadow = None
    _next_cycle(port, 1)
    port.shadow = row
    port.model_downloads.clear()
    _next_cycle(port, 2)
    assert port.model_downloads == [artifact_path(SHADOW_VERSION)], "捨てていれば取り直す"


def test_a_lookup_failure_keeps_the_warm_shadow() -> None:
    """**shadow の行を引けなかった周期は、キャッシュを触らない**（一時の不調で捨てない）。"""
    port = shadow_port()
    run_inference(port, "hellocycling", NOW)
    port.fail_shadow_lookup = True
    _next_cycle(port, 1)
    port.fail_shadow_lookup = False
    port.model_downloads.clear()
    _next_cycle(port, 2)
    assert port.model_downloads == []


def test_the_dry_run_does_not_walk_the_shadow() -> None:
    """**試し打ちは shadow を歩かない**（どこにも書かないのが試し打ち。W4-18）。"""
    port = shadow_port()
    port.candidate = Registered(
        model_version="baseline-candidate",
        kind="baseline",
        feature_set=ARTIFACT.feature_set,
        artifact_path=artifact_path("baseline-candidate"),
        status="candidate",
    )
    summary = run_inference(port, "hellocycling", NOW, "baseline-candidate")
    assert (summary.status, summary.shadow) == ("dry_run", None)
    assert port.logs == {}
    assert "shadow" not in to_detail(summary)


# ── 合成器（W6 の PR H、D-33、契約 33）─────────────────────────────
def composite_port(status: str = "active") -> FakePort:
    """合成器を登録した口。**B3 の部品は推論の検査と同じ版**（全セル B3 の周期と比べるため）。"""
    made = composite_fixture.build()
    path = composite.artifact_path(made.model_version)
    row = Registered(
        model_version=made.model_version,
        kind=registry.COMPOSITE_KIND,
        feature_set=made.feature_set,
        artifact_path=path,
        status=status,
    )
    port = FakePort(body=to_bytes(ARTIFACT), model_bodies={path: composite.to_bytes(made)})
    if status == "active":
        port.registered = row
    else:
        port.candidate = row
    return port


def _sent(port: FakePort) -> list[tuple[object, ...]]:
    """書いた予測（**版の名前を除く**）。配った値どうしを比べるため。"""
    return [
        (one["station_id"], one["p_bike_x1000"], one["p_dock_x1000"], one["confidence"])
        for one in port.written
    ]


def test_a_composite_serves_through_its_gates() -> None:
    """**合成器を active にすると、門のとおりに配る。** 記録に行き先と森を歩いた行が出る。"""
    port = put_profile(composite_port(), _yesterday())
    summary = run_inference(port, "hellocycling", NOW)
    assert (summary.status, summary.model_kind) == ("ok", registry.COMPOSITE_KIND)
    assert len(port.written) == len(STATIONS)
    recorded = port.details[0]
    assert recorded is not None
    assert recorded["composite"] == {"route": "gated", "forest_rows": {"bike": 2, "dock": 3}}
    assert recorded["profile_reason"] is None


def test_without_a_profile_a_composite_serves_b3_only() -> None:
    """**プロファイルを読めなかった周期は全セル B3**（契約 33）。止めず、行き先を記録に残す。

    配った確率は、**同じ B3 を active にしたときと 1 つも違わない**。
    """
    port = composite_port()
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.status == "ok"
    recorded = port.details[0]
    assert recorded is not None
    assert recorded["composite"] == {"route": "b3_only", "forest_rows": {"bike": 0, "dock": 0}}
    assert recorded["profile_reason"] == "missing"
    b3_port = ready_port()
    run_inference(b3_port, "hellocycling", NOW)
    assert _sent(port) == _sent(b3_port)


def test_a_b3_record_has_no_composite_field() -> None:
    """**B3 を配っているあいだは欄ごと出ない**（記録の形は PR H の前と同じ）。"""
    port = ready_port()
    run_inference(port, "hellocycling", NOW)
    recorded = port.details[0]
    assert recorded is not None and "composite" not in recorded


def test_a_composite_can_be_dry_run() -> None:
    """**試し打ち**（完了条件 2 の道）：candidate の合成器を名指しで回し、何も書かない。"""
    port = put_profile(composite_port(status="candidate"), _yesterday())
    summary = run_inference(port, "docomo-cycle", NOW, composite_fixture.VERSION)
    assert (summary.status, summary.n_predicted, port.written) == ("dry_run", len(STATIONS), [])
    assert summary.composite == {"route": "gated", "forest_rows": {"bike": 1, "dock": 0}}
    assert to_detail(summary)["composite"] == summary.composite


def test_a_composite_shadow_with_a_profile_walks_its_gates() -> None:
    """**shadow に置いた合成器は、active にしたときと同じ確率を出す**——門のとおりに森を歩く。

    W10 で初めて合成器を shadow に置く（新しい森と水平単位の門。D-33）。プロファイルの在る周期に、
    shadow の予測ログが「その合成器を active にした周期の配った確率」と一致することを留める。
    """
    port = put_profile(ready_port(), _yesterday())
    shadow = composite_port(status="candidate").candidate
    assert shadow is not None
    port.shadow = replace(shadow, status="shadow")
    port.model_bodies.update(composite_port().model_bodies)
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.shadow is not None and summary.shadow.status == "ok"
    as_active = put_profile(composite_port(), _yesterday())
    served = run_inference(as_active, "hellocycling", NOW)
    assert served.composite is not None and served.composite["route"] == "gated"
    shadow_bikes = _logged_bikes(port, shadow.model_version)
    assert shadow_bikes == {row["station_id"]: row["p_bike_x1000"] for row in as_active.written}


def test_a_composite_shadow_without_a_profile_walks_as_b3() -> None:
    """shadow の合成器も、**プロファイルの無い周期は全セル B3 で歩く**（止めない。契約 33）。"""
    port = ready_port()
    shadow = composite_port(status="candidate").candidate
    assert shadow is not None
    port.shadow = replace(shadow, status="shadow")
    port.model_bodies.update(composite_port().model_bodies)
    summary = run_inference(port, "hellocycling", NOW)
    assert summary.shadow is not None
    assert summary.shadow.status == "ok"
