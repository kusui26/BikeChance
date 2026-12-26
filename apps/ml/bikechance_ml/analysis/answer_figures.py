"""答え合わせの表と図の数を、畳んだ件数から出す（計画 §21.8 の表 1〜6・図 1〜3）。純粋。

読むのは `analysis/answer_tally.py` の件数だけ。**確率の値ごとの件数を、重み付きの行に戻して
`eval/metrics.py` の関数に渡す**ので、ECE・信頼度図は行のままの計算と一致する（同じ値の行は
必ず同じ区間に入る）。割合はすべて 0〜1 で返し、丸めるのは書き出す側だけにする。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from bikechance_ml.analysis.answer_tally import (
    HIGH_PERCENT,
    MIDDLE_PERCENT,
    N_PROBABILITIES,
    SHOWN_PERCENT,
    SWITCH_FIELDS,
    PairTally,
)
from bikechance_ml.eval import metrics
from bikechance_ml.eval.served import PROBABILITY_SCALE
from bikechance_ml.features.arrays import Bools, Float32, Float64, Int8, Int64

#: 確率の値（0.000〜1.000）。
PROBABILITIES: Final[Float64] = np.arange(N_PROBABILITIES, dtype=np.float64) / PROBABILITY_SCALE

#: bootstrap の回数・区間・種（§21.5。**走らせる前に固定する**）。
BOOTSTRAP_DRAWS: Final[int] = 2_000
BOOTSTRAP_INTERVAL: Final[tuple[float, float]] = (0.025, 0.975)
BOOTSTRAP_SEED: Final[int] = 20_270_111

#: 一度に引く回数（ポート × 回数の行列を小さく保つ）。
_DRAW_BLOCK: Final[int] = 100


@dataclass(frozen=True)
class Score:
    """外れ（Brier）と、いまの台数だけの判断（持続。B0）に対するスキル。"""

    n: int
    brier: float
    brier_now: float
    skill: float
    ece: float
    #: 90% 以上と出したときの実現率と、そう言えた割合（開発プラン §2.4 の成功指標）
    precision_at_90: float
    coverage_at_90: float


@dataclass(frozen=True)
class Band:
    """1 つの段階を出した割合と、そのとき実際に借りられた（返せた）割合。"""

    n: int
    share: float
    realized: float


@dataclass(frozen=True)
class Bands:
    """画面どおりの 3 段階と、「いまの台数だけ」で大丈夫とみなしたとき（表 2）。"""

    high: Band
    middle: Band
    low: Band
    now: Band


@dataclass(frozen=True)
class Failed:
    """着いたら使えなかった場面**すべて**を、前もって知らせられたか（表 3）。"""

    #: 着いたら 0 だった場面の数（いま 0 の場面も含む）
    failures: int
    #: そのうち「ほぼ大丈夫」以外を出していた割合と、いまの台数が 0 だった割合
    caught: float
    caught_now: float
    #: 「ほぼ大丈夫」以外を出したときと、いまの台数が 0 のときに、本当に使えなかった割合
    flagged_failed: float
    now_failed: float


@dataclass(frozen=True)
class Warned:
    """いまは 1 以上あるのに、着いたら無かった場面を、前もって知らせられたか（表 3）。"""

    #: いま 1 以上 → 着いたら 0 の場面の数
    failures: int
    #: そのうち「ほぼ大丈夫」以外を出していた割合（いまの台数だけでは 0）
    caught: float
    #: いま 1 以上の場面のうち、注意を出した割合と、そのうち本当に無かった割合
    flagged_share: float
    flagged_failed: float
    #: いま 1 以上の場面すべてで、着いたら無かった割合（ふだん）
    base_failed: float


@dataclass(frozen=True)
class Switched:
    """行き先を変えたときの空振り（表 6）。"""

    go: int
    #: 変えた場面だけの空振り：そのまま向かう・変える
    stay_failed: float
    switch_failed: float
    #: 向かう場面すべてでならした空振り：そのまま・変える・減った割合
    all_stay_failed: float
    all_switch_failed: float
    cut: float
    switched_share: float
    extra_m: float
    #: 注意が出たのに代わりが無かった割合と、代わりの答えが無く外した数
    no_choice_share: float
    unknown: int


@dataclass(frozen=True)
class Improvement:
    """新しいモデルの、いまのモデルに対する改善と 95% の区間（ポートを単位にした bootstrap）。"""

    n: int
    brier_old: float
    brier_new: float
    brier_now: float
    improvement: float
    low: float
    high: float


# ── 件数を行に戻す ────────────────────────────────────────────
def _rows(by_label: Int64) -> tuple[Int8, Float64, Float32]:
    """`[答え][確率]` の件数を、重み付きの行（答え・確率・重み）にする。"""
    label = np.repeat(np.array([0, 1], dtype=np.int8), N_PROBABILITIES)
    weight = by_label.reshape(-1)
    held = weight > 0
    return (
        label[held],
        np.tile(PROBABILITIES, 2)[held],
        np.asarray(weight[held], dtype=np.float32),
    )


def _by_bucket(counts: Int64) -> Int64:
    """どの切り口でも `[いまの台数の段][答え][確率]` にそろえる（前の軸は足す）。"""
    return np.asarray(counts.reshape(-1, *counts.shape[-3:]).sum(axis=0), dtype=np.int64)


def ratio(part: float, whole: float) -> float:
    """割合。**分母が 0 なら NaN**（0 と書くと「悪い」と読まれる）。"""
    return part / whole if whole else float("nan")


def brier(by_label: Int64) -> float:
    """`[答え][確率]` の件数から Brier を出す（確率は 1,001 通りなので、和は正確）。"""
    missed = (by_label[0] * PROBABILITIES**2 + by_label[1] * (1 - PROBABILITIES) ** 2).sum()
    return ratio(float(missed), float(by_label.sum()))


def brier_now(by_bucket: Int64) -> float:
    """いまの台数だけの判断（1 以上なら 1、0 なら 0）の Brier ＝ 外した割合。"""
    wrong = by_bucket[1:, 0].sum() + by_bucket[0, 1].sum()
    return ratio(float(wrong), float(by_bucket.sum()))


def score(counts: Int64) -> Score:
    """1 つの切り口の成績（表 1）。"""
    by_bucket = _by_bucket(counts)
    by_label = by_bucket.sum(axis=0)
    label, probability, weight = _rows(by_label)
    decided = metrics.decision(label, probability, weight)
    own, reference = brier(by_label), brier_now(by_bucket)
    return Score(
        n=int(by_bucket.sum()),
        brier=own,
        brier_now=reference,
        skill=1 - ratio(own, reference),
        ece=metrics.ece(label, probability, weight),
        precision_at_90=float("nan") if decided.precision is None else decided.precision,
        coverage_at_90=decided.coverage,
    )


# ── 画面の段階 ────────────────────────────────────────────────
def _band(by_label: Int64, inside: Bools, total: int) -> Band:
    held = by_label[:, inside]
    n = int(held.sum())
    return Band(n=n, share=ratio(n, total), realized=ratio(float(held[1].sum()), n))


def bands(counts: Int64) -> Bands:
    """段階は**画面どおり**、5% 刻みに丸めた後の数で分ける（§21.5）。"""
    by_bucket = _by_bucket(counts)
    by_label, total = by_bucket.sum(axis=0), int(by_bucket.sum())
    high = SHOWN_PERCENT >= HIGH_PERCENT
    low = SHOWN_PERCENT < MIDDLE_PERCENT
    everything = np.ones(N_PROBABILITIES, dtype=np.bool_)
    return Bands(
        high=_band(by_label, high, total),
        middle=_band(by_label, ~high & ~low, total),
        low=_band(by_label, low, total),
        now=_band(by_bucket[1:].sum(axis=0), everything, total),
    )


def failed(counts: Int64) -> Failed:
    """使えなかった場面すべて。**いまの台数だけの判断は、いま 0 の場面を知らせたとみなす。**"""
    by_bucket = _by_bucket(counts)
    everything, now_zero = by_bucket.sum(axis=0), by_bucket[0]
    flagged = everything[:, SHOWN_PERCENT < HIGH_PERCENT]
    failures = int(everything[0].sum())
    return Failed(
        failures=failures,
        caught=ratio(float(flagged[0].sum()), failures),
        caught_now=ratio(float(now_zero[0].sum()), failures),
        flagged_failed=ratio(float(flagged[0].sum()), float(flagged.sum())),
        now_failed=ratio(float(now_zero[0].sum()), float(now_zero.sum())),
    )


def warned(counts: Int64) -> Warned:
    """いま 1 以上の行だけを見る（いまの台数だけでは、この場面を 1 つも知らせられない）。"""
    held = _by_bucket(counts)[1:].sum(axis=0)
    flagged = held[:, SHOWN_PERCENT < HIGH_PERCENT]
    failures = int(held[0].sum())
    return Warned(
        failures=failures,
        caught=ratio(float(flagged[0].sum()), failures),
        flagged_share=ratio(float(flagged.sum()), float(held.sum())),
        flagged_failed=ratio(float(flagged[0].sum()), float(flagged.sum())),
        base_failed=ratio(failures, float(held.sum())),
    )


def reliability(counts: Int64) -> tuple[metrics.ReliabilityBin, ...]:
    """信頼度図の点（等幅 20。図のための刻み）。"""
    return metrics.reliability(*_rows(_by_bucket(counts).sum(axis=0)))


def switched(totals: Float64) -> Switched:
    """`SWITCH_FIELDS` の順に足した数から、表 6 の 1 行を作る。"""
    v = dict(zip(SWITCH_FIELDS, (float(x) for x in totals), strict=True))
    all_stay = ratio(v["fail_stay"], v["go"])
    all_switch = ratio(v["fail_switch"], v["go"])
    return Switched(
        go=int(v["go"]),
        stay_failed=ratio(v["switched_fail_stay"], v["switched"]),
        switch_failed=ratio(v["switched_fail_switch"], v["switched"]),
        all_stay_failed=all_stay,
        all_switch_failed=all_switch,
        cut=1 - ratio(all_switch, all_stay),
        switched_share=ratio(v["switched"], v["go"]),
        extra_m=ratio(v["extra_m"], v["switched"]),
        no_choice_share=ratio(v["no_choice"], v["warned"]),
        unknown=int(v["unknown"]),
    )


# ── 2 つのモデルの差 ──────────────────────────────────────────
def _drawn_sums(squared: Float64, rng: np.random.Generator) -> Float64:
    """ポートを引き直したときの、いま・新しいモデルの外れの和。`[回][2]`。

    引いた回数（多項分布）を重みにして足す。**同じ引きを 2 つのモデルに使う**（対の比べ）。
    """
    n = squared.shape[1]
    blocks = [
        rng.multinomial(n, np.full(n, 1 / n), size=_DRAW_BLOCK) @ squared[:2].T
        for _ in range(BOOTSTRAP_DRAWS // _DRAW_BLOCK)
    ]
    return np.concatenate(blocks)


def improvement(systems: Sequence[PairTally], targets: Sequence[int]) -> Improvement:
    """改善 ＝ 1 − Brier(新) ÷ Brier(いま)。**区間は系統ごとにポートを引き直す**（§21.5）。"""
    chosen = list(targets)
    squared = [one.squared[chosen].sum(axis=0) for one in systems]
    n = sum(int(one.rows[chosen].sum()) for one in systems)
    old, new, now = (sum(float(one[k].sum()) for one in squared) for k in range(3))
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    drawn = np.sum([_drawn_sums(one, rng) for one in squared], axis=0)
    low, high = np.quantile(1 - drawn[:, 1] / drawn[:, 0], BOOTSTRAP_INTERVAL)
    return Improvement(
        n=n,
        brier_old=ratio(old, n),
        brier_new=ratio(new, n),
        brier_now=ratio(now, n),
        improvement=1 - ratio(new, old),
        low=float(low),
        high=float(high),
    )
