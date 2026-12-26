"""推論が v5 の森を歩く道（計画の §16.4・§18.2 の E5、開発プランの D-54）。

**主題は 3 つ。**

  * **v5 の列は、当てはめと同じ値になる**——推論が版の表の要る枠だけを読んで作った 14 列が、
    日次の表から作り直す当てはめの道（`jobs/profile_days.py`）とビット単位で同じ
  * **v5 の森を歩く周期だけ読む**——v4 の森だけの周期は、読む表も記録も今までと同じ。shadow だけが
    v5 のときは、足りない枠と 84 日の表を active を配ってから読み、**そこで何が起きても active の
    読み・値・記録は変わらない**
  * **作れなかった周期は、欠けのまま歩かない**——合成器は全セル B3、森だけの版は配らない（契約 33）

いまの形（v4）の予測が変わらないことは `test_serving_golden.py` が見る。
"""

import io
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Final

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from bikechance_ml.baselines.artifact import to_bytes
from bikechance_ml.eval.dataset import BUCKET_LABELS, TARGETS
from bikechance_ml.features import added_columns, feature_sets, flow_ahead, profile
from bikechance_ml.features.calendar import DOW_TYPE_ORDER
from bikechance_ml.features.constants import GRID_MINUTES, GRID_POINTS_PER_DAY, HORIZONS_MIN
from bikechance_ml.features.grid import JST, profile_path
from bikechance_ml.features.long_profile import LONG_PROFILE_DAYS
from bikechance_ml.io.range_file import Piece
from bikechance_ml.jobs import dry_run, profile_days, serving_columns
from bikechance_ml.jobs.build_profiles import profile_bytes
from bikechance_ml.jobs.infer import (
    SHADOW_NO_ADDED,
    Features,
    forget_references,
    read_features,
    run_inference,
    to_detail,
    to_x1000,
    with_added,
)
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models import composite, registry
from bikechance_ml.models.registry import Registered
from tests import composite_fixture, test_infer
from tests import infer_fixture as serving
from tests.daily_fixture import daily_for, days_before
from tests.test_infer import AT, NOW, FakePort, put_profile
from tests.test_v5_paths import FOREST_V5

V5: Final[tuple[str, ...]] = feature_sets.FEATURE_SETS["v5"].families
FAMILY_COLUMNS: Final[tuple[str, ...]] = feature_sets.columns_of(V5)
SYSTEM: Final[str] = "hellocycling"

PORTS: Final[tuple[tuple[str, str], ...]] = tuple(
    (system, station) for system in serving.SYSTEMS for station in test_infer.STATION_IDS
)
YESTERDAY: Final[date] = AT.astimezone(JST).date() - timedelta(days=1)

V5_VERSION: Final[str] = "composite-v1-v5test-20260908"


@pytest.fixture(autouse=True)
def _clean_cache() -> Iterator[None]:
    """成果物と参照のキャッシュを、検査ごとに捨てる（`tests/test_infer.py` と同じ）。"""
    registry.forget()
    forget_references()
    yield
    registry.forget()
    forget_references()


# ── 仕込み ────────────────────────────────────────────────────
def _long_table() -> pa.Table:
    """84 日の表。**28 日の表と値が違う**（取り違えたら確率が変わる）。"""
    rows = [
        {**row, "n_days": row["n_days"] + 20, "n": row["n"] + 60, "n_bike_ok": row["n_bike_ok"] + 9}
        for row in test_infer.PROFILE_TABLE.to_pylist()
    ]
    return pa.Table.from_pylist(rows, schema=profile.PROFILE_SCHEMA)


LONG_BODY: Final[bytes] = profile_bytes(_long_table())


@dataclass
class V5Port(FakePort):
    """**表を取りに来たことも、書いた順に残す**口（`events` の `short`・`long`）。"""

    #: active の予測ログを置いた後の、28 日の表の読みを落とす例外（shadow のぶんの読みだけに当たる）
    broken_after_serving: Exception | None = None
    #: 1 つめの予測ログを置いた後に現れる版（朝の回が、周期の途中で前日の版を置いた形）
    arriving: dict[str, bytes] = field(default_factory=dict)

    def upload_forecast_log(self, path: str, body: bytes) -> None:
        super().upload_forecast_log(path, body)
        self.profiles.update(self.arriving)

    def download_range(self, bucket: str, path: str, byte_range: str) -> Piece | None:
        name = "long" if path.endswith(f"/{profile.LONG_NAME}.parquet") else "short"
        self.events.append(name)
        if name == "short" and self.broken_after_serving is not None and "log" in self.events:
            raise self.broken_after_serving
        return super().download_range(bucket, path, byte_range)


def _v5_composite(version: str = V5_VERSION) -> composite.CompositeArtifact:
    """v5 の森の合成器。**B3 に残すセルのほかは、全セルを森に回す。**"""
    body = lightgbm_artifact.to_bytes(FOREST_V5)
    kept = {key for key, _ in composite_fixture.B3_CELLS}
    cells = [
        (system, target.name, h_min, bucket)
        for system in sorted(serving.SYSTEMS)
        for target in TARGETS
        for h_min in HORIZONS_MIN
        for bucket in BUCKET_LABELS
    ]
    gates = composite_fixture.gates_body(
        body, FOREST_V5.model_version, [one for one in cells if one not in kept]
    )
    return composite.assemble(
        composite_fixture.parts(lightgbm=body, gates=gates),
        model_version=version,
        created_at=composite_fixture.CREATED_AT,
    )


def _row(model_version: str, kind: str, feature_set: str, path: str, status: str) -> Registered:
    return Registered(model_version, kind, feature_set, path, status)


def _put_composite(port: V5Port, made: composite.CompositeArtifact, status: str) -> Registered:
    """合成器の成果物を置き、登録簿の行を作る。"""
    path = composite.artifact_path(made.model_version)
    port.model_bodies[path] = composite.to_bytes(made)
    return _row(made.model_version, registry.COMPOSITE_KIND, made.feature_set, path, status)


def _world(
    *, active: str = "b3", shadow: str | None = None, long: date | None = YESTERDAY
) -> V5Port:
    """active・shadow を選んだ口（`b3`・`v4`・`v5`。どちらの表も前日の版が在る）。"""
    port = V5Port(body=to_bytes(test_infer.ARTIFACT))
    put_profile(port, YESTERDAY)
    if long is not None:
        port.profiles[profile_path(long, profile.LONG_NAME)] = LONG_BODY
    made = {"v4": composite_fixture.build(), "v5": _v5_composite()}
    if active != "b3":
        port.registered = _put_composite(port, made[active], "active")
    if shadow == "b3":
        port.shadow = test_infer._shadow_row()
        port.model_bodies[port.shadow.artifact_path] = to_bytes(test_infer.SHADOW_ARTIFACT)
    elif shadow is not None:
        port.shadow = _put_composite(port, made[shadow], "shadow")
    return port


def _cycle(port: V5Port, system_id: str = SYSTEM) -> Mapping[str, object]:
    """1 周期を回し、記録（`inference_log.detail`）を返す。"""
    summary = run_inference(port, system_id, NOW)
    assert summary.status == "ok", summary.error
    recorded = port.details[-1]
    assert recorded is not None
    return recorded


def _sent(port: FakePort) -> list[tuple[object, ...]]:
    return test_infer._sent(port)


def _log_of(port: FakePort, model_version: str) -> pa.Table:
    return pq.read_table(pa.BufferReader(port.logs[test_infer._log_path(model_version)]))


def _logged(port: FakePort, model_version: str) -> list[tuple[object, ...]]:
    kept = ("station_id", "p_bike_x1000", "p_dock_x1000", "confidence")
    return [tuple(row[name] for name in kept) for row in _log_of(port, model_version).to_pylist()]


def _mapping(value: object) -> Mapping[str, object]:
    assert isinstance(value, dict)
    return value


# ── 引くセル ──────────────────────────────────────────────────
def _minutes() -> list[int]:
    return [step * GRID_MINUTES for step in range(GRID_POINTS_PER_DAY)]


def _at(day: date, minute: int) -> datetime:
    start = datetime(day.year, day.month, day.day, tzinfo=JST)
    return (start + timedelta(minutes=minute)).astimezone(UTC)


#: 金曜日。**21:00 から先は、翌日（土曜）の枠に入る。**
FRIDAY: Final[date] = date(2026, 9, 11)


def test_the_flow_cells_run_from_now_to_the_farthest_target() -> None:
    """**いまの枠から、180 分先の枠まで 13 枠つづく**（日をまたいだら翌日の曜日種別の 0 から）。"""
    for minute in _minutes():
        cells = flow_ahead.flow_cells(_at(FRIDAY, minute), frozenset())
        first = minute // profile.SLOT_MINUTES
        expected = [
            ("weekday" if slot < profile.SLOTS_PER_DAY else "sat", slot % profile.SLOTS_PER_DAY)
            for slot in range(first, first + 13)
        ]
        assert list(cells) == sorted(expected), minute


def test_the_target_cells_are_among_the_flow_cells() -> None:
    """**`prof_*` の枠は、FL の枠の中に入っている**——FL を足しても `prof_*` の読みは欠けない。"""
    holiday = frozenset({FRIDAY + timedelta(days=1)})
    for minute in _minutes():
        for holidays in (frozenset(), holiday):
            at = _at(FRIDAY, minute)
            assert set(profile.serving_cells(at, holidays)) <= set(
                flow_ahead.flow_cells(at, holidays)
            )


def test_only_the_flow_family_reads_more_of_the_short_table() -> None:
    """**28 日の表の読む枠が増えるのは FL だけ**（7〜8 → 13）。足す族が無ければ今までと同じ。"""
    needed = profile.serving_cells(AT, frozenset())
    assert added_columns.short_cells((), AT, frozenset()) == needed
    assert added_columns.short_cells(("lg",), AT, frozenset()) == needed
    assert len(added_columns.short_cells(("fl",), AT, frozenset())) == 13
    assert len(added_columns.short_cells(V5, AT, frozenset())) == 13


# ── 当てはめと同じ値 ──────────────────────────────────────────
def _daily(day: date) -> bytes:
    buffer = io.BytesIO()
    pq.write_table(daily_for(day, PORTS), buffer)
    return buffer.getvalue()


def _fitted_world(at: datetime, holidays: tuple[date, ...]) -> V5Port:
    """作り物の日次から、**本番の作り方で** 28 日と 84 日の表を作って置いた口。"""
    day = at.astimezone(JST).date()
    port = V5Port(body=to_bytes(test_infer.ARTIFACT), holidays=holidays)
    windows = {profile.PROFILE_NAME: profile.PROFILE_DAYS, profile.LONG_NAME: LONG_PROFILE_DAYS}
    for name, length in windows.items():
        summed = profile.sum_dailies(daily_for(one, PORTS) for one in days_before(day, length))
        port.profiles[profile_path(day - timedelta(days=1), name)] = profile_bytes(summed)
    return port


def _served(
    port: V5Port,
    system_id: str,
    at: datetime,
    holidays: tuple[date, ...],
    read_for: tuple[str, ...] = V5,
) -> Features:
    """推論の道：要る枠だけを読み、表に列を足す。`read_for` は先の読みの族（配る版で決まる）。"""
    features = read_features(port, system_id, at, frozenset(holidays), read_for)
    return with_added(port, features, lightgbm_artifact.to_predictor(FOREST_V5))


def _values(table: pa.Table, name: str) -> np.ndarray[tuple[int], np.dtype[np.float32]]:
    return np.asarray(table.column(name).to_numpy(zero_copy_only=False), dtype=np.float32)


@pytest.mark.parametrize("system_id", serving.SYSTEMS)
@pytest.mark.parametrize(("at", "holidays"), test_infer.PARITY_TIMES)
def test_the_served_columns_are_the_fitted_columns(
    at: datetime, holidays: tuple[date, ...], system_id: str
) -> None:
    """**推論で足した 14 列が、当てはめの道とビット単位で同じ**（昼・日またぎ・23:55・祝日の前夜）。

    当てはめは日次の表を窓で足し直し（`profile_days`）、推論は版の表の要る枠だけを Range で読む。
    """
    features = _served(_fitted_world(at, holidays), system_id, at, holidays)
    assert features.added is not None and features.added.table is not None
    day = at.astimezone(JST).date()
    fitted = added_columns.attach(
        features.ready.table, V5, next(profile_days.day_profiles(_daily, (day,), V5))
    )
    made = features.added.table
    assert made.column_names == [*features.ready.table.column_names, *FAMILY_COLUMNS]
    assert made.select(features.ready.table.column_names).equals(features.ready.table)
    for name in FAMILY_COLUMNS:
        assert _values(made, name).tobytes() == _values(fitted, name).tobytes(), name
        assert np.isfinite(_values(made, name)).any(), f"{name} が欠けばかり（仕込みの誤り）"


ALL_CELLS: Final[tuple[tuple[str, int], ...]] = tuple(
    (kind, slot) for kind in DOW_TYPE_ORDER for slot in range(profile.SLOTS_PER_DAY)
)


@pytest.mark.parametrize(("at", "holidays"), test_infer.PARITY_TIMES)
def test_reading_only_the_needed_cells_gives_the_same_columns(
    at: datetime, holidays: tuple[date, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """**要る枠だけを読んでも、全部を読んだときと同じ列になる**（1 つでも漏れれば違う）。"""
    partial = _served(_fitted_world(at, holidays), SYSTEM, at, holidays)
    monkeypatch.setattr(profile, "serving_cells", lambda at, holidays: ALL_CELLS)
    full = _served(_fitted_world(at, holidays), SYSTEM, at, holidays)
    assert partial.added is not None and partial.added.table is not None
    assert full.added is not None and full.added.table is not None
    assert full.added.table.equals(partial.added.table)
    assert full.profile.bytes_read > partial.profile.bytes_read


@pytest.mark.parametrize("system_id", serving.SYSTEMS)
@pytest.mark.parametrize(("at", "holidays"), test_infer.PARITY_TIMES)
def test_the_rest_read_later_gives_the_same_columns(
    at: datetime, holidays: tuple[date, ...], system_id: str
) -> None:
    """**到着の枠だけを先に読み、残りを後で読み足しても同じ列**（shadow だけが v5 の周期の形）。"""
    port = _fitted_world(at, holidays)
    later = _served(port, system_id, at, holidays, read_for=())
    at_once = _served(_fitted_world(at, holidays), system_id, at, holidays)
    assert later.added is not None and later.added.table is not None
    assert at_once.added is not None and at_once.added.table is not None
    assert later.added.table.equals(at_once.added.table)
    assert later.added.reads.flow is not None, "足りない枠を読み足した"
    assert at_once.added.reads.flow is None, "先に足りる枠を読んでいれば、読み足さない"


def test_a_missing_flow_cell_would_change_the_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    """**上の検査が空振りしていない**：流れの途中の枠を 1 つ抜くと、列が変わる。"""
    full = _served(_fitted_world(AT, ()), SYSTEM, AT, ())
    cells = flow_ahead.flow_cells(AT, frozenset())
    middle = _flow_only_cell()
    monkeypatch.setattr(
        added_columns, "flow_cells", lambda at, holidays: [one for one in cells if one != middle]
    )
    short = _served(_fitted_world(AT, ()), SYSTEM, AT, ())
    assert full.ready.table.equals(short.ready.table), "prof_* は変わらない"
    assert full.added is not None and full.added.table is not None
    assert short.added is not None and not full.added.table.equals(short.added.table)


# ── v5 の森がいない周期は、今までと同じ ───────────────────────
def test_without_a_v5_forest_nothing_new_is_read_or_recorded() -> None:
    """**v4 の森だけの周期**：84 日の表を見に行かず、28 日の表も到着の枠だけ。欄も増えない。"""
    port = _world(active="v4", shadow="b3")
    recorded = _cycle(port)
    assert {path for path, _ in port.ranges} == {profile_path(YESTERDAY, profile.PROFILE_NAME)}
    plain = put_profile(V5Port(), YESTERDAY)
    read_features(plain, SYSTEM, AT, frozenset())
    assert port.ranges == plain.ranges, "足す族の無い読み方と、頼む範囲が 1 つも違わない"
    assert "added" not in recorded
    assert (recorded["feature_set"], recorded["model_feature_set"]) == ("v4", "v4")
    assert set(_mapping(recorded["shadow"])) == {
        "model_version",
        "status",
        "forecast_log",
        "model_load_ms",
        "predict_ms",
    }


# ── shadow が v5（12/30 からの形）─────────────────────────────
#: 周期ごとに変わる記録（所要・メモリ）と shadow の欄。**ほかは shadow がいても変わらない。**
VARYING: Final[tuple[str, ...]] = ("_ms", "_mb", "shadow", "reference_cache")


def _steady(recorded: Mapping[str, object]) -> dict[str, object]:
    return {
        name: value
        for name, value in recorded.items()
        if not any(name.endswith(one) or name == one for one in VARYING)
    }


def _untouched(port: V5Port) -> Mapping[str, object]:
    """**active（v4）の周期が、shadow のいない周期と 1 つも違わない**ことを確かめる。

    見るのは、読んだ範囲・配った行・閉じ方・予測ログのバイト列・記録（所要とメモリのほか）。
    返すのは shadow の記録。
    """
    alone = _world(active="v4")
    alone.profiles = dict(port.profiles)
    before, after = _cycle(alone), _cycle(port)
    assert port.ranges[: len(alone.ranges)] == alone.ranges
    assert port.written == alone.written
    assert port.finished == alone.finished
    active_log = test_infer._log_path(composite_fixture.VERSION)
    assert port.logs[active_log] == alone.logs[active_log]
    assert _steady(after) == _steady(before)
    return _mapping(after["shadow"])


def test_a_v5_shadow_leaves_the_active_as_it_is() -> None:
    """**active（v4）の読み・配った行・予測ログ・記録は、v5 の shadow がいてもいなくても同じ。**"""
    shadow = _untouched(_world(active="v4", shadow="v5"))
    assert (shadow["status"], shadow["forecast_log"]) == ("ok", "ok")
    added = _mapping(shadow["added"])
    assert (added["families"], added["reason"]) == (["fl", "lg"], None)
    for name in ("flow_profile", "long_profile"):
        assert (added[f"{name}_date"], added[f"{name}_reason"]) == (YESTERDAY.isoformat(), None)
        fetched = added[f"{name}_bytes"]
        assert isinstance(fetched, int) and fetched > 0


def test_what_only_the_shadow_reads_comes_after_the_active_is_served() -> None:
    """**shadow だけが読む表と枠は、active を配って予測ログを置いてから読む**（契約 34）。"""
    alone, port = _world(active="v4"), _world(active="v4", shadow="v5")
    _cycle(alone)
    _cycle(port)
    first_log = port.events.index("log")
    assert port.events[: first_log + 1] == alone.events
    assert port.events[-1] == "log", "最後が shadow の予測ログ"
    later = port.events[first_log + 1 : -1]
    assert set(later) == {"short", "long"}
    assert later == sorted(later, reverse=True), "28 日の表の残り → 84 日の表"


def _flow_only_cell() -> tuple[str, int]:
    """FL だけが引く枠（`prof_*` が引かない、途中の枠）。"""
    needed = profile.serving_cells(AT, frozenset())
    return next(one for one in flow_ahead.flow_cells(AT, frozenset())[1:] if one not in needed)


def _doubled(table: pa.Table, cell: tuple[str, int]) -> bytes:
    """1 つの枠に、同じセルを 2 行入れた版（`CorruptProfileError` で止まる形）。"""
    rows = [row for row in table.to_pylist() if (row["dow_type"], row["slot15"]) == cell]
    extra = pa.Table.from_pylist(rows[:1], schema=profile.PROFILE_SCHEMA)
    keys = [(one, "ascending") for one in profile.PROFILE_ORDER]
    return profile_bytes(pa.concat_tables([table, extra]).sort_by(keys))


def _b3_values() -> list[tuple[object, ...]]:
    """同じ B3 を配った周期の値。"""
    port = _world()
    _cycle(port)
    return _sent(port)


def test_a_broken_slot_that_only_v5_reads_does_not_reach_the_active() -> None:
    """**FL だけが引く枠が壊れていても、v4 の active はプロファイルを失わない**（契約 34）。

    読みを 1 つに束ねると、shadow のぶんの行群の不具合で active まで全セル B3 に落ちる。
    """
    port = _world(active="v4", shadow="v5")
    path = profile_path(YESTERDAY, profile.PROFILE_NAME)
    port.profiles[path] = _doubled(test_infer.PROFILE_TABLE, _flow_only_cell())
    shadow = _untouched(port)
    assert _mapping(port.details[-1])["profile_reason"] is None
    added = _mapping(shadow["added"])
    assert (added["reason"], added["flow_profile_reason"]) == (
        serving_columns.NO_FLOW_PROFILE,
        "failed:CorruptProfileError",
    )
    assert _logged(port, V5_VERSION) == _b3_values(), "shadow の合成器は全セル B3 で歩く"


def test_a_storage_failure_after_serving_stays_in_the_shadow() -> None:
    """**active を配った後の読みが落ちても、active の結果は変わらない。**"""
    port = _world(active="v4", shadow="v5")
    port.broken_after_serving = TimeoutError("28 日の表の読み足し")
    added = _mapping(_untouched(port)["added"])
    assert (added["reason"], added["flow_profile_reason"]) == (
        serving_columns.NO_FLOW_PROFILE,
        "failed:TimeoutError",
    )
    assert "long" not in port.events, "残りを読めなければ、84 日の表は見に行かない"


def test_the_rest_comes_from_the_edition_the_cycle_already_read() -> None:
    """**読み足すのは、先に読んだのと同じ日の版。** 周期の途中で前日の版が置かれても混ぜない。"""
    older = YESTERDAY - timedelta(days=1)
    port = _world(active="v4", shadow="v5", long=older)
    path = profile_path(YESTERDAY, profile.PROFILE_NAME)
    put_profile(port, older)
    port.arriving = {path: port.profiles.pop(path)}
    recorded = _cycle(port)
    assert recorded["profile_date"] == older.isoformat()
    added = _mapping(_mapping(recorded["shadow"])["added"])
    assert (added["flow_profile_date"], added["reason"]) == (older.isoformat(), None)
    assert path in port.profiles, "周期の途中で前日の版が現れた（仕込みの確かめ）"


@pytest.mark.parametrize("feature_set", ["v5", "v5-fl", "v9", ""])
@pytest.mark.parametrize("kind", [registry.COMPOSITE_KIND, registry.LIGHTGBM_KIND, "someday"])
def test_a_shadow_row_that_cannot_be_served_changes_nothing(kind: str, feature_set: str) -> None:
    """**開けない・配れない shadow の行がいても、active の読みは広がらない**（行の版は見ない）。"""
    port = _world(active="v4")
    port.shadow = _row("composite-v1-nothing", kind, feature_set, "composite/none.gz", "shadow")
    shadow = _untouched(port)
    assert str(shadow["status"]).startswith("failed:")
    assert "added" not in shadow


@pytest.mark.parametrize("system_id", serving.SYSTEMS)
def test_a_v5_shadow_predicts_as_it_would_if_it_were_active(system_id: str) -> None:
    """**shadow の予測ログは、同じ合成器を active にした周期が配る値と同じ**（v4 とは違う値）。"""
    port, as_active = _world(active="v4", shadow="v5"), _world(active="v5")
    _cycle(port, system_id)
    _cycle(as_active, system_id)
    log = next(body for path, body in port.logs.items() if V5_VERSION in path)
    kept = ("station_id", "p_bike_x1000", "p_dock_x1000", "confidence")
    rows = pq.read_table(pa.BufferReader(log)).to_pylist()
    assert [tuple(row[name] for name in kept) for row in rows] == _sent(as_active)
    assert _sent(as_active) != _sent(port), "仕込みの確率が同じ（取り違えても分からない）"


def test_the_v4_shadow_of_a_v5_active_reads_the_v4_table() -> None:
    """**逆の shadow（1/4 からの形）**：v5 を配り、v4 は今までの表で歩く（v4 を配った値と同じ）。"""
    port, v4 = _world(active="v5", shadow="v4"), _world(active="v4")
    recorded = _cycle(port)
    _cycle(v4)
    assert _logged(port, composite_fixture.VERSION) == _sent(v4)
    assert "added" in recorded, "列は active のために足した"
    assert "added" not in _mapping(recorded["shadow"])
    metadata = _log_of(port, composite_fixture.VERSION).schema.metadata
    assert metadata[b"feature_set"] == b"v4", "shadow の行は v4 の表で歩いた"


def test_two_v5_versions_share_the_columns() -> None:
    """**active も shadow も v5 なら、列は 1 度だけ作る**（84 日の表も 1 度だけ読む）。"""
    alone, port = _world(active="v5"), _world(active="v5")
    port.shadow = _put_composite(port, _v5_composite("composite-v1-v5other-20260908"), "shadow")
    _cycle(alone)
    recorded = _cycle(port)
    assert port.events.count("long") == alone.events.count("long") > 0
    assert _mapping(recorded["shadow"])["status"] == "ok"
    assert "added" not in _mapping(recorded["shadow"])
    assert _logged(port, "composite-v1-v5other-20260908") == _sent(port)


# ── active が v5（1/4 からの形）──────────────────────────────
def test_a_v5_composite_serves_its_forest_on_the_added_columns() -> None:
    """**v5 の森を配る**：門のとおりに歩き、記録と予測ログの版が v5 になる。値は森そのもの。"""
    port = _world(active="v5")
    recorded = _cycle(port)
    assert _mapping(recorded["composite"])["route"] == "gated"
    assert (recorded["feature_set"], recorded["model_feature_set"]) == ("v5", "v5")
    added = _mapping(recorded["added"])
    assert added["reason"] is None
    assert "flow_profile_bytes" not in added, "FL の枠は先の 1 度で読む（読み足しは無い）"
    assert _log_of(port, V5_VERSION).schema.metadata[b"feature_set"] == b"v5"
    features = read_features(_world(), SYSTEM, AT, frozenset(), V5)
    made = with_added(_world(), features, composite.to_predictor(_v5_composite()))
    assert made.added is not None and made.added.table is not None
    direct = composite.to_predictor(_v5_composite()).predict(SYSTEM, AT, made.added.table)
    expected = to_x1000(direct.probability["bike"]).reshape(-1, len(HORIZONS_MIN))
    assert [row["p_bike_x1000"] for row in port.written] == expected.tolist()


def test_the_morning_hole_reads_the_older_long_table() -> None:
    """**84 日の表だけまだ無い朝は、84 日だけ 1 つ古い版**（28 日とは別々に下がる。契約 32）。"""
    older = YESTERDAY - timedelta(days=1)
    recorded = _cycle(_world(active="v5", long=older))
    assert recorded["profile_date"] == YESTERDAY.isoformat()
    added = _mapping(recorded["added"])
    assert (added["long_profile_date"], added["reason"]) == (older.isoformat(), None)
    assert _mapping(recorded["composite"])["route"] == "gated"


def _b3_only(port: V5Port) -> Mapping[str, object]:
    """全セル B3 で配ったことを確かめ、足した列の記録を返す。"""
    recorded = _cycle(port)
    assert _mapping(recorded["composite"]) == {
        "route": "b3_only",
        "forest_rows": {"bike": 0, "dock": 0},
    }
    assert recorded["feature_set"] == "v4", "配った行は、足した列を読んでいない"
    assert _sent(port) == _b3_values(), "同じ B3 を active にしたときと同じ値"
    return _mapping(recorded["added"])


def test_without_the_long_table_a_v5_composite_serves_b3_only() -> None:
    """**84 日の表が 2 日とも無ければ、全セル B3**（欠けのまま森を歩かない。理由は記録に残る）。"""
    added = _b3_only(_world(active="v5", long=None))
    assert (added["reason"], added["long_profile_reason"]) == ("no_long_profile", "missing")
    assert added["long_profile_date"] is None


def test_a_broken_long_table_is_not_read_as_empty() -> None:
    """**壊れた 84 日の表も、欠けとして歩かない。** 1 つ古い版にも下がらない（28 日の表と同じ）。"""
    port = _world(active="v5")
    needed = profile.serving_cells(AT, frozenset())[0]
    port.profiles[profile_path(YESTERDAY, profile.LONG_NAME)] = _doubled(_long_table(), needed)
    port.profiles[profile_path(YESTERDAY - timedelta(days=1), profile.LONG_NAME)] = LONG_BODY
    added = _b3_only(port)
    assert added["reason"] == "no_long_profile"
    assert added["long_profile_reason"] == "failed:CorruptProfileError"


@pytest.mark.parametrize(
    "kept",
    [
        pc.equal(_long_table().column("dow_type"), "sat"),
        pc.equal(_long_table().column("system_id"), "docomo-cycle"),
        pc.equal(_long_table().column("system_id"), "nowhere"),
    ],
    ids=["other-day-type", "other-system", "empty"],
)
def test_a_long_table_without_the_needed_cells_is_as_good_as_none(kept: pa.ChunkedArray) -> None:
    """**開けても、引くセルがどのポートにも無い 84 日の表では歩かない**（列がすべて欠けになる）。"""
    port = _world(active="v5")
    port.profiles[profile_path(YESTERDAY, profile.LONG_NAME)] = profile_bytes(
        _long_table().filter(kept)
    )
    added = _b3_only(port)
    assert (added["reason"], added["long_profile_reason"]) == ("failed:HollowProfileError", None)


def test_without_the_short_table_the_long_one_is_not_read() -> None:
    """**28 日の表が無ければ、84 日の表は見に行かない**（森は `prof_*` も読むので、歩けない）。"""
    port = _world(active="v5")
    port.profiles.pop(profile_path(YESTERDAY, profile.PROFILE_NAME))
    added = _b3_only(port)
    assert (added["reason"], added["long_profile_reason"]) == ("no_profile", None)
    assert "long" not in port.events


def test_a_failure_while_adding_is_recorded_not_fatal(monkeypatch: pytest.MonkeyPatch) -> None:
    """**列を作る途中の知らない失敗でも配る**（全セル B3。種類は記録に残る）。"""

    def broken(*_: object) -> pa.Table:
        raise ValueError("列づくりの不具合")

    monkeypatch.setattr(serving_columns, "attach", broken)
    assert _b3_only(_world(active="v5"))["reason"] == "failed:ValueError"


def test_a_v5_composite_shadow_without_the_long_table_walks_as_b3() -> None:
    """**shadow の合成器も、作れなかった周期は全セル B3 で歩く**（配ったときと同じ形。契約 33）。"""
    port = _world(active="v4", shadow="v5", long=None)
    shadow = _untouched(port)
    assert shadow["status"] == "ok"
    assert _mapping(shadow["added"])["reason"] == "no_long_profile"
    assert _logged(port, V5_VERSION) == _b3_values()


# ── 森だけの版（合成器でない）────────────────────────────────
def _single(port: V5Port, status: str) -> Registered:
    path = lightgbm_artifact.artifact_path(FOREST_V5.model_version)
    port.model_bodies[path] = lightgbm_artifact.to_bytes(FOREST_V5)
    return _row(FOREST_V5.model_version, registry.LIGHTGBM_KIND, "v5", path, status)


@pytest.mark.parametrize(
    ("long", "status", "error"), [(YESTERDAY, "ok", None), (None, "failed", "ProfileRequiredError")]
)
def test_a_v5_forest_alone_is_not_served_without_its_columns(
    long: date | None, status: str, error: str | None
) -> None:
    """**森だけの v5 は、列を作れなかった周期に配らない**（`prof_*` と同じ決まり。W6-05）。"""
    port = _world(long=long)
    port.registered = _single(port, "active")
    summary = run_inference(port, SYSTEM, NOW)
    assert (summary.status, summary.error) == (status, error)
    assert bool(port.written) is (status == "ok")


def test_a_v5_forest_shadow_waits_for_its_columns() -> None:
    """**森だけの v5 の shadow は、列を作れなかった周期に歩かない**（予測ログを汚さない）。"""
    port = _world(long=None)
    port.shadow = _single(port, "shadow")
    recorded = _cycle(port)
    shadow = _mapping(recorded["shadow"])
    assert shadow["status"] == SHADOW_NO_ADDED
    assert _mapping(shadow["added"])["long_profile_reason"] == "missing"
    assert list(port.logs) == [test_infer._log_path(test_infer.ARTIFACT.model_version)]


# ── 試し打ち（12/29 の形）────────────────────────────────────
def _answers(port: V5Port, candidate: Registered) -> Sequence[dry_run.DryRun]:
    """試し打ちの応答を、`jobs/dry_run.py` の要約の形にする。"""
    port.candidate = candidate
    summary = run_inference(port, SYSTEM, NOW, candidate.model_version)
    body = to_detail(replace(summary, rss_mb=900))
    return [dry_run.DryRun(SYSTEM, 1, NOW, dry_run.HTTP_OK, dry_run._summary_of(body))]


def test_a_v5_candidate_can_be_dry_run() -> None:
    """**候補の v5 を名指しで回せる**（何も書かない）。森を歩き、列の記録が応答に出る。"""
    port = _world(active="v4")
    results = _answers(port, _put_composite(port, _v5_composite(), "candidate"))
    summary = results[0].summary
    assert port.written == [] and port.logs == {}
    assert _mapping(summary["composite"])["route"] == "gated"
    assert _mapping(summary["added"])["reason"] is None
    assert dry_run.problems_of(results, V5_VERSION) == []


def test_a_dry_run_that_did_not_walk_the_forest_fails() -> None:
    """**森を歩けなかった試し打ちは不合格**——全セル B3 の応答は、数もメモリも合格に見える。"""
    port = _world(active="v4", long=None)
    results = _answers(port, _put_composite(port, _v5_composite(), "candidate"))
    assert _mapping(results[0].summary["composite"])["route"] == "b3_only"
    problems = dry_run.problems_of(results, V5_VERSION)
    assert len(problems) == 1 and "no_long_profile" in problems[0]
