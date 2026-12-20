"""日次の表（`daily.parquet`）の作り物。v5 の列（FL・LG）のテストで使う。

**値は日・ポート・枠だけで決まる**（同じ引数なら同じ表）。ところどころセルを抜き
（`_missing`）、曜日種別は暦どおりにする（土曜は `sat`、日曜は `sun_holiday`）——
流れの枠の欠けと、曜日種別の切り替えが、テストの中で自然に起きるようにするため。

ポートは `tests/features_fixture.py` の学習サンプル（`GOLDEN`）と同じ 3 つ。
"""

from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Final

import pyarrow as pa
import pyarrow.parquet as pq

from bikechance_ml.features import profile
from bikechance_ml.features.calendar import day_type, dow_type
from bikechance_ml.features.grid import profile_path

#: 学習サンプルの作り物と同じポート。
PORTS: Final[tuple[tuple[str, str], ...]] = (
    ("docomo-cycle", "d1"),
    ("hellocycling", "p1"),
    ("hellocycling", "p2"),
)


def daily_for(
    day: date, ports: Sequence[tuple[str, str]] = PORTS, *, duplicate: bool = False
) -> pa.Table:
    """1 日ぶんの日次の表。`duplicate` なら最初の行をもう 1 つ足す（壊れた表の検査用）。"""
    kind = dow_type(day_type(day, frozenset()))
    cells = [
        (system_id, station_id, index, slot)
        for index, (system_id, station_id) in enumerate(ports)
        for slot in range(profile.SLOTS_PER_DAY)
        if not _missing(day, index, slot)
    ]
    if duplicate:
        cells.insert(0, cells[0])
    columns = {name: [_value(name, day, one[2], one[3]) for one in cells] for name in _SUMS}
    return pa.table(
        {
            "system_id": [one[0] for one in cells],
            "station_id": [one[1] for one in cells],
            "dow_type": [kind] * len(cells),
            "slot15": [one[3] for one in cells],
            **columns,
        },
        schema=profile.DAILY_SCHEMA,
    )


def days_before(day: date, count: int) -> tuple[date, ...]:
    """`day` の前の `count` 日（昇順。`day` は含まない）。"""
    return tuple(day - timedelta(days=offset) for offset in range(count, 0, -1))


def write_dailies(root: Path, days: Iterable[date]) -> Path:
    """`profiles/date=…/daily.parquet` を日ごとに置く（Storage と同じパス）。"""
    for day in days:
        path = root / profile_path(day, profile.DAILY_NAME)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(daily_for(day), path)
    return root


_SUMS: Final[tuple[str, ...]] = profile.SUM_COLUMNS


def _missing(day: date, port: int, slot: int) -> bool:
    """抜くセル（約 13 分の 1）。**日とポートでずらす**——どの日も同じ穴だと窓で埋まらない。"""
    return (slot + port * 7 + day.toordinal()) % 13 == 0


def _points(day: date, port: int, slot: int) -> int:
    """格子点の数（1〜3）。"""
    return 1 + (slot + port + day.day) % 3


def _value(name: str, day: date, port: int, slot: int) -> int:
    """和の列の値。**格子点の数を越えない**（`n_*_ok`・`n_suspended`）。"""
    points = _points(day, port, slot)
    bikes = (slot + port * 3 + day.day) % 11
    values = {
        "n": points,
        "n_suspended": 0,
        "n_bike_ok": (slot + port + day.day) % (points + 1),
        "n_dock_ok": (slot * 2 + port) % (points + 1),
        "sum_bikes": bikes * points,
        "sum_bikes_sq": bikes * bikes * points,
        "sum_rentals_60": ((slot + day.day) % 7) * (port + 1),
        "sum_returns_60": ((slot * 3 + day.day) % 5) * (port + 1),
    }
    return values[name]
