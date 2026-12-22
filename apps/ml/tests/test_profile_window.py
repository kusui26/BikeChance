"""日次の表を窓で足す（`features/profile_window.py`）。**本番の版の表と同じ値になること。**

突き合わせる相手は本番の作り方そのもの：`profile.sum_dailies`（鍵で束ねて足す）→
`profile.lookup`（版の表から引く形）。密な配列で足しても、**キー・日数・値がビット単位で同じ**
でなければ、学習と推論で同じ名前の列が別の値になる（計画の §16.4 のゴールデン）。

実データでは、手元の写しの 11-19・12-03・12-05・12-10 の版で同じことを確かめた（E2）。
"""

from datetime import date, timedelta
from typing import Final

import numpy as np
import pyarrow as pa
import pytest

from bikechance_ml.features import profile, profile_window
from tests.daily_fixture import PORTS, daily_for

#: 窓の日（土日をまたぐ 6 日）。
DAYS: Final[tuple[date, ...]] = tuple(date(2026, 9, 9) + timedelta(days=n) for n in range(6))


def summed(days: tuple[date, ...]) -> profile_window.WindowSums:
    sums = profile_window.empty_sums(PORTS)
    for day in days:
        profile_window.add(sums, profile_window.daily_cells(daily_for(day), PORTS), +1)
    return sums


def folded(days: tuple[date, ...], ports: tuple[tuple[str, str], ...] = PORTS) -> profile.Lookup:
    """**本番の作り方**：鍵で束ねて足した版の表から、引く形を作る。"""
    edition = profile.Edition(days[-1], profile.sum_dailies(daily_for(day) for day in days))
    return profile.lookup(edition, ports)


def assert_same(got: profile.Lookup, expected: profile.Lookup) -> None:
    np.testing.assert_array_equal(got.keys, expected.keys)
    np.testing.assert_array_equal(got.n_days, expected.n_days)
    assert set(got.values) == set(expected.values)
    for name, values in expected.values.items():
        assert got.values[name].dtype == values.dtype, name
        np.testing.assert_array_equal(got.values[name], values, err_msg=name)


def test_the_window_sums_equal_the_production_table() -> None:
    """**密な配列で足しても、本番の版の表と同じ**（キー・日数・値がビット単位で）。"""
    assert_same(profile_window.lookup_of(DAYS[-1], summed(DAYS)), folded(DAYS))


def test_rolling_equals_summing_again() -> None:
    """**足して引くだけで進めても、足し直したのと同じ**（`profile.roll` と同じ考え）。"""
    rolling = summed(DAYS[:-1])
    profile_window.add(rolling, profile_window.daily_cells(daily_for(DAYS[-1]), PORTS), +1)
    profile_window.add(rolling, profile_window.daily_cells(daily_for(DAYS[0]), PORTS), -1)
    again = summed(DAYS[1:])
    for name, values in again.summed.items():
        np.testing.assert_array_equal(rolling.summed[name], values, err_msg=name)
    np.testing.assert_array_equal(rolling.n_days, again.n_days)


def test_taking_every_day_away_leaves_no_cell() -> None:
    """**全部引けば、在るセルは 0**（日数 0 のセルは「無い」。`_fold` が消すのと同じ）。"""
    sums = summed(DAYS)
    for day in DAYS:
        profile_window.add(sums, profile_window.daily_cells(daily_for(day), PORTS), -1)
    assert profile_window.lookup_of(DAYS[-1], sums).keys.size == 0


def test_a_duplicated_row_counts_twice_like_the_table() -> None:
    """**同じセルの行が 2 つあれば 2 と数える**（`_fold` が鍵で足すのと同じ）。"""
    broken = daily_for(DAYS[0], duplicate=True)
    sums = profile_window.empty_sums(PORTS)
    profile_window.add(sums, profile_window.daily_cells(broken, PORTS), +1)
    expected = profile.lookup(profile.Edition(DAYS[0], profile.sum_dailies([broken])), PORTS)
    assert_same(profile_window.lookup_of(DAYS[0], sums), expected)
    assert int(expected.n_days.max()) == 2


def test_ports_outside_the_order_are_dropped() -> None:
    """**並びに無いポートの行は捨てる**（表から引くときに台帳に無いポートを捨てるのと同じ）。"""
    some = PORTS[1:]
    sums = profile_window.empty_sums(some)
    profile_window.add(sums, profile_window.daily_cells(daily_for(DAYS[0]), some), +1)
    expected = profile.lookup(
        profile.Edition(DAYS[0], profile.sum_dailies([daily_for(DAYS[0])])), some
    )
    assert_same(profile_window.lookup_of(DAYS[0], sums), expected)


def test_another_port_order_is_refused() -> None:
    """**違う並びで作った日次を混ぜない**（番号が別のポートを指す）。"""
    sums = profile_window.empty_sums(PORTS)
    other = profile_window.daily_cells(daily_for(DAYS[0]), tuple(reversed(PORTS)))
    with pytest.raises(profile_window.PortsMismatchError):
        profile_window.add(sums, other, +1)


def test_a_daily_with_other_columns_is_refused() -> None:
    """**日次の表の列が契約と違えば止める**（`DAILY_SCHEMA`）。"""
    with pytest.raises(profile.SchemaMismatchError):
        profile_window.daily_cells(daily_for(DAYS[0]).drop_columns(["n_suspended"]), PORTS)


def test_the_sums_do_not_overflow_in_long_windows() -> None:
    """**84 日ぶんでも溢れない**（和は int32。版の表の int16 の `n` は 252 まで）。"""
    sums = profile_window.empty_sums(PORTS)
    cells = profile_window.daily_cells(daily_for(DAYS[0]), PORTS)
    for _ in range(84):
        profile_window.add(sums, cells, +1)
    assert int(sums.n_days.max()) == 84
    assert int(sums.summed["n"].max()) == 84 * 3


@pytest.mark.parametrize("slot", [-1, 96])
def test_a_slot_outside_the_day_is_refused(slot: int) -> None:
    """**枠が 0〜95 の外なら止める**（鍵が隣の曜日種別・ポートのセルを指す）。"""
    daily = daily_for(DAYS[0])
    slots = daily.column("slot15").to_pylist()
    slots[0] = slot
    broken = daily.set_column(
        daily.schema.get_field_index("slot15"),
        daily.schema.field("slot15"),
        pa.array(slots, type=daily.schema.field("slot15").type),
    )
    with pytest.raises(profile.CorruptProfileError, match="slot15"):
        profile_window.daily_cells(broken, PORTS)


def test_adding_needs_a_sign() -> None:
    sums = profile_window.empty_sums(PORTS)
    with pytest.raises(ValueError, match="足すか引くか"):
        profile_window.add(sums, profile_window.daily_cells(daily_for(DAYS[0]), PORTS), 0)
