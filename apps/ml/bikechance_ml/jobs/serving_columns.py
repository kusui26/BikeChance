"""推論の表に、**版で足す列**（v5 の FL・LG）を付ける（開発プランの D-54。計画の §16.4）。

**足すのは、その列を読む版を歩く周期だけ。** v4 の森だけを配っている間は、ここを通らない
（読む表も費用も、足す前と同じ）。列は当てはめと同じ関数（`added_columns.attach`）が作るので、
同じ版の表からは、学習のときとビット単位で同じ値になる。

**周期が先に読んだ 28 日の表に FL の枠が無ければ、ここで読み足す**——shadow だけが v5 の周期で、
active は到着の枠しか読まない（`serving_profiles.read_rest`）。shadow のぶんの読みは、どれも
active を配った後になり、落ちても active には届かない（契約 34）。

**どんな失敗でも止めない。** 作れなければ `table` が None で、理由が残る：

  * `no_profile`：28 日の表を読めなかった（なぜ読めなかったかは `detail.profile_reason`）
  * `no_flow_profile`：28 日の表の、FL の枠を読み足せなかった（`flow_profile_reason` に出る）
  * `no_long_profile`：84 日の表を読めなかった（`long_profile_reason` に出る）
  * `failed:<例外の種類>`：列を作る途中で止まった（`HollowProfileError` は、84 日の表は読めたが、
    引くセルがどのポートにも無かった）

その周期に何を配るかは、**プロファイルを読めなかった周期と同じ決まり**に従う（契約 33）——
合成器は全セル B3、森だけの版は配らない・歩かない。**欠けのまま森を歩かない。**
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final

import pyarrow as pa

from bikechance_ml.features import profile
from bikechance_ml.features.added_columns import DayProfiles, attach, short_cells
from bikechance_ml.io import range_file
from bikechance_ml.io.supabase import error_label
from bikechance_ml.jobs.serving_profiles import ProfileRead, read_long, read_rest
from bikechance_ml.jobs.timing import ms_since
from bikechance_ml.models.predictor import station_ids_of

#: 28 日の表を読めなかったので、足す列を作れなかった印。
NO_PROFILE: Final[str] = "no_profile"

#: 28 日の表の、FL の枠を読み足せなかったので、足す列を作れなかった印。
NO_FLOW_PROFILE: Final[str] = "no_flow_profile"

#: 84 日の表を読めなかったので、足す列を作れなかった印。
NO_LONG_PROFILE: Final[str] = "no_long_profile"


class HollowProfileError(ValueError):
    """84 日の表は読めたが、引くセルが**どのポートにも**無い（作りかけ・ほかの系統だけの版）。"""


@dataclass(frozen=True)
class Reads:
    """列を足すために、周期の 28 日の表（`short`）のほかに読んだもの。"""

    short: ProfileRead
    #: 28 日の表の、FL の枠の読み足し。**足りていて読まなかったら None**
    flow: ProfileRead | None = None
    #: 84 日の表。**読みに行かなかったら None**（LG を足さない版・28 日の表が欠けた周期）
    long: ProfileRead | None = None

    @property
    def lack(self) -> str | None:
        """列を作れない理由。**揃っていれば None。**"""
        if self.short.edition is None:
            return NO_PROFILE
        if self.flow is not None and self.flow.edition is None:
            return NO_FLOW_PROFILE
        return NO_LONG_PROFILE if self.long is not None and self.long.edition is None else None


@dataclass(frozen=True)
class Added:
    """その周期に足した列。**作れなければ `table` は None で、理由が `reason` に残る。**"""

    families: tuple[str, ...]
    #: 元の表の後ろに、族の列を付けたもの（行の並びは元のまま）
    table: pa.Table | None
    reads: Reads
    #: 列を作るのに掛かった時間（読みは含まない）
    build_ms: int
    reason: str | None

    def as_detail(self) -> dict[str, object]:
        """記録に出す形（`detail.added`）。**表は出さない。** `flow_*` は読み足した周期だけ。"""
        flow = self.reads.flow
        return {
            "families": list(self.families),
            "build_ms": self.build_ms,
            "reason": self.reason,
            **({} if flow is None else _read_detail("flow_profile", flow)),
            **_read_detail("long_profile", self.reads.long),
        }


def _read_detail(name: str, read: ProfileRead | None) -> dict[str, object]:
    """1 つの読みの記録。意味は `detail` の `profile_date`・`profile_bytes` などと同じ。"""
    edition = None if read is None else read.edition
    return {
        f"{name}_date": None if edition is None else edition.day.isoformat(),
        f"{name}_bytes": 0 if read is None else read.bytes_read,
        f"{name}_load_ms": 0 if read is None else read.load_ms,
        f"{name}_reason": None if read is None else read.reason,
    }


def make(
    source: range_file.FetchesRanges,
    table: pa.Table,
    short: ProfileRead,
    families: Sequence[str],
    at: datetime,
    holidays: frozenset[date],
) -> Added:
    """`table` に族の列を足す。`short` は、その周期に先に読んだ 28 日の表（枠は足りなくてよい）。"""
    wanted = tuple(families)
    reads = _read_all(source, short, wanted, at, holidays)
    if reads.lack is not None:
        return Added(wanted, None, reads, 0, reads.lack)
    started = time.monotonic_ns()
    try:
        profiles = _profiles(table, reads)
        _refuse_hollow(profiles.long, profile.serving_cells(at, holidays))
        attached = attach(table, wanted, profiles)
    except Exception as cause:
        return Added(wanted, None, reads, ms_since(started), f"failed:{error_label(cause)}")
    return Added(wanted, attached, reads, ms_since(started), None)


def _read_all(
    source: range_file.FetchesRanges,
    short: ProfileRead,
    families: Sequence[str],
    at: datetime,
    holidays: frozenset[date],
) -> Reads:
    """足りない読みを足す。**1 つでも読めなければ、その先は読まない**（どのみち歩けない）。"""
    held = Reads(short)
    if held.lack is not None:
        return held
    flow = Reads(short, read_rest(source, short, short_cells(families, at, holidays)))
    if flow.lack is not None or "lg" not in families:
        return flow
    return Reads(short, flow.flow, read_long(source, at, holidays))


def _profiles(table: pa.Table, reads: Reads) -> DayProfiles:
    """読んだ版を、**この表のポート**で引ける形にする（ほかの系統のポートは持たない）。"""
    ports = _ports_of(table)
    return DayProfiles(
        ports=ports,
        short=profile.lookup(_joined(reads.short, reads.flow), ports),
        long=None if reads.long is None else profile.lookup(reads.long.edition, ports),
    )


def _joined(short: ProfileRead, flow: ProfileRead | None) -> profile.Edition | None:
    """28 日の表の 2 度の読みを 1 つにする（同じ日の、重ならないセル）。"""
    if short.edition is None or flow is None or flow.edition is None:
        return short.edition
    tables = [short.edition.table, flow.edition.table]
    return profile.Edition(day=short.edition.day, table=pa.concat_tables(tables))


def _refuse_hollow(long: profile.Lookup | None, cells: Sequence[tuple[str, int]]) -> None:
    """**引くセルがどのポートにも無い 84 日の表は、無いのと同じ**に扱う。

    そのまま歩くと、列がすべて欠けた行を森に渡しながら、記録は健全に見える。健全な版では、どの枠も
    ほぼ全ポートに在る（12-23 の版で、1 枠あたり HELLO 1.6 万・ドコモ 6.4 千ポート）。
    """
    absent = () if long is None else profile.absent_cells(long, cells)
    if absent:
        raise HollowProfileError(
            f"{len(absent)} 枠のセルが、どのポートにも無い（{absent[0]} など）"
        )


def _ports_of(table: pa.Table) -> tuple[tuple[str, str], ...]:
    """表のポート `(system_id, station_id)`。推論の表は 1 系統ぶんで、`(ポート, 水平)` の順。"""
    if table.num_rows == 0:
        return ()
    system_id = str(table.column("system_id")[0].as_py())
    return tuple((system_id, station_id) for station_id in station_ids_of(table))
