"""FL の族（流れ）：**いまから到着までに、ポートで何台動くかの見込み**（開発プランの D-54）。純粋。

森はいまの台数と到着の枠のふだんの値を見ているが、**その間に何台動くか**を知らない。
木は「いまの台数に、率 × 時間を枠ごとに積む」足し算を作るのが苦手なので、ここで作って渡す
（計画の §16.2）。源は **28 日のプロファイル**（`prof_*` と同じ版。基準の日の前日まで）。

  * `fl_mean_bikes_now`：いまの枠のふだんの台数（いまのセルの `prof_mean_bikes`）
  * `fl_dev_now`：いまの台数との差（`bikes − fl_mean_bikes_now`）
  * `fl_drift`：到着の枠のふだんの台数との差（到着のセルの平均 − いまのセルの平均）
  * `fl_rent_h`・`fl_ret_h`：**いまの枠の次から到着の枠まで**（両端は `(s0, s1]`）の貸出・返却の
    見込み。枠ごとに「1 時間あたりの件数」（`prof_rentals_per_hour`・`prof_returns_per_hour`）に
    1 枠の時間（0.25 時間）を掛けて足す
  * `fl_net_h`：正味（`fl_ret_h − fl_rent_h`。返却が多ければ正）
  * `fl_exp_bikes`・`fl_exp_docks`：到着の台数と空きの見込み（`bikes + 正味`・`docks − 正味`。
    0 で止める）。**単調制約 +1**（自転車・返却。いまの `bikes`・`docks` と同じ理屈）

**セルの決め方**（`prof_*` と同じ規則）
  * いまの枠は `s0 = minute // 15`（基準の日の曜日種別）
  * 到着の枠は通しの番号 `s1 = (minute + h) // 15`。**96 以上なら翌日**で、目標の日の曜日種別
    （`target_dow_type`）の `s1 − 96` を引く（`profile.target_slot`）
  * 流れの枠 `k`（`s0 < k ≤ s1`）も同じ：96 未満なら基準の日、96 以上なら目標の日

**欠け**（0 で埋めて「動かない」と言わない）
  * いまのセルが無い：`fl_mean_bikes_now`・`fl_dev_now`・`fl_drift` は NaN。到着のセルが無くても
    `fl_drift` は NaN
  * 流れの枠のセルが無い：その枠は 0 として足す（28 日のうち、その枠に記録が無い）
  * **いまのセルも流れの枠のセルも 1 つも無い行は、流れと見込みの 5 列を NaN にする**（新しい
    ポートなど、何も知らない）。水平が短くいまの枠を出ない行は、いまのセルがあれば流れが 0

**時間の順に float64 で足す。** 推論も同じ関数を通るので、学習と推論でビット単位で同じになる
（計画の §16.4 のゴールデン）。
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final

import numpy as np

from bikechance_ml.features import profile
from bikechance_ml.features.arrays import Bools, Float32, Float64, Int64
from bikechance_ml.features.constants import HORIZONS_MIN
from bikechance_ml.features.feature_sets import FLOW_COLUMNS
from bikechance_ml.features.grid import jst_date, jst_minute_of_day

#: 1 枠の時間（時間）。率（1 時間あたり）に掛けて、1 枠ぶんの件数にする。
SLOT_HOURS: Final[float] = profile.SLOT_MINUTES / 60


@dataclass(frozen=True)
class FlowRows:
    """FL の列を作る行の鍵。**ポートの番号はプロファイルを引く並び**（`DayProfiles.ports`）。"""

    port: Int64
    #: 基準の日の曜日種別（`DOW_TYPE_ORDER` の番号）
    dow: Int64
    #: 目標の日の曜日種別（日をまたがなければ基準の日と同じ）
    target_dow: Int64
    minute_of_day: Int64
    h_min: Int64
    bikes: Float64
    docks: Float64


@dataclass(frozen=True)
class Flow:
    """流れの枠の和（行ごと）。**`seen` は足した枠のうち、セルが在った数。**"""

    rentals: Float64
    returns: Float64
    seen: Int64


def flow_columns(short: profile.Lookup, rows: FlowRows) -> dict[str, Float32]:
    """FL の 8 列（`FLOW_COLUMNS` の順）。`short` は 28 日のプロファイル。"""
    now = short.take(rows.port, rows.dow, now_slot(rows.minute_of_day))
    end = short.take(
        rows.port, rows.target_dow, profile.target_slot(rows.minute_of_day, rows.h_min)
    )
    now_mean = _float64(now.values["prof_mean_bikes"])
    flow = flow_between(short, rows)
    known = (now.n_days > 0) | (flow.seen > 0)
    net = _known_only(flow.returns - flow.rentals, known)
    columns = {
        "fl_mean_bikes_now": now_mean,
        "fl_dev_now": rows.bikes - now_mean,
        "fl_drift": _float64(end.values["prof_mean_bikes"]) - now_mean,
        "fl_net_h": net,
        "fl_rent_h": _known_only(flow.rentals, known),
        "fl_ret_h": _known_only(flow.returns, known),
        "fl_exp_bikes": np.maximum(rows.bikes + net, 0.0),
        "fl_exp_docks": np.maximum(rows.docks - net, 0.0),
    }
    return {name: np.asarray(columns[name], dtype=np.float32) for name in FLOW_COLUMNS}


def flow_cells(at: datetime, holidays: frozenset[date]) -> tuple[tuple[str, int], ...]:
    """基準時刻 `at` の推論で、FL の列が引くセル `(曜日種別, 枠)`（昇順）。

    **いまの枠から、いちばん遠い到着の枠まで**（`flow_columns` が引く範囲と同じ）。水平は最長
    180 分なので 13 枠で、96 枠目からは翌日の曜日種別になる。`prof_*` が引く到着の枠
    （`profile.serving_cells`）は、この中に入っている。
    """
    day, minute = jst_date(at), jst_minute_of_day(at)
    kinds = tuple(profile.day_dow_type(day + timedelta(days=ahead), holidays) for ahead in range(2))
    slots = range(
        minute // profile.SLOT_MINUTES,
        (minute + max(HORIZONS_MIN)) // profile.SLOT_MINUTES + 1,
    )
    return tuple(
        sorted(
            (kinds[slot // profile.SLOTS_PER_DAY], slot % profile.SLOTS_PER_DAY) for slot in slots
        )
    )


def now_slot(minute_of_day: Int64) -> Int64:
    """いまの枠（0〜95）。"""
    return np.asarray(minute_of_day // profile.SLOT_MINUTES, dtype=np.int64)


def end_slot(minute_of_day: Int64, h_min: Int64) -> Int64:
    """到着の枠の**通しの番号**（翌日なら 96 以上）。"""
    return np.asarray((minute_of_day + h_min) // profile.SLOT_MINUTES, dtype=np.int64)


def flow_between(short: profile.Lookup, rows: FlowRows) -> Flow:
    """いまの枠の次から到着の枠まで（`(s0, s1]`）の貸出・返却の見込み。**時間の順に足す。**

    `step` 番目の枠（`s0 + step`）を、全行いっしょに引く。その行の枠の数（`s1 − s0`）を
    越えた行には足さない。最長の水平（180 分）でも 12 枠である。
    """
    first = now_slot(rows.minute_of_day)
    steps = end_slot(rows.minute_of_day, rows.h_min) - first
    rentals = np.zeros(first.size, dtype=np.float64)
    returns = np.zeros(first.size, dtype=np.float64)
    seen = np.zeros(first.size, dtype=np.int64)
    for step in range(1, int(steps.max(initial=0)) + 1):
        cells = _step_cells(short, rows, first + step)
        found = (cells.n_days > 0) & (step <= steps)
        rentals += _rate(cells, "prof_rentals_per_hour", found)
        returns += _rate(cells, "prof_returns_per_hour", found)
        seen += found
    return Flow(rentals=rentals, returns=returns, seen=seen)


def _step_cells(short: profile.Lookup, rows: FlowRows, slot: Int64) -> profile.Cells:
    """通しの枠 `slot` のセル。**96 以上は翌日**（目標の日の曜日種別の `slot − 96`）。"""
    tomorrow = slot >= profile.SLOTS_PER_DAY
    dow = np.where(tomorrow, rows.target_dow, rows.dow)
    return short.take(rows.port, dow, slot % profile.SLOTS_PER_DAY)


def _rate(cells: profile.Cells, name: str, found: Bools) -> Float64:
    """1 枠ぶんの件数（率 × 0.25 時間）。**セルの無い枠と、足さない行は 0。**"""
    return np.where(found, _float64(cells.values[name]) * SLOT_HOURS, 0.0)


def _known_only(values: Float64, known: Bools) -> Float64:
    """何も知らない行（セルが 1 つも無い）は NaN。"""
    return np.where(known, values, np.nan)


def _float64(values: Float32) -> Float64:
    return np.asarray(values, dtype=np.float64)
