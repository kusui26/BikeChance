"""応募の資料に載せる答え合わせを走らせる（計画 §21.9 の E7）。**読むだけ。**

計画は `docs/261219_PLAN_memory.md`。手元の Mac で走らせる（1 日・2 系統で 2 分前後）。
Storage と DB は読むだけで、書くのは `--out` の下だけ。**定時では走らせない。**

    set -a; . ./.env; set +a; cd apps/ml
    python -m bikechance_ml.analysis.answer_check day --date 2026-12-30 \\
        --old composite-v1-20261227 --new composite-v1-contest-20261227 \\
        --classes .cache/answer/classes.csv --out .cache/answer
    python -m bikechance_ml.analysis.answer_check report \\
        --from 2026-12-30 --to 2027-01-10 --cache .cache/answer --out .cache/answer/report.json

**`day` は、日次の評価と突き合わせてから書く**：版・系統・ターゲット・水平・いまの台数の段ごとの
件数と Brier が `model_daily_metrics` と一致しなければ止める（同じモデルの Brier を 2 通り
出さない）。

**「配った予測」は、その周期に配信中だった版**である。1/4 の朝に切り替えたら `--switched-at` に
その時刻を渡す。切り替えの前の周期はいまのモデル、後の周期は新しいモデルを数える。
"""

import argparse
import csv
import json
import math
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Final, Protocol

import numpy as np

from bikechance_ml.analysis import answer_report, answer_store
from bikechance_ml.analysis.answer_tally import (
    Classes,
    Neighbours,
    SeriesTally,
    tally_pair,
    tally_series,
)
from bikechance_ml.config import read_storage_config
from bikechance_ml.eval import served
from bikechance_ml.eval.dataset import TARGETS
from bikechance_ml.eval.slices import ALL
from bikechance_ml.features.arrays import Float64, Int64
from bikechance_ml.features.calendar import day_type
from bikechance_ml.features.constants import (
    GRID_MINUTES,
    GRID_POINTS_PER_DAY,
    HORIZONS_MIN,
    LOOKAHEAD_HOURS,
)
from bikechance_ml.features.grid import Grid, build_grid, day_start
from bikechance_ml.features.reference import StationAttributeRow
from bikechance_ml.io.supabase import open_storage
from bikechance_ml.jobs import evaluate
from bikechance_ml.jobs.build_features import SYSTEM_IDS
from bikechance_ml.jobs.drop_cells import DailyMetric

#: 代わりのポートを探す範囲（m）。アプリの行程チェックと同じ（`TRIP_ALTERNATIVE_RADIUS_M`）。
ALTERNATIVE_RADIUS_M: Final[float] = 400.0

#: 地球の半径（m）。`packages/shared` の距離の計算と同じ値。
EARTH_RADIUS_M: Final[float] = 6_371_000.0

#: 分け方の名前（計画 §21.4）。**どこにも入らないポートは「不明」に数える**（黙って外さない）。
REGIONS: Final[tuple[str, ...]] = ("東京 23 区", "首都圏のほか", "関西", "東海", "そのほか", "不明")
DISTANCES: Final[tuple[str, ...]] = ("300 m 未満", "300〜800 m", "800 m〜2 km", "2 km 以上", "不明")

#: 日次の評価との差の上限。**書くときに小数 8 桁に丸め、読む口は有効 6 桁で返す**ので、その
#: 2 つの丸めぶんだけ許す（12/23 の実測で、件数はすべて一致した）。
BRIER_RELATIVE_TOLERANCE: Final[float] = 5.1e-6
BRIER_ABSOLUTE_TOLERANCE: Final[float] = 5.1e-9


class MismatchError(RuntimeError):
    """畳んだ件数が、日次の評価と一致しない。**一致しない数は書かない。**"""


class CheckPort(evaluate.EvaluatePort, Protocol):
    """読むのに使う口（日次の評価の読む口に、3 つ足す）。"""

    def list_station_attributes(self, system_id: str) -> tuple[StationAttributeRow, ...]: ...

    def list_daily_metrics(
        self, versions: Sequence[str], first: date, last: date
    ) -> tuple[DailyMetric, ...]: ...

    def list_holidays(self) -> tuple[date, ...]: ...


@dataclass(frozen=True)
class Request:
    """1 日ぶんの頼みごと。"""

    day: date
    old: str
    new: str
    #: 新しいモデルに切り替えた時刻（切り替えていなければ None）
    switched_at: datetime | None
    classes: Path
    out: Path


# ── ポートの分け方と近所 ──────────────────────────────────────
def read_classes(path: Path) -> dict[tuple[str, str], tuple[str, str]]:
    """`system_id,station_id,region,distance` の表。作り方は `analysis/station_classes.py`。"""
    with path.open(encoding="utf-8", newline="") as handle:
        return {
            (row["system_id"], row["station_id"]): (row["region"], row["distance"])
            for row in csv.DictReader(handle)
        }


def classes_of(
    table: Mapping[tuple[str, str], tuple[str, str]], system_id: str, stations: Sequence[str]
) -> dict[str, Classes]:
    """ログに現れた順に、番号を振る。**表に無いポートは「不明」。**"""
    unknown = (REGIONS[-1], DISTANCES[-1])
    found = [table.get((system_id, name), unknown) for name in stations]
    return {
        "region": Classes(REGIONS, np.array([REGIONS.index(one[0]) for one in found], np.int64)),
        "distance": Classes(
            DISTANCES, np.array([DISTANCES.index(one[1]) for one in found], np.int64)
        ),
    }


def neighbours_of(rows: Sequence[StationAttributeRow], stations: Sequence[str]) -> Neighbours:
    """400 m 以内の同じ系統のポートを、近い順に。座標の無いポートは近所を持たない。"""
    place = {row.station_id: (row.lat, row.lon) for row in rows if row.lat is not None}
    points = np.radians(np.array([place.get(n, (np.nan, np.nan)) for n in stations], np.float64))
    near = [_near_one(points, i) for i in range(len(stations))]
    width = max(1, max((len(index) for index, _ in near), default=1))
    index = np.full((len(stations), width), -1, dtype=np.int32)
    distance_m = np.zeros((len(stations), width), dtype=np.float64)
    for i, (found, metres) in enumerate(near):
        index[i, : len(found)], distance_m[i, : len(found)] = found, metres
    return Neighbours(index=index, distance_m=distance_m)


def _near_one(points: Float64, i: int) -> tuple[Int64, Float64]:
    """1 つのポートの近所。先に緯度で絞ってから、球面の距離を測る。"""
    lat, lon = points[i]
    reach = ALTERNATIVE_RADIUS_M / EARTH_RADIUS_M
    with np.errstate(invalid="ignore"):
        close = np.flatnonzero(np.abs(points[:, 0] - lat) <= reach)
    close = close[close != i]
    half = (points[close] - (lat, lon)) / 2
    chord = (
        np.sin(half[:, 0]) ** 2 + np.cos(lat) * np.cos(points[close, 0]) * np.sin(half[:, 1]) ** 2
    )
    metres = 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(chord))
    inside = metres <= ALTERNATIVE_RADIUS_M
    order = np.lexsort((close[inside], metres[inside]))
    return close[inside][order], metres[inside][order]


# ── 配った予測 ────────────────────────────────────────────────
def switch_cycle(day: date, switched_at: datetime | None) -> int:
    """新しいモデルを配り始めた周期の番号。前の日までは 288（1 つも無い）、翌日からは 0。"""
    if switched_at is None:
        return GRID_POINTS_PER_DAY
    minutes = (switched_at - day_start(day)).total_seconds() / 60
    return min(GRID_POINTS_PER_DAY, max(0, math.ceil(minutes / GRID_MINUTES)))


def splice(old: served.Served, new: served.Served, cycle: int) -> served.Served:
    """`cycle` より前はいまのモデル、後は新しいモデル。"""
    present = np.concatenate([old.present[:, :cycle], new.present[:, cycle:]], axis=1)
    p_x1000 = {
        target.name: np.concatenate(
            [old.p_x1000[target.name][:, :, :cycle], new.p_x1000[target.name][:, :, cycle:]], axis=2
        )
        for target in TARGETS
    }
    return replace(old, model_version="served", present=present, p_x1000=p_x1000)


# ── 日次の評価との突き合わせ ──────────────────────────────────
def check_against(
    tally: SeriesTally, rows: Sequence[DailyMetric], system_id: str, version: str
) -> int:
    """件数と Brier を、`model_daily_metrics` の行ごとに照らす。照らした行の数を返す。"""
    mine = [one for one in rows if one.system_id == system_id and one.model_version == version]
    if not mine:
        raise MismatchError(f"{system_id} の {version} の日次の評価が無い（まだ走っていない？）")
    names = [target.name for target in TARGETS]
    for one in mine:
        cell = tally.counts[names.index(one.target), HORIZONS_MIN.index(one.h_min)]
        n, value = answer_report.cell_score(cell, one.bucket)
        if n != one.n or not _same_brier(value, one.brier):
            raise MismatchError(
                f"{system_id} {version} {one.target} {one.h_min} 分 {one.bucket}："
                f"件数 {n:,} と {one.n:,}、Brier {value:.8f} と {one.brier:.8f}"
            )
    counted, stored = int(tally.counts.sum()), sum(one.n for one in mine if one.bucket == ALL)
    if counted != stored:  # 表の側に無い水平があると、行ごとの照らし合わせでは気づけない
        raise MismatchError(f"{system_id} {version}：件数の和 {counted:,} と {stored:,}")
    return len(mine)


def _same_brier(mine: float, stored: float) -> bool:
    return math.isclose(
        mine, stored, rel_tol=BRIER_RELATIVE_TOLERANCE, abs_tol=BRIER_ABSOLUTE_TOLERANCE
    )


# ── 1 日ぶん ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Loaded:
    """1 系統ぶんの、読んだもの。"""

    stations: tuple[str, ...]
    truth: served.Truth
    old: served.Served
    new: served.Served


def load(port: CheckPort, system_id: str, request: Request, grid: Grid) -> Loaded:
    """予測ログと実測を読み、2 つのモデルを同じポートの並びに載せる。"""
    versions = (request.old, request.new)
    read = evaluate.read_logs(port, system_id, request.day).logs
    logs = {v: [one for one in read if one.model_version == v] for v in versions}
    stations = evaluate.station_keys([one for v in versions for one in logs[v]])
    keys = [(system_id, name) for name in stations]
    truth = served.to_truth(evaluate.read_observations(port, system_id, request.day), keys, grid)
    old, new = (evaluate.to_served(system_id, v, request.day, stations, logs[v]) for v in versions)
    return Loaded(stations=stations, truth=truth, old=old, new=new)


@dataclass(frozen=True)
class Folded:
    """畳んだ系列。"""

    #: それぞれのモデルが出した行すべて（日次の評価と照らすのに使う）
    own: Mapping[str, SeriesTally]
    #: 2 つのモデルの比べ。**両方の予測がそろった行だけ**（計画 §21.5）
    shared: Mapping[str, SeriesTally]
    #: 配った予測（入れ替えた時刻の前は old、後は new）
    served: SeriesTally

    @property
    def series(self) -> dict[str, SeriesTally]:
        return {**self.shared, "served": self.served}


type Fold = Callable[[served.Served], SeriesTally]


def fold_series(held: Loaded, request: Request, fold: Fold) -> Folded:
    """2 つのモデルと「配った予測」を畳む。"""
    own = {"old": fold(held.old), "new": fold(held.new)}
    return Folded(own, fold_shared(held, own, fold), fold_served(held, request, own, fold))


def fold_shared(held: Loaded, own: Mapping[str, SeriesTally], fold: Fold) -> dict[str, SeriesTally]:
    """両方がそろった行だけ。欠けが無ければ、畳み直さない。"""
    both = held.old.present & held.new.present
    return {
        name: own[name] if np.array_equal(one.present, both) else fold(replace(one, present=both))
        for name, one in (("old", held.old), ("new", held.new))
    }


def fold_served(
    held: Loaded, request: Request, own: Mapping[str, SeriesTally], fold: Fold
) -> SeriesTally:
    cycle = switch_cycle(request.day, request.switched_at)
    if cycle in (0, GRID_POINTS_PER_DAY):
        return own["new" if cycle == 0 else "old"]
    return fold(splice(held.old, held.new, cycle))


def tally_day(
    port: CheckPort, system_id: str, request: Request, grid: Grid
) -> tuple[answer_store.Day, Mapping[str, SeriesTally]]:
    """1 系統を畳む。**2 つ目は、日次の評価と照らすための、版ごとの行すべて。**"""
    held = load(port, system_id, request, grid)
    splits = classes_of(read_classes(request.classes), system_id, held.stations)
    near = neighbours_of(port.list_station_attributes(system_id), held.stations)

    def fold(one: served.Served) -> SeriesTally:
        return tally_series(one, held.truth, grid, splits, near)

    folded = fold_series(held, request, fold)
    day = answer_store.Day(
        system_id=system_id,
        day=request.day,
        day_type=day_type(request.day, frozenset(port.list_holidays())),
        versions={"old": request.old, "new": request.new},
        cycles={"old": held.old.n_cycles, "new": held.new.n_cycles},
        series=folded.series,
        pair=tally_pair(held.old, held.new, held.truth, grid),
    )
    return day, folded.own


def run_day(port: CheckPort, request: Request) -> None:
    """両系統を畳み、日次の評価と一致したものだけを書く。"""
    grid = build_grid(request.day, evaluate.LOOKBACK_HOURS, LOOKAHEAD_HOURS)
    metrics = port.list_daily_metrics((request.old, request.new), request.day, request.day)
    for system_id in SYSTEM_IDS:
        began = time.monotonic()
        one, own = tally_day(port, system_id, request, grid)
        checked = sum(
            check_against(own[name], metrics, system_id, version)
            for name, version in one.versions.items()
        )
        path = answer_store.write(request.out, one)
        print(
            f"{request.day} {system_id}：日次の評価の {checked} 行と一致。{path.name}"
            f"（{time.monotonic() - began:.0f} 秒）",
            flush=True,
        )


# ── 口 ────────────────────────────────────────────────────────
def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    day = commands.add_parser("day", help="1 日ぶんを畳み、日次の評価と照らして書く")
    day.add_argument("--date", type=date.fromisoformat, required=True)
    day.add_argument("--old", required=True, help="いまのモデルの版")
    day.add_argument("--new", required=True, help="新しいモデルの版")
    day.add_argument("--switched-at", type=datetime.fromisoformat, default=None)
    day.add_argument("--classes", type=Path, required=True, help="地域と駅からの距離の表")
    day.add_argument("--out", type=Path, required=True)
    report = commands.add_parser("report", help="期間を束ねて、表と図の数を書く")
    report.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    report.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    report.add_argument("--cache", type=Path, required=True, help="day の --out")
    report.add_argument("--out", type=Path, required=True, help="書く先（.json）")
    return parser.parse_args(argv)


def days_in(first: date, last: date) -> tuple[date, ...]:
    """両端を含む日の並び。"""
    return tuple(first + timedelta(days=k) for k in range((last - first).days + 1))


def run(argv: Sequence[str] | None = None) -> int:
    options = _arguments(argv)
    if options.command == "report":
        days = answer_store.read_all(
            options.cache, SYSTEM_IDS, days_in(options.first, options.last)
        )
        body = answer_report.build(days)
        options.out.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"書きました: {options.out}（{len(days)} 日・系統）")
        return 0
    if options.switched_at is not None and options.switched_at.tzinfo is None:
        raise ValueError("--switched-at にはタイムゾーンを付けてください（+09:00）")
    request = Request(
        options.date, options.old, options.new, options.switched_at, options.classes, options.out
    )
    with open_storage(read_storage_config()) as port:
        run_day(port, request)
    return 0


if __name__ == "__main__":
    sys.exit(run())
