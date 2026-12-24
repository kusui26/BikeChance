"""推論の表に、**版で足す列**（v5 の FL・LG）を付ける（開発プランの D-54。計画の §16.4）。

**足すのは、その列を読む版を歩く周期だけ。** v4 の森だけを配っている間は、ここを通らない
（読む表も費用も、足す前と同じ）。列は当てはめと同じ関数（`added_columns.attach`）が作るので、
同じ版の表からは、学習のときとビット単位で同じ値になる。

**どんな失敗でも止めない。** 作れなければ `table` が None で、理由が残る：

  * `no_profile`：28 日の表を読めなかった（なぜ読めなかったかは `detail.profile_reason`）
  * `no_long_profile`：84 日の表を読めなかった（`long_profile_reason` に出る）
  * `failed:<例外の種類>`：列を作る途中で止まった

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
from bikechance_ml.features.added_columns import DayProfiles, attach
from bikechance_ml.io import range_file
from bikechance_ml.io.supabase import error_label
from bikechance_ml.jobs.serving_profiles import ProfileRead, read_long
from bikechance_ml.jobs.timing import ms_since
from bikechance_ml.models.predictor import station_ids_of

#: 28 日の表を読めなかったので、足す列を作れなかった印。
NO_PROFILE: Final[str] = "no_profile"

#: 84 日の表を読めなかったので、足す列を作れなかった印。
NO_LONG_PROFILE: Final[str] = "no_long_profile"


@dataclass(frozen=True)
class Added:
    """その周期に足した列。**作れなければ `table` は None で、理由が `reason` に残る。**"""

    families: tuple[str, ...]
    #: 元の表の後ろに、族の列を付けたもの（行の並びは元のまま）
    table: pa.Table | None
    #: 84 日の表を読んだ結果。**読みに行かなかったら None**（LG を足さない版・28 日が無い周期）
    long: ProfileRead | None
    #: 列を作るのに掛かった時間（84 日の表の読みは含まない）
    build_ms: int
    reason: str | None

    def as_detail(self) -> dict[str, object]:
        """記録に出す形（`detail.added`）。**表は出さない。**"""
        long = self.long
        edition = None if long is None else long.edition
        return {
            "families": list(self.families),
            "build_ms": self.build_ms,
            "reason": self.reason,
            "long_profile_date": None if edition is None else edition.day.isoformat(),
            "long_profile_bytes": 0 if long is None else long.bytes_read,
            "long_profile_load_ms": 0 if long is None else long.load_ms,
            "long_profile_reason": None if long is None else long.reason,
        }


def make(
    source: range_file.FetchesRanges,
    table: pa.Table,
    short: ProfileRead,
    families: Sequence[str],
    at: datetime,
    holidays: frozenset[date],
) -> Added:
    """`table` に族の列を足す。`short` は、その周期に読んだ 28 日の表（FL の枠を含む）。

    **28 日の表が無ければ、84 日の表は読まない**（森は `prof_*` も読むので、どのみち歩けない）。
    """
    wanted = tuple(families)
    if short.edition is None:
        return Added(wanted, None, None, 0, NO_PROFILE)
    long = read_long(source, at, holidays) if "lg" in wanted else None
    if long is not None and long.edition is None:
        return Added(wanted, None, long, 0, NO_LONG_PROFILE)
    started = time.monotonic_ns()
    try:
        attached = attach(table, wanted, _profiles(table, short, long))
    except Exception as cause:
        return Added(wanted, None, long, ms_since(started), f"failed:{error_label(cause)}")
    return Added(wanted, attached, long, ms_since(started), None)


def _profiles(table: pa.Table, short: ProfileRead, long: ProfileRead | None) -> DayProfiles:
    """読んだ版を、**この表のポート**で引ける形にする（ほかの系統のポートは持たない）。"""
    ports = _ports_of(table)
    return DayProfiles(
        ports=ports,
        short=profile.lookup(short.edition, ports),
        long=None if long is None else profile.lookup(long.edition, ports),
    )


def _ports_of(table: pa.Table) -> tuple[tuple[str, str], ...]:
    """表のポート `(system_id, station_id)`。推論の表は 1 系統ぶんで、`(ポート, 水平)` の順。"""
    if table.num_rows == 0:
        return ()
    system_id = str(table.column("system_id")[0].as_py())
    return tuple((system_id, station_id) for station_id in station_ids_of(table))
