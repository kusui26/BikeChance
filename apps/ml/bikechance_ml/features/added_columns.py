"""v4 の表の行に、**版で足す列**（v5 の FL・LG）を付ける（開発プランの D-54。計画の §16.4）。純粋。

**森が行の上を歩くすべての所が、この 1 つを通る**：当てはめの学習と検証の行、比べる森、
合成器の境目の測り（`jobs/build_composite.py`）、推論（E5）。足す列は、行の鍵（ポート・
時刻・水平・曜日種別・台数）と、**基準の日の前日の版**のプロファイル（`DayProfiles`）だけで
決まる。だから学習サンプル（v4）は作り直さない。

プロファイルの作り方は 2 つあるが、引く形は同じ `profile.Lookup` である。
  * 当てはめ：日次の表を窓で足して作り直す（`jobs/profile_days.py`）
  * 推論（E5）：版の表（`profile.parquet` と 84 日の表）を読む（`profile.lookup`）
**同じ和なら同じ値になる**（割るのは `profile.lookup_of_cells` の 1 か所）。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import pyarrow as pa

from bikechance_ml.features import profile
from bikechance_ml.features.arrays import Float32, Float64, Int64
from bikechance_ml.features.feature_sets import FAMILIES, columns_of
from bikechance_ml.features.flow_ahead import FlowRows, flow_columns
from bikechance_ml.features.long_profile import long_columns

#: 足す列を作るのに読む、表の列（どれも v4 の学習サンプルと推論の表に在る）。
KEY_COLUMNS: Final[tuple[str, ...]] = (
    "system_id",
    "station_id",
    "dow_type",
    "target_dow_type",
    "minute_of_day",
    "h_min",
    "bikes",
    "docks",
)


class AddedColumnsError(ValueError):
    """足す列を作れない（プロファイルが無い・同じ名前の列がもう在る）。**欠けとして歩かない。**"""


@dataclass(frozen=True)
class DayProfiles:
    """1 つの基準の日が読むプロファイル（**前日の版**）。ポートの番号は `ports` の並びで引く。

    使わない族の窓は `None`（v5-fl の当てはめでは 84 日を作らない）。
    """

    ports: tuple[tuple[str, str], ...]
    #: 28 日（`prof_*` と同じ窓。FL の源）
    short: profile.Lookup | None
    #: 84 日（LG の源）
    long: profile.Lookup | None


def attach(table: pa.Table, families: Sequence[str], profiles: DayProfiles) -> pa.Table:
    """表の後ろに、族の列を**`FAMILIES` の順**に付ける。元の列は変えない。"""
    names = columns_of(families)
    clash = sorted(set(names) & set(table.column_names))
    if clash:
        raise AddedColumnsError(f"足す列がもう表に在ります: {clash[:3]}")
    values = added_values(table, families, profiles)
    attached = table
    for name in names:
        attached = attached.append_column(
            pa.field(name, pa.float32(), nullable=True), pa.array(values[name], type=pa.float32())
        )
    return attached


def added_values(
    table: pa.Table, families: Sequence[str], profiles: DayProfiles
) -> dict[str, Float32]:
    """族の列の値（行の並びは表のまま）。**作るのは頼まれた族だけ。**"""
    unknown = set(families) - FAMILIES.keys()
    if unknown:
        raise AddedColumnsError(f"知らない族です: {sorted(unknown)}")
    keys = flow_rows(table, profiles.ports)
    values: dict[str, Float32] = {}
    if "fl" in families:
        values.update(flow_columns(_required(profiles.short, "28 日"), keys))
    if "lg" in families:
        values.update(
            long_columns(
                _required(profiles.long, "84 日"),
                keys.port,
                keys.target_dow,
                keys.minute_of_day,
                keys.h_min,
            )
        )
    return values


def flow_rows(table: pa.Table, ports: Sequence[tuple[str, str]]) -> FlowRows:
    """表から行の鍵を取る。**ポートは `ports` の並びの番号**（無ければ -1 で、欠けになる）。"""
    return FlowRows(
        port=profile.port_index(table, ports),
        dow=profile.dow_indices(table.column("dow_type")),
        target_dow=profile.dow_indices(table.column("target_dow_type")),
        minute_of_day=_int64(table, "minute_of_day"),
        h_min=_int64(table, "h_min"),
        bikes=_float64(table, "bikes"),
        docks=_float64(table, "docks"),
    )


def _required(lookup: profile.Lookup | None, label: str) -> profile.Lookup:
    if lookup is None:
        raise AddedColumnsError(f"{label}のプロファイルがありません（族の列を作れない）")
    return lookup


def _int64(table: pa.Table, name: str) -> Int64:
    return np.asarray(table.column(name).to_numpy(), dtype=np.int64)


def _float64(table: pa.Table, name: str) -> Float64:
    return np.asarray(table.column(name).to_numpy(), dtype=np.float64)
