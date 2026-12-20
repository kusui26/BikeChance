"""LG の族（長いプロファイル）：**到着の枠の 84 日の集計**（開発プランの D-54）。純粋。

28 日の窓では、週末のセルが 4 日しかなく値がばらつく。84 日なら 12 日になる（計画の §16.2）。
引き方は `prof_*` とまったく同じで（到着の枠・目標の日の曜日種別。`features/build.py` の
`_profile_columns`）、**窓の長さだけが違う**。値の作り方も同じ `profile.derive` を通る。

  * `lg_p_bike`・`lg_p_dock`・`lg_mean_bikes`・`lg_rentals_per_hour`・`lg_returns_per_hour`：
    `prof_*` の同じ名前の列の 84 日版（ばらつきの列は入れない）
  * `lg_n_days`：セルに寄与した日数（無ければ 0）。**データは 09-07 からしか無い**ので、古い日の
    行では 84 日に届かない（`prof_n_days` と同じく、それが分かるようにする）

**セルが無い行は値が NaN、日数が 0**（0 で埋めない）。
"""

from typing import Final

import numpy as np

from bikechance_ml.features import profile
from bikechance_ml.features.arrays import Float32, Int64
from bikechance_ml.features.feature_sets import LONG_COLUMNS

#: 長いプロファイルの窓（日）。**28 日の 3 倍**——週末のセルが 4 日から 12 日になる。
LONG_PROFILE_DAYS: Final[int] = 84

#: LG の列 → 引く `prof_*` の値。
_SOURCES: Final[dict[str, str]] = {
    "lg_p_bike": "prof_p_bike",
    "lg_p_dock": "prof_p_dock",
    "lg_mean_bikes": "prof_mean_bikes",
    "lg_rentals_per_hour": "prof_rentals_per_hour",
    "lg_returns_per_hour": "prof_returns_per_hour",
}


def long_columns(
    long: profile.Lookup, port: Int64, target_dow: Int64, minute_of_day: Int64, h_min: Int64
) -> dict[str, Float32]:
    """LG の 6 列（`LONG_COLUMNS` の順）。`long` は 84 日のプロファイル。"""
    cells = long.take(port, target_dow, profile.target_slot(minute_of_day, h_min))
    columns = {name: cells.values[source] for name, source in _SOURCES.items()}
    columns["lg_n_days"] = np.asarray(cells.n_days, dtype=np.float32)
    return {name: np.asarray(columns[name], dtype=np.float32) for name in LONG_COLUMNS}
