"""配った予測を、**後から束ねられる数**に畳む（`docs/261219_PLAN_memory.md` §21.9 の E7）。純粋。

応募の資料に載せる「答え合わせ」の土台である。1 日・1 系統ぶんの `(ポート, 周期, 水平)` を、
**確率の値（0〜1,000。配る確率は 1,000 分の 1 刻み）ごとの件数**にする。段階の実現率・知らせの
割合・信頼度図・ECE・Brier は、どれもこの件数から**行のままの計算と同じ値**で出せるので、日を
またいで足せる（`analysis/answer_figures.py`）。

**照らし方は書き直さない。** 除外・ラベル・いまの台数は `eval/served.py` の関数をそのまま呼ぶ
（2 つ目の実装を作ると、同じモデルの Brier が 2 通り出る。開発プラン §8.5）。

**行き先を変えたときの空振り**（§21.5・表 6）は、予測の時点で分かることだけで代わりを選ぶ。選んだ
ポートの、着いた時刻の答えが無い行は、変えない場合（A）と変える場合（B）の両方から外して数える。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from bikechance_ml.baselines import persistence
from bikechance_ml.eval import served
from bikechance_ml.eval.dataset import BUCKET_LABELS, TARGETS, bucket_index
from bikechance_ml.features import exclude
from bikechance_ml.features.arrays import Bools, Float64, Int8, Int16, Int32, Int64
from bikechance_ml.features.constants import GRID_MINUTES, HORIZONS_MIN
from bikechance_ml.features.grid import Grid

#: 確率の値の数（0.000〜1.000）。
N_PROBABILITIES: Final[int] = 1001

#: 画面の確率の刻みと上限（%）。iPhone の `Forecast.swift` の `percent(of:)` と同じ。
PERCENT_STEP: Final[int] = 5
PERCENT_CEILING: Final[int] = 99

#: 画面で「ほぼ大丈夫」「余裕を持って」になる下の線（%）。`ProbabilityBand.of(percent:)` と同じ。
HIGH_PERCENT: Final[int] = 85
MIDDLE_PERCENT: Final[int] = 60

#: 行き先を変えたときを測る水平（分）。主に見せるのは 30 分先（§21.5）。
SWITCH_HORIZONS_MIN: Final[tuple[int, ...]] = (15, 30, 60)

#: 朝の場面として別に数える、着く時刻の「時」（8:00〜8:59）と、その分け方。
MORNING_HOUR: Final[int] = 8
MORNING_BY: Final[str] = "region"
_MINUTES_PER_HOUR: Final[int] = 60

#: 行き先を変えたときの、足し合わせる数の並び。
SWITCH_FIELDS: Final[tuple[str, ...]] = (
    "go",  # 向かう場面（いま 1 以上）
    "fail_stay",  # そのまま向かって空振り
    "fail_switch",  # 予報で変えて空振り（変えない場面も含む）
    "warned",  # 注意が出た（「ほぼ大丈夫」でない）場面
    "switched",  # 変えた場面
    "extra_m",  # 変えた場面で足した距離の和
    "switched_fail_stay",  # 変えた場面で、そのまま向かっていたら空振り
    "switched_fail_switch",  # 変えた場面で、変えても空振り
    "unknown",  # 代わりの答えが無く、両方から外した場面
    "no_choice",  # 注意が出たのに、代わりが無かった場面
    "no_choice_fail",  # そのうち空振り
)


def shown_percent() -> Int64:
    """確率 ×1000 の 1,001 通りが、画面で何 % になるか。**Swift と同じ順で計算する。**

    `p * 100 / 5` を四捨五入（.5 は 0 から遠い側）して 5 倍し、99 で止める。式の順を変えると、
    倍精度の端数で 0.575 や 0.825 の段が変わる（`p * 20` なら 0.575 が 60% になる）。
    """
    probability = np.arange(N_PROBABILITIES, dtype=np.float64) / served.PROBABILITY_SCALE
    steps = np.floor(probability * 100 / PERCENT_STEP + 0.5).astype(np.int64)
    return np.minimum(steps * PERCENT_STEP, PERCENT_CEILING)


#: 確率 ×1000 → 画面の % 。
SHOWN_PERCENT: Final[Int64] = shown_percent()


@dataclass(frozen=True)
class Neighbours:
    """同じ系統の、近い順のポート。**同じ距離なら番号の若い方が先**（§21.5）。

    `index[i][k]` がポート `i` の k 番目に近いポート（無ければ −1）、`distance_m` がその距離。
    """

    index: Int32
    distance_m: Float64


@dataclass(frozen=True)
class Classes:
    """ポートの分け方（地域・駅からの距離）。`of[i]` がポート `i` の番号。"""

    names: tuple[str, ...]
    of: Int64


@dataclass(frozen=True)
class SeriesTally:
    """1 つの系列（配った予測・いまのモデル・新しいモデル）の、1 日・1 系統ぶんの件数。"""

    #: `[ターゲット][水平][いまの台数の段][答え][確率 ×1000]`
    counts: Int64
    #: `[ターゲット][分け方の番号][いま 1 以上か][答え][確率 ×1000]`（水平は合わせる）
    by_class: Mapping[str, Int64]
    #: `[ターゲット][SWITCH_HORIZONS_MIN][SWITCH_FIELDS]`
    switch: Float64
    #: 朝 8 時台に着く行だけ：`[ターゲット][水平][地域の番号][いま 1 以上か][答え][確率 ×1000]`
    morning: Int64
    #: 出した予測の数（ポート × 周期 × 水平 × ターゲット。除く前）
    issued: int


@dataclass(frozen=True)
class PairTally:
    """2 つのモデルの、**両方の予測がそろった行だけ**の、ポートごとの外れの和（区間に使う）。"""

    stations: tuple[str, ...]
    #: `[ターゲット][ポート]` の行の数
    rows: Int64
    #: `[ターゲット][いま・新・持続][ポート]` の (p − y)² の和
    squared: Float64


@dataclass(frozen=True)
class HorizonRows:
    """1 つの水平・1 つのターゲットで、測る行を選ぶのに要るもの。"""

    keep: Bools
    now: Int16
    label: Int8


def horizon_rows(
    truth: served.Truth, grid: Grid, base: exclude.Excluded, horizon: int, target: int
) -> HorizonRows:
    """除外・いまの台数・答え。**どれも日次の評価と同じ関数から取る。**"""
    kept = served.target_exclusion(truth, grid, base, horizon)
    return HorizonRows(
        keep=kept.keep,
        now=served.counts_of(truth, grid, TARGETS[target]),
        label=served.label_of(truth, grid, TARGETS[target], horizon),
    )


def tally_probabilities(rows: HorizonRows, p_x1000: Int16) -> Int64:
    """`[いまの台数の段][答え][確率 ×1000]` の件数。"""
    bucket = bucket_index(rows.now[rows.keep]).astype(np.int64)
    label = rows.label[rows.keep].astype(np.int64)
    flat = (bucket * 2 + label) * N_PROBABILITIES + p_x1000[rows.keep]
    shape = (len(BUCKET_LABELS), 2, N_PROBABILITIES)
    counts = np.bincount(flat, minlength=int(np.prod(shape)))
    return np.asarray(counts, dtype=np.int64).reshape(shape)


def arriving_in(rows: HorizonRows, horizon: int, hour: int) -> HorizonRows:
    """着く時刻がその 1 時間に入る行だけ。周期は 0:00 から 5 分ごとに並んでいる。"""
    minute = np.arange(rows.keep.shape[1]) * GRID_MINUTES + horizon
    return replace(rows, keep=rows.keep & (minute // _MINUTES_PER_HOUR == hour))


def tally_classes(rows: HorizonRows, p_x1000: Int16, classes: Classes) -> Int64:
    """`[分け方の番号][いま 1 以上か][答え][確率 ×1000]` の件数。"""
    of = np.broadcast_to(classes.of[:, None], rows.keep.shape)[rows.keep]
    now = (rows.now[rows.keep] >= 1).astype(np.int64)
    label = rows.label[rows.keep].astype(np.int64)
    flat = ((of * 2 + now) * 2 + label) * N_PROBABILITIES + p_x1000[rows.keep]
    shape = (len(classes.names), 2, 2, N_PROBABILITIES)
    counts = np.bincount(flat, minlength=int(np.prod(shape)))
    return np.asarray(counts, dtype=np.int64).reshape(shape)


# ── 行き先を変えたとき ────────────────────────────────────────
@dataclass(frozen=True)
class Choice:
    """注意が出た場面で選んだ代わり。`port[i][c]` が選んだポート（無ければ −1）。"""

    port: Int32
    distance_m: Float64


def choose(warned: Bools, reliable: Bools, near: Neighbours) -> Choice:
    """近い順に見て、**予測の時点で**「ほぼ大丈夫」と出ている最初のポートを選ぶ。

    `reliable` は、予測の時点で配れていて（除外を通り）「ほぼ大丈夫」と出ている所。着いた時刻の
    答えが在るかは見ない——向かう人には分からないことなので、選び方に混ぜない。
    """
    port = np.full(warned.shape, -1, dtype=np.int32)
    distance = np.zeros(warned.shape, dtype=np.float64)
    for rank in range(near.index.shape[1]):
        candidate = near.index[:, rank]
        exists = candidate >= 0
        found = reliable[np.where(exists, candidate, 0)] & exists[:, None] & warned & (port < 0)
        rows, cycles = np.nonzero(found)
        port[rows, cycles] = candidate[rows]
        distance[rows, cycles] = near.distance_m[rows, rank]
    return Choice(port=port, distance_m=distance)


def tally_switch(rows: HorizonRows, p_x1000: Int16, servable: Bools, near: Neighbours) -> Float64:
    """1 つの水平の、行き先を変えたときの足し合わせ（`SWITCH_FIELDS` の順）。"""
    high = SHOWN_PERCENT[p_x1000] >= HIGH_PERCENT
    go = rows.keep & (rows.now >= 1)
    warned = go & ~high
    choice = choose(warned, servable & high, near)
    moved = choice.port >= 0
    at = np.where(moved, choice.port, 0)
    unknown = moved & ~np.take_along_axis(rows.keep, at, axis=0)
    fail = rows.label == 0
    fail_moved = np.where(moved, np.take_along_axis(fail, at, axis=0), fail)
    totals = {
        **_everyone(go & ~unknown, fail, fail_moved),
        **_movers(moved & ~unknown, choice, fail, fail_moved),
        "warned": (warned & ~unknown).sum(),
        "unknown": unknown.sum(),
        "no_choice": (warned & ~moved).sum(),
        "no_choice_fail": (warned & ~moved & fail).sum(),
    }
    return np.array([totals[name] for name in SWITCH_FIELDS], dtype=np.float64)


def _everyone(go: Bools, fail: Bools, fail_moved: Bools) -> dict[str, float]:
    """向かう場面すべて（変えない場面も含む）。"""
    return {
        "go": float(go.sum()),
        "fail_stay": float((go & fail).sum()),
        "fail_switch": float((go & fail_moved).sum()),
    }


def _movers(switched: Bools, choice: Choice, fail: Bools, fail_moved: Bools) -> dict[str, float]:
    """変えた場面だけ。"""
    return {
        "switched": float(switched.sum()),
        "extra_m": float(choice.distance_m[switched].sum()),
        "switched_fail_stay": float((switched & fail).sum()),
        "switched_fail_switch": float((switched & fail_moved).sum()),
    }


# ── 1 日・1 系統ぶん ──────────────────────────────────────────
def _empty_series(classes: Mapping[str, Classes]) -> SeriesTally:
    """0 で埋めた入れ物。**形はここだけで決める。**"""
    counts = (len(TARGETS), len(HORIZONS_MIN), len(BUCKET_LABELS), 2, N_PROBABILITIES)
    switch = (len(TARGETS), len(SWITCH_HORIZONS_MIN), len(SWITCH_FIELDS))
    regions = len(classes[MORNING_BY].names)
    morning = (len(TARGETS), len(HORIZONS_MIN), regions, 2, 2, N_PROBABILITIES)
    return SeriesTally(
        counts=np.zeros(counts, np.int64),
        by_class={
            name: np.zeros((len(TARGETS), len(split.names), 2, 2, N_PROBABILITIES), np.int64)
            for name, split in classes.items()
        },
        switch=np.zeros(switch, np.float64),
        morning=np.zeros(morning, np.int64),
        issued=0,
    )


def tally_series(
    one: served.Served,
    truth: served.Truth,
    grid: Grid,
    classes: Mapping[str, Classes],
    near: Neighbours,
) -> SeriesTally:
    """1 つの系列を畳む。**水平ごとに解く**（一度に載せるのは `(ポート, 周期)` だけ）。"""
    base = served.base_exclusion(truth, grid, one.present)
    empty = _empty_series(classes)
    counts, by_class, switch = empty.counts, empty.by_class, empty.switch
    issued = int(one.present.sum()) * len(HORIZONS_MIN) * len(TARGETS)
    for h, horizon in enumerate(HORIZONS_MIN):
        for t, target in enumerate(TARGETS):
            rows = horizon_rows(truth, grid, base, horizon, t)
            p_x1000 = one.p_x1000[target.name][h]
            counts[t, h] = tally_probabilities(rows, p_x1000)
            for name, split in classes.items():
                by_class[name][t] += tally_classes(rows, p_x1000, split)
            morning = arriving_in(rows, horizon, MORNING_HOUR)
            empty.morning[t, h] = tally_classes(morning, p_x1000, classes[MORNING_BY])
            if horizon in SWITCH_HORIZONS_MIN:
                pick = SWITCH_HORIZONS_MIN.index(horizon)
                switch[t, pick] = tally_switch(rows, p_x1000, base.keep, near)
    return replace(empty, issued=issued)


def tally_pair(
    old: served.Served, new: served.Served, truth: served.Truth, grid: Grid
) -> PairTally:
    """2 つのモデルを、**両方の予測がそろった行の上だけで**比べる（片方が欠けた周期は両方外す）。"""
    base = served.base_exclusion(truth, grid, old.present & new.present)
    rows = np.zeros((len(TARGETS), len(old.stations)), np.int64)
    squared = np.zeros((len(TARGETS), 3, len(old.stations)), np.float64)
    for h, horizon in enumerate(HORIZONS_MIN):
        for t, target in enumerate(TARGETS):
            one = horizon_rows(truth, grid, base, horizon, t)
            label = one.label.astype(np.float64)
            guesses = (
                served.probability_of(old, target, h),
                served.probability_of(new, target, h),
                persistence.predict(one.now),
            )
            rows[t] += one.keep.sum(axis=1)
            for series, guess in enumerate(guesses):
                squared[t, series] += np.where(one.keep, (guess - label) ** 2, 0.0).sum(axis=1)
    return PairTally(stations=old.stations, rows=rows, squared=squared)


def add_pairs(parts: Sequence[PairTally]) -> PairTally:
    """日をまたいで、ポートごとに足す。**日によってポートの並びが違う**ので、名前で合わせる。"""
    stations = tuple(sorted({name for one in parts for name in one.stations}))
    place = {name: position for position, name in enumerate(stations)}
    rows = np.zeros((len(TARGETS), len(stations)), np.int64)
    squared = np.zeros((len(TARGETS), 3, len(stations)), np.float64)
    for one in parts:
        at = np.fromiter((place[name] for name in one.stations), np.int64, len(one.stations))
        rows[:, at] += one.rows
        squared[:, :, at] += one.squared
    return PairTally(stations=stations, rows=rows, squared=squared)
