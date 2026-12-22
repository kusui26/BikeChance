"""行に v5 の列を付ける（`features/added_columns.py`）。**ゴールデンと、学習と推論の一致。**

* **ゴールデン**：学習サンプルのゴールデンの行に付けた列が、`expected_v5.csv` と同じ
  （作り方を変えたら `python -m tests.gen_golden_v5` で作り直し、差分をレビューする）
* **学習の道と推論の道が同じ値**（計画の §16.4）：当てはめは日次の表を窓で足し直し
  （`jobs/profile_days.py`）、推論（E5）は版の表を読む（`profile.lookup`）。ポートの並びが
  違っても（推論は台帳の並び）、付く列はビット単位で同じでなければならない
"""

from datetime import date, timedelta
from typing import Final

import numpy as np
import pyarrow as pa
import pytest

from bikechance_ml.features import build, feature_sets, profile
from bikechance_ml.features.added_columns import AddedColumnsError, DayProfiles, attach
from bikechance_ml.features.long_profile import LONG_PROFILE_DAYS
from bikechance_ml.jobs import profile_days
from tests import features_fixture as fixture
from tests.daily_fixture import PORTS, daily_for, days_before
from tests.gen_golden_v5 import EXPECTED_V5, golden_rows, read_fixture_daily, to_csv

TABLE: Final[pa.Table] = build.build_day(fixture.build_inputs()).table
V5: Final[tuple[str, ...]] = feature_sets.FEATURE_SETS["v5"].families


def test_the_columns_match_the_golden_file() -> None:
    """**列の作り方を変えたら、ここが落ちる**（`python -m tests.gen_golden_v5` で作り直す）。"""
    assert to_csv(golden_rows()) == EXPECTED_V5.read_text(encoding="utf-8")


def test_the_golden_rows_are_not_trivial() -> None:
    """**空や欠けばかりでも通るテストにしない。** どの列にも値があり、流れが 0 でない行がある。"""
    made = golden_rows()
    assert made.num_rows == TABLE.num_rows > 20
    for name in feature_sets.columns_of(V5):
        values = np.asarray(made.column(name).to_numpy(zero_copy_only=False), dtype=np.float64)
        assert np.isfinite(values).any(), name
    rentals = np.asarray(made.column("fl_rent_h").to_numpy(zero_copy_only=False))
    assert (rentals > 0).any()


def _served(day: date, ports: tuple[tuple[str, str], ...]) -> DayProfiles:
    """**推論の道**：版の表（28 日・84 日）を本番の作り方で作り、台帳の並びで引く。"""
    edition = profile.source_day(day)

    def table_of(length: int) -> profile.Lookup:
        summed = profile.sum_dailies(daily_for(one) for one in days_before(day, length))
        return profile.lookup(profile.Edition(edition, summed), ports)

    return DayProfiles(
        ports=ports, short=table_of(profile.PROFILE_DAYS), long=table_of(LONG_PROFILE_DAYS)
    )


def test_fitting_and_serving_give_the_same_columns() -> None:
    """**学習（日次の窓の和）と推論（版の表）で、付く列がビット単位で同じ。**

    推論の並びは台帳の並び（ここでは逆順に、知らないポートを 1 つ足したもの）——並びが
    違っても、引くのはポートそのものなので同じ値になる。
    """
    ledger = (("hellocycling", "zz-new"), *reversed(PORTS))
    fitted = attach(
        TABLE,
        V5,
        next(profile_days.day_profiles(read_fixture_daily, (fixture.DAY,), V5)),
    )
    served = attach(TABLE, V5, _served(fixture.DAY, ledger))
    for name in feature_sets.columns_of(V5):
        np.testing.assert_array_equal(
            fitted.column(name).to_numpy(zero_copy_only=False),
            served.column(name).to_numpy(zero_copy_only=False),
            err_msg=name,
        )


def test_attach_appends_the_family_columns_in_order() -> None:
    """**元の列は変えず、族の列を `FAMILIES` の順に後ろに付ける**（族を逆に渡しても同じ順）。"""
    profiles = next(profile_days.day_profiles(read_fixture_daily, (fixture.DAY,), V5))
    made = attach(TABLE, ("lg", "fl"), profiles)
    assert made.column_names == [*TABLE.column_names, *feature_sets.columns_of(V5)]
    assert made.select(TABLE.column_names).equals(TABLE)
    assert all(made.schema.field(name).type == pa.float32() for name in feature_sets.columns_of(V5))
    only_long = attach(TABLE, ("lg",), profiles)
    assert only_long.column_names == [*TABLE.column_names, *feature_sets.LONG_COLUMNS]


def test_attach_refuses_columns_that_are_already_there() -> None:
    """**同じ名前の列があれば止める**（2 度付けると、どちらを読むかが決まらない）。"""
    profiles = next(profile_days.day_profiles(read_fixture_daily, (fixture.DAY,), V5))
    once = attach(TABLE, V5, profiles)
    with pytest.raises(AddedColumnsError):
        attach(once, ("fl",), profiles)


def test_a_family_needs_its_own_window() -> None:
    """**LG には 84 日の版が要る**（無ければ止める。欠けとして付けない）。"""
    profiles = next(profile_days.day_profiles(read_fixture_daily, (fixture.DAY,), ("fl",)))
    with pytest.raises(AddedColumnsError, match="84"):
        attach(TABLE, ("lg",), profiles)


def test_an_unknown_family_is_refused() -> None:
    profiles = next(profile_days.day_profiles(read_fixture_daily, (fixture.DAY,), ("fl",)))
    with pytest.raises((AddedColumnsError, feature_sets.UnknownFeatureSetError)):
        attach(TABLE, ("lw",), profiles)


def test_a_new_day_of_data_changes_tomorrows_columns_only() -> None:
    """**基準の日の日次は、その日の列を変えない**（前日まで）。翌日の列は変わる。"""
    day = fixture.DAY

    def without_today(one: date) -> bytes | None:
        return None if one >= day else read_fixture_daily(one)

    today = attach(TABLE, V5, next(profile_days.day_profiles(without_today, (day,), V5)))
    again = attach(TABLE, V5, next(profile_days.day_profiles(read_fixture_daily, (day,), V5)))
    assert today.equals(again)
    tomorrow = day + timedelta(days=1)
    later = attach(TABLE, V5, next(profile_days.day_profiles(read_fixture_daily, (tomorrow,), V5)))
    assert not later.equals(again)
