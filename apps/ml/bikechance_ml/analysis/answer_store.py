"""答え合わせの、1 日・1 系統ぶんの件数の置き場（手元だけ。E7）。

**日ごとに分けて置く**ので、後から 1 日だけ作り直せて、期間の束ね方（年末年始とふだんの週・曜日）を
変えても、予測ログを読み直さなくてよい。
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

import numpy as np

from bikechance_ml.analysis.answer_tally import PairTally, SeriesTally
from bikechance_ml.features.arrays import Float64, Int64, Strings

#: 書式の版。並びを変えたら上げる（古い書きかけを、黙って混ぜない）。
FORMAT_VERSION: Final[int] = 3

#: 系列の名前：いまのモデル・新しいモデル（**どちらも、両方の予測がそろった行だけ**）・配った予測。
SERIES: Final[tuple[str, ...]] = ("old", "new", "served")

#: 分け方の名前（`SeriesTally.by_class` の鍵）。
CLASS_NAMES: Final[tuple[str, ...]] = ("region", "distance")


#: 1 つのファイルに入れる配列。
type Arrays = dict[str, Int64 | Float64 | Strings]


class StoreFormatError(ValueError):
    """置いてあるファイルの書式の版が違う。"""


@dataclass(frozen=True)
class Day:
    """1 日・1 系統ぶん。"""

    system_id: str
    day: date
    #: 日の種別（平日・土曜・年末年始など。`features/calendar.py`）
    day_type: str
    versions: Mapping[str, str]
    #: 予測ログが在った周期の数（288 が満点）
    cycles: Mapping[str, int]
    series: Mapping[str, SeriesTally]
    pair: PairTally


def path_of(root: Path, system_id: str, day: date) -> Path:
    return root / f"{day.isoformat()}_{system_id}.npz"


def _head(one: Day) -> str:
    """数でないもの（版の名前・周期の数）。1 つの JSON にして、配列と一緒に置く。"""
    head = {
        "format": FORMAT_VERSION,
        "system_id": one.system_id,
        "day": one.day.isoformat(),
        "day_type": one.day_type,
        "versions": dict(one.versions),
        "cycles": dict(one.cycles),
    }
    return json.dumps(head, ensure_ascii=False)


def _arrays(one: Day) -> Arrays:
    arrays: Arrays = {
        "head": np.array(_head(one)),
        "pair_stations": np.array(one.pair.stations),
        "pair_rows": one.pair.rows,
        "pair_squared": one.pair.squared,
    }
    for name in SERIES:
        arrays[f"{name}_counts"] = one.series[name].counts
        arrays[f"{name}_switch"] = one.series[name].switch
        arrays[f"{name}_morning"] = one.series[name].morning
        arrays[f"{name}_issued"] = np.array(one.series[name].issued, dtype=np.int64)
        arrays |= {f"{name}_{k}": one.series[name].by_class[k] for k in CLASS_NAMES}
    return arrays


def write(root: Path, one: Day) -> Path:
    """一時ファイルに書いてから名前を変える（途中で止まっても、壊れたファイルを残さない）。"""
    root.mkdir(parents=True, exist_ok=True)
    path = path_of(root, one.system_id, one.day)
    partial = path.with_suffix(".partial.npz")
    np.savez_compressed(partial, allow_pickle=False, **_arrays(one))
    return partial.replace(path)


def _series(held: Arrays, name: str) -> SeriesTally:
    return SeriesTally(
        counts=_whole(held, f"{name}_counts"),
        by_class={k: _whole(held, f"{name}_{k}") for k in CLASS_NAMES},
        switch=_real(held, f"{name}_switch"),
        morning=_whole(held, f"{name}_morning"),
        issued=int(held[f"{name}_issued"]),
    )


def _pair(held: Arrays) -> PairTally:
    return PairTally(
        stations=tuple(str(name) for name in held["pair_stations"]),
        rows=_whole(held, "pair_rows"),
        squared=_real(held, "pair_squared"),
    )


def _whole(held: Arrays, name: str) -> Int64:
    return np.asarray(held[name], dtype=np.int64)


def _real(held: Arrays, name: str) -> Float64:
    return np.asarray(held[name], dtype=np.float64)


def read(path: Path) -> Day:
    with np.load(path, allow_pickle=False) as file:
        held: Arrays = {name: file[name] for name in file.files}
    head = json.loads(str(held["head"]))
    if head["format"] != FORMAT_VERSION:
        raise StoreFormatError(f"{path.name} の書式の版が {head['format']} です")
    return Day(
        system_id=head["system_id"],
        day=date.fromisoformat(head["day"]),
        day_type=head["day_type"],
        versions=head["versions"],
        cycles=head["cycles"],
        series={name: _series(held, name) for name in SERIES},
        pair=_pair(held),
    )


def read_all(root: Path, systems: Sequence[str], days: Sequence[date]) -> tuple[Day, ...]:
    """期間ぶんを全部読む。**1 つでも欠けていれば止める**（欠けた日を黙って飛ばさない）。"""
    paths = [path_of(root, system_id, day) for day in days for system_id in systems]
    missing = [path.name for path in paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"まだ畳んでいない日があります: {', '.join(missing)}")
    return tuple(read(path) for path in paths)
