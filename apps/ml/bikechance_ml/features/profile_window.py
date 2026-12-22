"""日次の表（`daily.parquet`）を窓で足し、引ける形にする（v5 の列。開発プランの D-54）。純粋。

**本番の `profile(D)` と同じ和である。** `roll`・`sum_dailies` は鍵で束ねた表を足し引きするが、
ここは**ポートの並びを決めた密な配列**に足し引きする。和は整数なので、足す順も束ね方も結果を
変えない（`tests/test_profile_window.py` で `sum_dailies` → `lookup` と突き合わせる）。

**なぜ表で転がさないか。** 当てはめは学習の日ごとに 28 日と 84 日の 2 つの版を要る（全日なら
100 日を超える）。表の `group_by` を日ごとに回すと、1 回で数秒・数 GB かかる（`sum_dailies` の
注記）。密な配列なら 1 日の足し引きは 1 秒に満たず、窓 2 つでも 0.4 GB に収まる。

**引く形は本番と同じ `profile.Lookup`**（`profile.lookup_of_cells`）。割り算も検査も同じ所を通る
ので、**推論が版の表から引く値と、ビット単位で同じ**になる。

**セルの数え方は `_fold` と同じ。** 日数（`n_days`）は「そのセルに行を持っていた日次の数」で、
同じセルの行が 1 つの日次に 2 つあれば 2 と数え、和も両方を足す（`_as_profile` が行ごとに 1 を
立て、`_fold` が鍵で足すのと同じ）。日数が 0 のセルは「無い」。
"""

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from bikechance_ml.features import profile
from bikechance_ml.features.arrays import Int32, Int64

#: 窓で足す和の列（`profile.SUMMED_COLUMNS`。`n_suspended` は読まない）。
SUMMED: Final[tuple[str, ...]] = profile.SUMMED_COLUMNS

#: 和を持つ型。**どの列も int32**（版の表は int16・int32 だが、足している途中で溢れさせない）。
SUM_DTYPE: Final[type[np.int32]] = np.int32


class PortsMismatchError(ValueError):
    """違うポートの並びで作った和を混ぜようとした。**番号が別のポートを指す。**"""


@dataclass(frozen=True)
class DailyCells:
    """1 日ぶんの日次を、**並びを決めたポートの鍵**にしたもの（並びに無いポートの行は捨てた）。"""

    ports: tuple[tuple[str, str], ...]
    #: `profile.cell_keys` の鍵（行の並び。同じ鍵が 2 つあれば、2 行あった）
    keys: Int64
    #: 和の列ごとの値（`keys` と同じ並び）
    values: dict[str, Int32]


def read_daily(body: bytes) -> pa.Table:
    """日次の表のバイト列を開く。**列と型は `DAILY_SCHEMA` で確かめる**（違えば止める）。"""
    table = pq.read_table(io.BytesIO(body))
    profile.require_schema(table, profile.DAILY_SCHEMA)
    return table


def daily_cells(daily: pa.Table, ports: Sequence[tuple[str, str]]) -> DailyCells:
    """日次の表を鍵と値にする。**枠が 0〜95 に無ければ止める**（隣のセルに黙って足さない）。"""
    profile.require_schema(daily, profile.DAILY_SCHEMA)
    port = profile.port_index(daily, ports)
    inside = port >= 0
    dow = profile.dow_indices(daily.column("dow_type"))
    slot = np.asarray(daily.column("slot15").to_numpy(), dtype=np.int64)
    if slot.size and (int(slot.min()) < 0 or int(slot.max()) >= profile.SLOTS_PER_DAY):
        raise profile.CorruptProfileError("日次の表の枠（slot15）が 0〜95 の外にある")
    return DailyCells(
        ports=tuple(ports),
        keys=profile.cell_keys(port[inside], dow[inside], slot[inside]),
        values={
            name: np.asarray(daily.column(name).to_numpy(), dtype=SUM_DTYPE)[inside]
            for name in SUMMED
        },
    )


@dataclass(frozen=True)
class WindowSums:
    """1 つの窓の和。**ポート × 曜日種別 × 枠の密な配列**（添字は `profile.cell_keys` の鍵）。

    **足し引きは配列の中身を書き換える**（`add`）。2.2 万ポートで 640 万セル × 8 列（1 窓
    0.2 GB）を日ごとに作り直さないためで、書き換えるのは持ち主（`jobs/profile_days.py`）だけである。
    """

    ports: tuple[tuple[str, str], ...]
    summed: dict[str, Int32]
    n_days: Int32


def empty_sums(ports: Sequence[tuple[str, str]]) -> WindowSums:
    """空の窓。**大きさはポートの数で決まる**（1 ポート `CELLS_PER_PORT` セル）。"""
    cells = len(ports) * profile.CELLS_PER_PORT
    return WindowSums(
        ports=tuple(ports),
        summed={name: np.zeros(cells, dtype=SUM_DTYPE) for name in SUMMED},
        n_days=np.zeros(cells, dtype=SUM_DTYPE),
    )


def clear(sums: WindowSums) -> None:
    """窓を空にする（作り直す前）。**配列は確保し直さない。**"""
    for values in sums.summed.values():
        values.fill(0)
    sums.n_days.fill(0)


def add(sums: WindowSums, cells: DailyCells, sign: int) -> None:
    """1 日ぶんを足す（`sign = +1`）か引く（`-1`）。**同じ鍵の行はどれも数える**（`ufunc.at`）。"""
    if sign not in (1, -1):
        raise ValueError(f"足すか引くか（+1・-1）を渡します: {sign}")
    refuse_other_ports(sums, cells.ports)
    operation = np.add if sign > 0 else np.subtract
    for name, values in cells.values.items():
        operation.at(sums.summed[name], cells.keys, values)
    operation.at(sums.n_days, cells.keys, SUM_DTYPE(1))


def lookup_of(day: date, sums: WindowSums) -> profile.Lookup:
    """窓の和を、**版の表と同じ形**（`profile.Lookup`）にする。`day` は版の日（窓の最後の日）。

    在るセルは日数が正のセル（`_fold` が残すのと同じ）。鍵は密な配列の添字そのもので、
    昇順・重複なしになる。
    """
    present = np.flatnonzero(sums.n_days > 0).astype(np.int64)
    summed = {name: values[present].astype(np.float64) for name, values in sums.summed.items()}
    return profile.lookup_of_cells(day, present, summed, sums.n_days[present].astype(np.int64))


def refuse_other_ports(sums: WindowSums, ports: Sequence[tuple[str, str]]) -> None:
    """**同じポートの並びでなければ止める**（鍵の番号が別のポートを指す）。"""
    if sums.ports is not ports and sums.ports != tuple(ports):
        raise PortsMismatchError(
            f"窓の和のポートの並び（{len(sums.ports):,}）と違う並び（{len(ports):,}）です"
        )
