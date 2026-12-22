"""FL の族（`features/flow_ahead.py`）と LG の族（`features/long_profile.py`）の作り方。

**見るのは、木が黙って別の値を見る壊れ方**：日をまたぐ行が基準の日のセルを引く、欠けたセルを
0 として「動かない」と言う、知らないポートが別のポートのセルを引く、水平の短い行で枠を 1 つ
余計に足す。どれも例外は出ず、確率だけが静かに変わる。

プロファイルは手で作る（`lookup_with`）。値は 0.25 の倍数にしてあるので、足し算は丸めずに
ちょうどの値で比べられる。
"""

from collections.abc import Mapping
from datetime import date
from typing import Final

import numpy as np
import pytest

from bikechance_ml.features import profile
from bikechance_ml.features.arrays import Float32
from bikechance_ml.features.calendar import DOW_TYPE_ORDER
from bikechance_ml.features.feature_sets import FLOW_COLUMNS, LONG_COLUMNS
from bikechance_ml.features.flow_ahead import FlowRows, end_slot, flow_between, flow_columns
from bikechance_ml.features.long_profile import long_columns

#: 曜日種別の番号（`DOW_TYPE_ORDER` の並び）。
WEEKDAY: Final[int] = DOW_TYPE_ORDER.index("weekday")
SATURDAY: Final[int] = DOW_TYPE_ORDER.index("sat")

#: 1 セルの格子点の数（和を割る数）。**4 にして、0.25 の倍数がちょうど表せるようにする。**
POINTS: Final[int] = 4


def lookup_with(cells: Mapping[tuple[int, int, int], tuple[float, float, float]]) -> profile.Lookup:
    """`(ポート, 曜日種別, 枠) → (ふだんの台数, 貸出/時, 返却/時)` のプロファイル（1 日・4 点）。"""
    ordered = sorted(cells)
    keys = profile.cell_keys(
        np.array([one[0] for one in ordered]),
        np.array([one[1] for one in ordered]),
        np.array([one[2] for one in ordered]),
    )
    values = np.array([cells[one] for one in ordered], dtype=np.float64).reshape(-1, 3)
    points = np.full(len(ordered), float(POINTS))
    summed = {
        "n": points,
        "n_bike_ok": points,
        "n_dock_ok": points,
        "sum_bikes": values[:, 0] * POINTS,
        "sum_bikes_sq": np.square(values[:, 0]) * POINTS,
        "sum_rentals_60": values[:, 1] * POINTS,
        "sum_returns_60": values[:, 2] * POINTS,
    }
    return profile.lookup_of_cells(
        date(2026, 12, 20), keys, summed, np.ones(len(ordered), dtype=np.int64)
    )


def rows(
    minute: int,
    h: int,
    *,
    port: int = 0,
    dow: int = WEEKDAY,
    target_dow: int | None = None,
    bikes: float = 5.0,
    docks: float = 7.0,
) -> FlowRows:
    """1 行の鍵。**目標の日の曜日種別は、言わなければ基準の日と同じ**（日をまたがない行）。"""
    return FlowRows(
        port=np.array([port]),
        dow=np.array([dow]),
        target_dow=np.array([dow if target_dow is None else target_dow]),
        minute_of_day=np.array([minute]),
        h_min=np.array([h]),
        bikes=np.array([bikes]),
        docks=np.array([docks]),
    )


def one(columns: Mapping[str, Float32], name: str) -> float:
    return float(columns[name][0])


# ── 流れの枠 ──────────────────────────────────────────────────
def test_the_flow_sums_the_slots_after_now_up_to_the_arrival() -> None:
    """**いまの枠の次から到着の枠まで**（`(s0, s1]`）。10:00 から 60 分なら 41〜44 の 4 枠。"""
    cells = {(0, WEEKDAY, slot): (3.0, float(slot), 1.0) for slot in range(38, 47)}
    made = flow_columns(lookup_with(cells), rows(600, 60))
    rentals = sum(float(slot) for slot in range(41, 45)) * 0.25
    assert one(made, "fl_rent_h") == rentals
    assert one(made, "fl_ret_h") == 4 * 1.0 * 0.25
    assert one(made, "fl_net_h") == 1.0 - rentals
    assert one(made, "fl_exp_bikes") == max(5.0 + 1.0 - rentals, 0.0)
    assert one(made, "fl_exp_docks") == 7.0 - (1.0 - rentals)


def test_a_short_horizon_inside_the_slot_adds_no_flow() -> None:
    """**いまの枠を出ない行は流れが 0**（10:05 から 5 分は同じ 40 枠）。欠けではない。"""
    cells = {(0, WEEKDAY, 40): (3.0, 8.0, 4.0), (0, WEEKDAY, 41): (3.0, 8.0, 4.0)}
    made = flow_columns(lookup_with(cells), rows(605, 5))
    assert int(end_slot(np.array([605]), np.array([5]))[0]) == 40
    assert one(made, "fl_rent_h") == 0.0
    assert one(made, "fl_exp_bikes") == 5.0
    assert one(made, "fl_drift") == 0.0, "到着の枠はいまの枠と同じ"


def test_the_arrival_slot_is_counted_once_at_the_slot_boundary() -> None:
    """10:00 から 15 分は、到着が 41 枠の頭。**足すのは 41 の 1 枠だけ**（40 を足さない）。"""
    cells = {(0, WEEKDAY, slot): (3.0, 4.0, 0.0) for slot in (40, 41, 42)}
    made = flow_columns(lookup_with(cells), rows(600, 15))
    assert one(made, "fl_rent_h") == 1.0


def test_crossing_midnight_reads_the_next_days_cells() -> None:
    """**翌日の枠は目標の日の曜日種別のセル**（23:50 から 30 分：95 の次は土曜の 0・1）。

    平日の 0・1 枠に別の値を置いておく——基準の日のセルを引けば、値で分かる。
    """
    cells = {
        (0, WEEKDAY, 95): (2.0, 0.0, 0.0),
        (0, WEEKDAY, 0): (9.0, 100.0, 100.0),
        (0, WEEKDAY, 1): (9.0, 100.0, 100.0),
        (0, SATURDAY, 0): (4.0, 2.0, 0.0),
        (0, SATURDAY, 1): (6.0, 6.0, 0.0),
    }
    made = flow_columns(lookup_with(cells), rows(1430, 30, target_dow=SATURDAY))
    assert one(made, "fl_rent_h") == (2.0 + 6.0) * 0.25
    assert one(made, "fl_drift") == 6.0 - 2.0, "到着のセルは土曜の 1 枠"


def test_a_missing_flow_slot_counts_as_zero() -> None:
    """**28 日のうち記録の無い枠は 0 として足す**（いまのセルがあるので、欠けではない）。"""
    cells = {(0, WEEKDAY, 40): (3.0, 0.0, 0.0), (0, WEEKDAY, 42): (3.0, 8.0, 0.0)}
    made = flow_columns(lookup_with(cells), rows(600, 45))
    assert one(made, "fl_rent_h") == 2.0
    assert np.isnan(one(made, "fl_drift")), "到着の 43 枠が無い"


def test_a_port_with_no_cell_at_all_is_missing_not_still() -> None:
    """**セルが 1 つも無い行は、流れと見込みが NaN**（0 にすると「動かない」と言うことになる）。"""
    cells = {(1, WEEKDAY, slot): (3.0, 8.0, 4.0) for slot in range(96)}
    made = flow_columns(lookup_with(cells), rows(600, 60, port=0))
    assert all(np.isnan(one(made, name)) for name in FLOW_COLUMNS)


def test_a_port_outside_the_order_reads_no_cell() -> None:
    """**並びに無いポート（-1）は、どのセルにも当たらない**（負の鍵）。"""
    cells = {(0, WEEKDAY, slot): (3.0, 8.0, 4.0) for slot in range(96)}
    made = flow_columns(lookup_with(cells), rows(600, 60, port=-1))
    assert all(np.isnan(one(made, name)) for name in FLOW_COLUMNS)


def test_without_the_now_cell_the_flow_still_counts() -> None:
    """**いまのセルが無くても、流れの枠があれば流れは出る**。いまの値を使う 3 列だけが NaN。"""
    cells = {(0, WEEKDAY, 41): (3.0, 4.0, 0.0)}
    made = flow_columns(lookup_with(cells), rows(600, 15))
    assert one(made, "fl_rent_h") == 1.0
    for name in ("fl_mean_bikes_now", "fl_dev_now", "fl_drift"):
        assert np.isnan(one(made, name)), name


def test_the_expected_counts_stop_at_zero() -> None:
    """**到着の台数・空きの見込みは 0 で止める**（負の台数は無い）。"""
    cells = {(0, WEEKDAY, slot): (3.0, 40.0, 0.0) for slot in range(40, 45)}
    made = flow_columns(lookup_with(cells), rows(600, 60, bikes=2.0))
    assert one(made, "fl_exp_bikes") == 0.0
    assert one(made, "fl_exp_docks") == 7.0 + 40.0


def test_the_now_columns_read_the_now_cell() -> None:
    """いまの枠のふだんの台数と、いまの台数との差。到着の枠との差（`fl_drift`）。"""
    cells = {(0, WEEKDAY, 40): (3.5, 0.0, 0.0), (0, WEEKDAY, 44): (6.25, 0.0, 0.0)}
    made = flow_columns(lookup_with(cells), rows(600, 60, bikes=5.0))
    assert one(made, "fl_mean_bikes_now") == 3.5
    assert one(made, "fl_dev_now") == 1.5
    assert one(made, "fl_drift") == 2.75


def test_rows_of_different_lengths_add_only_their_own_slots() -> None:
    """**行ごとに足す枠の数が違う**（全行いっしょに引き、その行の枠の数を越えたら足さない）。"""
    cells = {(0, WEEKDAY, slot): (3.0, 4.0, 0.0) for slot in range(40, 53)}
    many = FlowRows(
        port=np.zeros(3, dtype=np.int64),
        dow=np.full(3, WEEKDAY),
        target_dow=np.full(3, WEEKDAY),
        minute_of_day=np.array([600, 600, 600]),
        h_min=np.array([15, 60, 180]),
        bikes=np.zeros(3),
        docks=np.zeros(3),
    )
    flow = flow_between(lookup_with(cells), many)
    np.testing.assert_array_equal(flow.rentals, [1.0, 4.0, 12.0])
    np.testing.assert_array_equal(flow.seen, [1, 4, 12])


def test_the_columns_come_in_order_and_as_float32() -> None:
    """**列は `FLOW_COLUMNS` の順、型は float32**（行列と同じ型。`models/matrix.py`）。"""
    cells = {(0, WEEKDAY, slot): (3.0, 4.0, 2.0) for slot in range(40, 45)}
    made = flow_columns(lookup_with(cells), rows(600, 60))
    assert tuple(made) == FLOW_COLUMNS
    assert all(values.dtype == np.float32 for values in made.values())


# ── LG ─────────────────────────────────────────────────────────
def test_the_long_profile_reads_the_arrival_cell() -> None:
    """**到着の枠・目標の日の曜日種別のセル**（`prof_*` と同じ規則）。日をまたげば翌日。"""
    cells = {(0, WEEKDAY, 44): (6.0, 2.0, 1.0), (0, SATURDAY, 1): (4.0, 3.0, 5.0)}
    long = lookup_with(cells)
    same_day = long_columns(
        long, np.array([0]), np.array([WEEKDAY]), np.array([600]), np.array([60])
    )
    assert one(same_day, "lg_mean_bikes") == 6.0
    assert one(same_day, "lg_rentals_per_hour") == 2.0
    assert one(same_day, "lg_n_days") == 1.0
    crossing = long_columns(
        long, np.array([0]), np.array([SATURDAY]), np.array([1430]), np.array([30])
    )
    assert one(crossing, "lg_returns_per_hour") == 5.0
    assert tuple(crossing) == LONG_COLUMNS


def test_a_missing_long_cell_is_nan_with_zero_days() -> None:
    """**無いセルは値が NaN、日数が 0**（0 で埋めない。`prof_*` と同じ）。"""
    made = long_columns(
        lookup_with({(0, WEEKDAY, 44): (6.0, 2.0, 1.0)}),
        np.array([0, -1]),
        np.array([WEEKDAY, WEEKDAY]),
        np.array([630, 600]),
        np.array([60, 60]),
    )
    assert np.isnan(made["lg_p_bike"]).all()
    np.testing.assert_array_equal(made["lg_n_days"], [0.0, 0.0])


@pytest.mark.parametrize("h", [5, 60, 180])
def test_flow_and_long_profile_agree_on_the_arrival_slot(h: int) -> None:
    """**到着の枠は FL と LG で同じセル**（`target_slot` と `end_slot` を食い違わせない）。"""
    cells = {(0, WEEKDAY, slot): (float(slot), 0.0, 0.0) for slot in range(96)}
    cells |= {(0, SATURDAY, slot): (100.0 + slot, 0.0, 0.0) for slot in range(96)}
    lookup = lookup_with(cells)
    target = SATURDAY if 1400 + h >= 1440 else WEEKDAY
    flow = flow_columns(lookup, rows(1400, h, target_dow=target))
    long = long_columns(lookup, np.array([0]), np.array([target]), np.array([1400]), np.array([h]))
    assert one(flow, "fl_drift") + one(flow, "fl_mean_bikes_now") == one(long, "lg_mean_bikes")
