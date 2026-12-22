"""当てはめのときに、学習サンプルの日ごとの**前日の版**のプロファイルを作る（v5 の列。D-54）。

源は日次の表（`daily.parquet`。無期限に残る）。基準の日 S は、28 日の窓 `[S−28, S−1]` と
84 日の窓 `[S−84, S−1]` を読む（`profile.source_day` と同じ「前日まで」。CLAUDE.md §2 の 5）。
**無い日次は飛ばす**（足りないことは `n_days` に出る。補間しない）。

**日を進めるときは、足して引くだけ**（`profile.roll` と同じ）：S から S+1 へは、`daily(S)` を
足し、窓から出る日を引く。日が戻ったり、窓より大きく飛んだりしたら作り直す。

**日次は 1 度だけ取り、圧縮のまま持つ**（1 日 2.3 MB。100 日で 0.23 GB。`daily_reader`）。
取るのは Storage か `--local` の写しで、学習サンプルと同じ読み方（`climate.read_bytes`）。
"""

import io
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Final

import pyarrow.parquet as pq

from bikechance_ml.features import profile, profile_window
from bikechance_ml.features.added_columns import DayProfiles
from bikechance_ml.features.grid import profile_path
from bikechance_ml.features.long_profile import LONG_PROFILE_DAYS
from bikechance_ml.jobs import climate

#: 1 日ぶんの日次の表を取る口。**無い日は `None`**（飛ばす。補間しない）。
type ReadDaily = Callable[[date], bytes | None]

#: 族 → その族が読む窓の長さ（日）。FL は `prof_*` と同じ 28 日、LG は 84 日。
WINDOW_DAYS: Final[dict[str, int]] = {"fl": profile.PROFILE_DAYS, "lg": LONG_PROFILE_DAYS}

#: 日次をセルの形にしたものを、いくつ覚えておくか。**同じ日を 2 つの窓に足す**ので 2 つ以上。
_CELLS_REMEMBERED: Final[int] = 4


def daily_reader(source: climate.Downloads | None, local: Path | None) -> ReadDaily:
    """日次の表を取る口。**取ったものは覚えておく**（同じ日を 2 度取らない）。"""
    remembered: dict[date, bytes | None] = {}

    def read(day: date) -> bytes | None:
        if day not in remembered:
            remembered[day] = climate.read_bytes(
                source, profile_path(day, profile.DAILY_NAME), local
            )
        return remembered[day]

    return read


def needed_days(days: Sequence[date], families: Sequence[str]) -> tuple[date, ...]:
    """`days` の版を作るのに読む日次（昇順）。**最も長い窓の最初の日から、最後の日の前日まで。**"""
    if not days or not families:
        return ()
    longest = max(WINDOW_DAYS[family] for family in families)
    first = min(days) - timedelta(days=longest)
    last = profile.source_day(max(days))
    return tuple(first + timedelta(days=offset) for offset in range((last - first).days + 1))


def ports_of(read: ReadDaily, days: Sequence[date]) -> tuple[tuple[str, str], ...]:
    """読む日次に在るポートの和（並べたもの）。**和の配列の添字はこの並びで決まる。**"""
    found: set[tuple[str, str]] = set()
    for day in days:
        body = read(day)
        if body is not None:
            table = pq.read_table(io.BytesIO(body), columns=["system_id", "station_id"])
            found.update(profile.table_ports(table))
    return tuple(sorted(found))


@dataclass
class _Rolling:
    """1 つの窓の和と、**いま入っている最後の日**（まだ何も入れていなければ `None`）。"""

    length: int
    sums: profile_window.WindowSums
    last: date | None = None


def day_profiles(
    read: ReadDaily, days: Sequence[date], families: Sequence[str]
) -> Iterator[DayProfiles]:
    """`days` の順に、**その日の前日の版**のプロファイルを渡す（族が読む窓だけ作る）。

    ポートの並びは、読む日次に在るポートの和（`ports_of`）。学習サンプルの行のポートが
    そこに無ければ、どのセルにも当たらず欠けになる——表から引くとき（`profile.lookup`）と同じ。
    """
    ports = ports_of(read, needed_days(days, families))
    cells = _cells_reader(read, ports)
    windows = {
        family: _Rolling(WINDOW_DAYS[family], profile_window.empty_sums(ports))
        for family in families
    }
    for day in days:
        edition = profile.source_day(day)
        for window in windows.values():
            _move(window, edition, cells)
        yield DayProfiles(
            ports=ports,
            short=_lookup(windows.get("fl"), edition),
            long=_lookup(windows.get("lg"), edition),
        )


def _cells_reader(
    read: ReadDaily, ports: tuple[tuple[str, str], ...]
) -> Callable[[date], profile_window.DailyCells | None]:
    """日次をセルの形にする口。**直近のいくつかを覚えておく**（同じ日を 2 つの窓に足す）。"""

    @lru_cache(maxsize=_CELLS_REMEMBERED)
    def cells(day: date) -> profile_window.DailyCells | None:
        body = read(day)
        if body is None:
            return None
        return profile_window.daily_cells(profile_window.read_daily(body), ports)

    return cells


def _move(
    window: _Rolling, last: date, cells: Callable[[date], profile_window.DailyCells | None]
) -> None:
    """窓を `[last − length + 1, last]` にする。**近ければ足して引き、遠ければ作り直す。**"""
    previous = window.last
    if previous is not None and previous <= last and (last - previous).days < window.length:
        for day in _days(previous + timedelta(days=1), last):
            _apply(window, cells(day), +1)
            _apply(window, cells(day - timedelta(days=window.length)), -1)
    else:
        profile_window.clear(window.sums)
        for day in _days(last - timedelta(days=window.length - 1), last):
            _apply(window, cells(day), +1)
    window.last = last


def _apply(window: _Rolling, cells: profile_window.DailyCells | None, sign: int) -> None:
    """1 日ぶんを足す（引く）。**無い日次は飛ばす**（足していない日は引かない）。"""
    if cells is not None:
        profile_window.add(window.sums, cells, sign)


def _lookup(window: _Rolling | None, edition: date) -> profile.Lookup | None:
    return None if window is None else profile_window.lookup_of(edition, window.sums)


def _days(first: date, last: date) -> tuple[date, ...]:
    return tuple(first + timedelta(days=offset) for offset in range((last - first).days + 1))
