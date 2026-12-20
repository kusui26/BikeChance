"""学習の窓の調べの比べ（`docs/261219_PLAN_memory.md` §4.5〜§4.7・§15〜§17）。**計算だけ。**

読み書きは `analysis/window_study.py`、表と文は `analysis/study_report.py` が持つ。

**比べるのは腕どうし。** 同じ折りの腕は、同じ検証の行を同じ並びで持つ
（`eval/prediction_table.py`）。比べる前に、鍵・答え・重み・台数・雨の列が全部同じかを
確かめる。門の相手（B3）の確率も同じでなければならない。B3 は学習の最後の 7 日で
当てはめるので、どの腕でも同じになるはずである（§4.4）。

**主な数は、2 系統 × 2 ターゲットを合わせた重み付き Brier**（§4.5）。行 i・ターゲット t の
重み w と誤差 (p − y) の 2 乗の積を足し、重みの和で割る。改善は (B_A0 − B_腕) ÷ B_A0。
切り口（日・系統 × ターゲット・バケツ・水平・夕方〜夜 × 雨）も同じ式で、行を絞るだけ。

**判定の規則は、ここにある定数がすべて**（§4.6。走らせる前に固定する。MEM-05）。
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields
from datetime import date, timedelta
from fractions import Fraction
from typing import Final

import numpy as np
import pyarrow as pa

from bikechance_ml.eval import metrics, rain_bands, slices
from bikechance_ml.eval.dataset import BUCKET_LABELS, TARGETS, bucket_index
from bikechance_ml.eval.metrics import ReliabilityBin
from bikechance_ml.eval.prediction_table import (
    CANDIDATE,
    KEY_COLUMNS,
    RAIN_COLUMN,
    REFERENCE,
    facts_of,
)
from bikechance_ml.features.arrays import Float32, Float64, Int16, Int64
from bikechance_ml.features.constants import HORIZONS_MIN
from bikechance_ml.models.artifact import LightGbmArtifact
from bikechance_ml.models.forest import Forest

# ── 判定の規則（§4.6。**走らせる前に固定する**）──────────────────
#: 規則 1：全体の改善の下限（+0.5%）。
IMPROVEMENT_MIN: Final[float] = 0.005
#: 規則 1・段 2・段 3：雑音（A0s と A0 の差）の何倍を「差がある」とするか。
NOISE_MULTIPLE: Final[float] = 2.0
#: 規則 2：A0 より良い日の割合の下限（14 日のうち 10 日。3 折りなら 21 日のうち 15 日）。
DAY_SHARE_MIN: Final[Fraction] = Fraction(5, 7)
#: 規則 3：弱い所の改善の下限（バケツ 0〜2 は −0.3%、夕方〜夜 × 雨は −0.5%。D-51 と同じ）。
BUCKET_FLOOR: Final[float] = -0.003
EVENING_RAIN_FLOOR: Final[float] = -0.005
#: 段 2（Q2）：β に選ぶのは、改善が段 1 の最良の何割以上の腕か。
SHARE_OF_BEST: Final[float] = 0.8
#: 段 2（Q3）：列ごとの作りの差の上限（±0.1%）と、時間の比の上限。
COL_WISE_LIMIT: Final[float] = 0.001
COL_WISE_TIME_RATIO: Final[float] = 1.5
#: 信頼度図の区間（等幅。§4.5）。
RELIABILITY_BINS: Final[int] = 10
#: 腕どうしの B3 の確率の差の許容（float32 で持つので、同じ計算なら 0 になる）。
B3_TOLERANCE: Final[float] = 1e-6

#: 判定の名前。
PASS: Final[str] = "PASS"
SPLIT: Final[str] = "SPLIT"
FAIL: Final[str] = "FAIL"
INCOMPLETE: Final[str] = "INCOMPLETE"

#: 主の折り（§4.1）と、割れたときに決める折り。
MAIN_FOLDS: Final[tuple[str, ...]] = ("F1", "F2")
TIEBREAK_FOLD: Final[str] = "F3"
#: 3 折りのときに満たさなければならない折りの数。
FOLDS_NEEDED_OF_THREE: Final[int] = 2

# ── 切り口 ────────────────────────────────────────────────────
OVERALL: Final[str] = "overall"
DAY: Final[str] = "day"
SYSTEM_TARGET: Final[str] = "system_target"
BUCKET: Final[str] = "bucket"
HORIZON: Final[str] = "horizon"
EVENING: Final[str] = "evening"
ALL_ROWS: Final[str] = "all"
EVENING_RAIN: Final[str] = "rain"
EVENING_DRY: Final[str] = "dry"

#: 規則 3 で見る弱い所と、その下限。
WEAK_FLOORS: Final[Mapping[tuple[str, str], float]] = {
    **{(BUCKET, label): BUCKET_FLOOR for label in BUCKET_LABELS[:3]},
    (EVENING, EVENING_RAIN): EVENING_RAIN_FLOOR,
}

#: 共有する列（腕どうしで全部同じでなければならない）。
SHARED_COLUMNS: Final[tuple[str, ...]] = (
    *KEY_COLUMNS,
    "dow_type",
    "weight",
    *(one.label for one in TARGETS),
    *(one.counts for one in TARGETS),
    RAIN_COLUMN,
)

_EPOCH: Final[date] = date(1970, 1, 1)


class MisalignedArmsError(ValueError):
    """同じ折りの腕なのに、検証の行が違う。**違う行どうしで比べない。**"""


class ReferenceDriftError(ValueError):
    """同じ折りの腕なのに、門の相手（B3）の確率が違う。**比べる相手が揃っていない。**"""


class BaselineDaysError(ValueError):
    """同じ折りの腕なのに、B3 を当てはめた日が違う。**それでは B3 の確率も揃わない。**"""


# ── 検証の行 ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Grouping:
    """切り口の 1 つの軸。行を、**ターゲットごとの番号**で札に割り振る。

    番号が `len(labels)` の行は、どの札にも入らない（夕方〜夜でない行など）。
    """

    name: str
    labels: tuple[str, ...]
    keys: Mapping[str, Int64]


@dataclass(frozen=True)
class Frame:
    """1 つの折りの検証の行。**どの腕でも同じ**（`refuse_misaligned` で確かめる）。"""

    weight: Float64
    answers: Mapping[str, Float64]
    groupings: tuple[Grouping, ...]
    #: 切り口 → 札ごとの重みの和（2 ターゲットぶん）
    weights: Mapping[str, Float64]


def frame_of(table: pa.Table) -> Frame:
    """基準の腕の表から、検証の行を作る。"""
    weight = _float64(table, "weight")
    answers = {one.name: _float64(table, one.label) for one in TARGETS}
    groupings = groupings_of(table)
    return Frame(weight, answers, groupings, sums_of(groupings, dict.fromkeys(answers, weight)))


def groupings_of(table: pa.Table) -> tuple[Grouping, ...]:
    """切り口（§4.5）。**全体・日・系統 × ターゲット・バケツ・水平・夕方〜夜 × 雨。**"""
    rows = table.num_rows
    return (
        Grouping(OVERALL, (ALL_ROWS,), _same(np.zeros(rows, dtype=np.int64))),
        _by_day(table),
        _by_system_target(table),
        _by_bucket(table),
        _by_horizon(table),
        _by_evening(table),
    )


def _same(keys: Int64) -> dict[str, Int64]:
    return {one.name: keys for one in TARGETS}


def _by_day(table: pa.Table) -> Grouping:
    offsets = np.asarray(table.column("day").cast(pa.int32()).to_numpy(), dtype=np.int64)
    present, index = np.unique(offsets, return_inverse=True)
    labels = tuple((_EPOCH + timedelta(days=int(one))).isoformat() for one in present)
    return Grouping(DAY, labels, _same(np.asarray(index, dtype=np.int64)))


def _by_system_target(table: pa.Table) -> Grouping:
    """系統 × ターゲット。**ターゲットごとに札をずらす**（同じ行が 2 つの札に入る）。"""
    codes, words = _dictionary(table, "system")
    labels = tuple(f"{word}/{one.name}" for one in TARGETS for word in words)
    keys = {one.name: codes + slot * len(words) for slot, one in enumerate(TARGETS)}
    return Grouping(SYSTEM_TARGET, labels, keys)


def _by_bucket(table: pa.Table) -> Grouping:
    """**ターゲットの台数で**バケツに割る（自転車は台数、返却は空き。`eval/slices.by_bucket`）。"""
    keys = {
        one.name: np.asarray(bucket_index(_int16(table, one.counts)), dtype=np.int64)
        for one in TARGETS
    }
    return Grouping(BUCKET, BUCKET_LABELS, keys)


def _by_horizon(table: pa.Table) -> Grouping:
    horizons = np.asarray(HORIZONS_MIN, dtype=np.int64)
    seen = _int16(table, "h_min").astype(np.int64)
    slots = np.searchsorted(horizons, seen)
    if not bool(np.all(horizons[np.minimum(slots, len(horizons) - 1)] == seen)):
        raise ValueError(
            f"知らない水平があります: {sorted(set(seen.tolist()) - set(HORIZONS_MIN))}"
        )
    return Grouping(HORIZON, tuple(str(one) for one in HORIZONS_MIN), _same(slots))


def _by_evening(table: pa.Table) -> Grouping:
    """**夕方〜夜（到着 16 時以降）× 雨・雨なし**（D-51 の切り口。`eval/rain_bands.py`）。"""
    hour = slices.hour_of_arrival(_int16(table, "minute_of_day"), _int16(table, "h_min"))
    evening = np.asarray(hour >= rain_bands.EVENING_START_HOUR, dtype=np.bool_)
    rain = rain_bands.rain_classes(_float64(table, RAIN_COLUMN))
    wet, dry = evening & rain[rain_bands.RAIN], evening & rain[rain_bands.DRY]
    keys = np.select([wet, dry], [0, 1], default=2).astype(np.int64)
    return Grouping(EVENING, (EVENING_RAIN, EVENING_DRY), _same(keys))


def sums_of(groupings: Sequence[Grouping], values: Mapping[str, Float64]) -> dict[str, Float64]:
    """切り口ごと・札ごとの和（ターゲットを足し合わせる）。"""
    return {one.name: _grouped(one, values) for one in groupings}


def _grouped(grouping: Grouping, values: Mapping[str, Float64]) -> Float64:
    size = len(grouping.labels) + 1
    parts = [
        np.bincount(grouping.keys[target], weights=values[target], minlength=size)
        for target in values
    ]
    return np.asarray(np.sum(parts, axis=0)[: len(grouping.labels)], dtype=np.float64)


# ── 1 つの腕 ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Scores:
    """1 つの腕の、切り口 → 札 → 重み付き Brier。**重みの無い札は入れない。**"""

    brier: Mapping[str, Mapping[str, float]]

    def at(self, grouping: str, label: str = ALL_ROWS) -> float | None:
        return self.brier.get(grouping, {}).get(label)


def scores_of(frame: Frame, probability: Mapping[str, Float32]) -> Scores:
    """確率（ターゲット → 行）から、切り口ごとの Brier を作る。"""
    errors = {
        target: frame.weight * np.square(probability[target].astype(np.float64) - answers)
        for target, answers in frame.answers.items()
    }
    summed = sums_of(frame.groupings, errors)
    return Scores({one.name: _ratios(one, summed, frame.weights) for one in frame.groupings})


def _ratios(
    grouping: Grouping, numerators: Mapping[str, Float64], denominators: Mapping[str, Float64]
) -> dict[str, float]:
    pairs = zip(numerators[grouping.name], denominators[grouping.name], strict=True)
    return {
        label: float(top / bottom)
        for label, (top, bottom) in zip(grouping.labels, pairs, strict=True)
        if bottom > 0
    }


def gain(arm: Scores, reference: Scores, grouping: str = OVERALL, label: str = ALL_ROWS) -> float:
    """**基準に対する改善**（正なら良い）。札が無ければ 0（比べられない所で差を作らない）。"""
    ours, theirs = arm.at(grouping, label), reference.at(grouping, label)
    if ours is None or theirs is None or theirs <= 0:
        return 0.0
    return (theirs - ours) / theirs


def gains(arm: Scores, reference: Scores) -> dict[str, dict[str, float]]:
    """切り口 → 札 → 改善。**両方にある札だけ。**"""
    return {
        name: {
            label: gain(arm, reference, name, label)
            for label in by_label
            if arm.at(name, label) is not None
        }
        for name, by_label in reference.brier.items()
    }


@dataclass(frozen=True)
class Probabilities:
    """1 つの腕の確率。**候補（森）と門の相手（B3）**。ターゲット → 行。"""

    candidate: Mapping[str, Float32]
    reference: Mapping[str, Float32]


def probabilities_of(table: pa.Table) -> Probabilities:
    """メタデータの役割で列を引く。**候補はちょうど 1 つ**（どの腕も 70:0.15 だけ。§4.4）。"""
    roles = _column_roles(table)
    return Probabilities(
        candidate=_role_columns(table, roles, CANDIDATE),
        reference=_role_columns(table, roles, REFERENCE),
    )


def _column_roles(table: pa.Table) -> dict[str, tuple[str, str]]:
    """列 → （役割、ターゲット）。"""
    described = _mapping(facts_of(table).get("columns"), "columns")
    return {
        name: (_text(_mapping(one, name).get("role")), _text(_mapping(one, name).get("target")))
        for name, one in described.items()
    }


def _role_columns(
    table: pa.Table, roles: Mapping[str, tuple[str, str]], role: str
) -> dict[str, Float32]:
    chosen = {target: name for name, (kind, target) in roles.items() if kind == role}
    by_target = [target for _, (kind, target) in roles.items() if kind == role]
    if sorted(chosen) != sorted(one.name for one in TARGETS) or len(by_target) != len(TARGETS):
        raise ValueError(f"役割 {role} の列がターゲットごとに 1 つずつありません: {sorted(roles)}")
    return {target: _float32(table, name) for target, name in chosen.items()}


def refuse_misaligned(reference: pa.Table, other: pa.Table, label: str) -> None:
    """**同じ折りの腕は、同じ検証の行を同じ並びで持つ。** 1 列でも違えば止める。"""
    missing = [name for name in SHARED_COLUMNS if name not in other.column_names]
    differing = missing or [
        name for name in SHARED_COLUMNS if not same_column(reference, other, name)
    ]
    if differing:
        raise MisalignedArmsError(f"{label} の検証の行が基準の腕と違います: {differing}")


def same_column(ours: pa.Table, theirs: pa.Table, name: str) -> bool:
    """列が同じか。**浮動小数は NaN どうしを同じとみなす**（Arrow の `equals` は NaN を違うとする。
    雨の列は、天気の無い行が NaN である）。
    """
    left, right = ours.column(name), theirs.column(name)
    if not pa.types.is_floating(left.type):
        return bool(left.equals(right))
    return left.type == right.type and bool(
        np.array_equal(_float64(ours, name), _float64(theirs, name), equal_nan=True)
    )


def reference_gap(ours: Probabilities, theirs: Probabilities) -> float:
    """**B3 の確率の差の最大。** 腕どうしで同じ B3 になっているかを見る。"""
    return max(
        float(np.max(np.abs(ours.reference[t] - theirs.reference[t]), initial=0.0))
        for t in ours.reference
    )


def refuse_other_baseline_days(
    reference: Mapping[str, object], other: Mapping[str, object], label: str
) -> None:
    """**B3 を当てはめた日**（予測の表の素性の `baseline`）が、基準の腕と同じか。

    B0〜B3 は学習の最後の 7 日（暦日）の行だけで当てはめる（`harness.run`）。どの腕の学習の
    日にもその 7 日がそっくり入れば揃う（§4.1・§4.2 の腕はみなそう）。学習が 7 日に満たない
    腕では腕ごとに変わり、B3 の確率も揃わない。**確率の差より先に見て、原因を名指しする。**
    """
    ours, theirs = reference.get("baseline"), other.get("baseline")
    if ours != theirs:
        raise BaselineDaysError(
            f"{label} の B3 を当てはめた日が基準の腕と違います: {theirs} と {ours}"
            "（学習の最後の 7 日が腕で違う）"
        )


def refuse_reference_drift(gap: float, label: str) -> None:
    if gap > B3_TOLERANCE:
        raise ReferenceDriftError(
            f"{label} の B3 の確率が基準の腕と {gap:.3e} 違います（許容 {B3_TOLERANCE:.0e}）"
        )


def reliability_of(
    frame: Frame, probability: Mapping[str, Float32]
) -> dict[str, tuple[ReliabilityBin, ...]]:
    """ターゲットごとの信頼度図（等幅 10 区間。系統はまとめる）。"""
    return {
        target: metrics.reliability(
            answers.astype(np.int8),
            probability[target].astype(np.float64),
            frame.weight.astype(np.float32),
            bins=RELIABILITY_BINS,
        )
        for target, answers in frame.answers.items()
    }


def reliability_gap(bins: Sequence[ReliabilityBin]) -> float:
    """信頼度図から出す ECE（等幅）。**合否には使わない**（合否は本番の ECE。規則 4）。"""
    return metrics.gap_of(tuple(bins), sum(one.weight for one in bins))


# ── 判定（§4.6）────────────────────────────────────────────────
@dataclass(frozen=True)
class FoldCheck:
    """1 つの折りでの、段 1 の規則 1・3・4（規則 2 は折りをまたいで数える）。"""

    fold: str
    improvement: float
    noise: float
    better_days: int
    days: int
    #: （切り口、札）→ 改善。**検証の行に無い札は入らない**（雨の無い週など）
    weak: Mapping[tuple[str, str], float]
    ece_passes: bool

    @property
    def threshold(self) -> float:
        return max(IMPROVEMENT_MIN, NOISE_MULTIPLE * self.noise)

    @property
    def rule1(self) -> bool:
        return self.improvement >= self.threshold

    @property
    def rule3(self) -> bool:
        return all(value >= WEAK_FLOORS[where] for where, value in self.weak.items())

    @property
    def passes(self) -> bool:
        return self.rule1 and self.rule3 and self.ece_passes


def fold_check(
    fold: str, arm: Scores, reference: Scores, noise_arm: Scores, ece_passes: bool
) -> FoldCheck:
    """1 つの折りで、腕を基準（A0）と比べる。**雑音は A0s と A0 の差**（全体）。"""
    by_day = gains(arm, reference).get(DAY, {})
    weak = {
        where: gain(arm, reference, *where) for where in WEAK_FLOORS if arm.at(*where) is not None
    }
    return FoldCheck(
        fold=fold,
        improvement=gain(arm, reference),
        noise=abs(gain(noise_arm, reference)),
        better_days=sum(1 for value in by_day.values() if value > 0),
        days=len(by_day),
        weak=weak,
        ece_passes=ece_passes,
    )


@dataclass(frozen=True)
class Verdict:
    """1 つの腕の段 1 の判定（§4.6）。**2 折りなら両方、3 折りなら 2 つ以上**で満たす。"""

    arm: str
    checks: tuple[FoldCheck, ...]

    @property
    def better_days(self) -> int:
        return sum(one.better_days for one in self.checks)

    @property
    def days(self) -> int:
        return sum(one.days for one in self.checks)

    @property
    def days_needed(self) -> int:
        return math.ceil(DAY_SHARE_MIN * self.days)

    @property
    def rule2(self) -> bool:
        return self.days > 0 and self.better_days >= self.days_needed

    @property
    def mean_improvement(self) -> float:
        main = [one.improvement for one in self.checks if one.fold in MAIN_FOLDS]
        return sum(main) / len(main) if main else 0.0

    @property
    def outcome(self) -> str:
        return outcome_of(tuple(one.fold for one in self.checks), self.passing, self.rule2)

    @property
    def passing(self) -> int:
        return sum(1 for one in self.checks if one.passes)


def outcome_of(folds: Sequence[str], passing: int, rule2: bool) -> str:
    """**2 折り**：両方で満たし規則 2 も満たせば PASS、片方だけ・規則 2 だけ外れたら SPLIT。
    **3 折り**（割れたあと F3 を足した）：2 つ以上で満たし規則 2 も満たせば PASS、ほかは FAIL。
    """
    if not set(MAIN_FOLDS) <= set(folds):
        return INCOMPLETE
    if TIEBREAK_FOLD in folds:
        return PASS if passing >= FOLDS_NEEDED_OF_THREE and rule2 else FAIL
    if passing == len(MAIN_FOLDS) and rule2:
        return PASS
    return SPLIT if passing >= 1 else FAIL


def significant(arm: Scores, base: Scores, noise: float) -> bool:
    """**雑音の 2 倍以上良い。** 段 2 の形の選び方と段 3 で使う。"""
    return gain(arm, base) >= NOISE_MULTIPLE * noise


# ── 段 2（Q2）：形を選ぶ ────────────────────────────────────
#: 段 2 の形の記号（計画 §4.6・§7 の表）。**ガンマは ASCII の y に紛れるので、文字の名前で書く。**
FORM_SMALL: Final[str] = "\N{GREEK SMALL LETTER BETA}"
FORM_LARGE: Final[str] = "\N{GREEK SMALL LETTER GAMMA}"
FORM_LARGER: Final[str] = "\N{GREEK SMALL LETTER DELTA}"
FORM_NONE: Final[str] = "—"
#: **まだ選べない**（要る腕の判定がそろっていない）。選ばないと決めた `FORM_NONE` とは違う。
FORM_PENDING: Final[str] = "未定"

#: 段 1 の腕と、予算ごとの薄める腕（§4.6 の表）。
STAGE1_ARMS: Final[tuple[str, ...]] = ("A5", "A1")
SMALL_BUDGET_ARMS: Final[tuple[str, str]] = ("T19u", "T19e")
LARGE_BUDGET_ARMS: Final[tuple[str, str]] = ("T38u", "T38e")
WINDOW_ARM: Final[str] = "A5"
ALL_DAYS_ARM: Final[str] = "A1"
THINNED_ARMS: Final[tuple[str, ...]] = (*SMALL_BUDGET_ARMS, *LARGE_BUDGET_ARMS)
#: 段 1 の腕は **PASS か FAIL** で決まる（割れは F3 で決める。§4.6）。
STAGE1_SETTLED: Final[frozenset[str]] = frozenset({PASS, FAIL})
#: 薄める腕は**主の 2 折りがそろえば**決まる（割れは満たさない側。F3 は選んだ形にだけ足す。§5.5）。
THINNED_SETTLED: Final[frozenset[str]] = frozenset({PASS, FAIL, SPLIT})


@dataclass(frozen=True)
class FormChoice:
    """段 2 の答え。`form` は `FORM_` で始まる定数のどれか（未定の `FORM_PENDING` を含む）。"""

    form: str
    arm: str | None
    best_gain: float | None
    reason: str


#: 1 つの折りの腕の点（腕 → 点）と、折りごとの雑音。
type FoldScores = Mapping[str, Mapping[str, Scores]]


def prefer(simple: str, other: str, scores: FoldScores, noise: Mapping[str, float]) -> str:
    """**簡単な方を選ぶ。** 他方が主の折りのどれでも雑音の 2 倍以上良いときだけ、他方。

    u と e なら u（全日を同じ重さで見るので約束が単純）。T38 と A5 なら T38（同じ行数で、
    より多くの日・季節・祝日を見られる）。§4.6。
    """
    better = all(
        significant(scores[fold][other], scores[fold][simple], noise[fold]) for fold in MAIN_FOLDS
    )
    return other if better else simple


def choose_form(
    verdicts: Mapping[str, Verdict], scores: FoldScores, noise: Mapping[str, float]
) -> FormChoice:
    """§4.6 の段 2 の表。**要る腕の判定がそろうまで選ばない**（段 1 だけの比べで形を言わない）。"""
    waiting = unsettled(verdicts, STAGE1_ARMS, STAGE1_SETTLED)
    if waiting:
        return FormChoice(FORM_PENDING, None, None, f"段 1 の判定を待つ（{waiting}）")
    passed = {name for name, one in verdicts.items() if one.outcome == PASS}
    stage1 = [name for name in STAGE1_ARMS if name in passed]
    if not stage1:
        return FormChoice(FORM_NONE, None, None, "段 1（A5・A1）を満たす腕が無いので、形を選ばない")
    best = max(verdicts[name].mean_improvement for name in stage1)
    waiting = unsettled(verdicts, THINNED_ARMS, THINNED_SETTLED)
    if waiting:
        return FormChoice(FORM_PENDING, None, best, f"段 2 の判定を待つ（{waiting}）")
    return _form_of(verdicts, passed, best, scores, noise)


def unsettled(
    verdicts: Mapping[str, Verdict], names: Sequence[str], settled: frozenset[str]
) -> str:
    """**まだ決まっていない腕**と、いまの判定（走っていなければ「まだ」）。みな決まれば空。"""
    return "・".join(
        f"{name} {verdicts[name].outcome if name in verdicts else 'まだ'}"
        for name in names
        if name not in verdicts or verdicts[name].outcome not in settled
    )


def _form_of(
    verdicts: Mapping[str, Verdict],
    passed: set[str],
    best: float,
    scores: FoldScores,
    noise: Mapping[str, float],
) -> FormChoice:
    """要る腕がそろった後の選び方。**予算の小さい形から見る**（1,920 万行、3,800 万行の順）。"""
    small = [
        name
        for name in SMALL_BUDGET_ARMS
        if name in passed and verdicts[name].mean_improvement >= SHARE_OF_BEST * best
    ]
    if small:
        return FormChoice(FORM_SMALL, _pick(small, scores, noise), best, "予算 1,920 万行で全日")
    return _larger_form(passed, best, scores, noise)


def _larger_form(
    passed: set[str], best: float, scores: FoldScores, noise: Mapping[str, float]
) -> FormChoice:
    large = [name for name in LARGE_BUDGET_ARMS if name in passed]
    if large:
        chosen = _pick(large, scores, noise)
        if WINDOW_ARM in passed:
            chosen = prefer(chosen, WINDOW_ARM, scores, noise)
        return FormChoice(FORM_LARGE, chosen, best, "予算 3,800 万行")
    if WINDOW_ARM in passed:
        return FormChoice(FORM_LARGE, WINDOW_ARM, best, "予算 3,800 万行（窓に上限を置く形）")
    return FormChoice(
        FORM_LARGER, ALL_DAYS_ARM, best, "予算をもっと大きく（T38・A5 は満たさず、A1 が満たす）"
    )


def _pick(names: Sequence[str], scores: FoldScores, noise: Mapping[str, float]) -> str:
    """u と e の両方が満たせば `prefer(u, e)`。片方だけならそれ。"""
    if len(names) == 1:
        return names[0]
    return prefer(names[0], names[1], scores, noise)


# ── 段 2（Q3）：列ごとの作り ──────────────────────────────────
#: Q3 で見る所（全体・バケツ 0〜2・夕方〜夜 × 雨）。
COL_WISE_SLICES: Final[tuple[tuple[str, str], ...]] = ((OVERALL, ALL_ROWS), *WEAK_FLOORS)


@dataclass(frozen=True)
class ColWiseCheck:
    """1 つの折りの Q3。**差が雑音の内（2 倍まで）で、かつ ±0.1% の内**。時間は 1.5 倍まで。"""

    fold: str
    #: （切り口、札）→（C0 の改善、雑音）
    gaps: Mapping[tuple[str, str], tuple[float, float]]
    time_ratio: float | None

    @property
    def within(self) -> bool:
        return all(
            abs(gap) <= min(NOISE_MULTIPLE * noise, COL_WISE_LIMIT)
            for gap, noise in self.gaps.values()
        )

    @property
    def fast_enough(self) -> bool:
        return self.time_ratio is not None and self.time_ratio <= COL_WISE_TIME_RATIO

    @property
    def passes(self) -> bool:
        return self.within and self.fast_enough


def col_wise_check(
    fold: str, arm: Scores, reference: Scores, noise_arm: Scores, time_ratio: float | None
) -> ColWiseCheck:
    gaps = {
        where: (gain(arm, reference, *where), abs(gain(noise_arm, reference, *where)))
        for where in COL_WISE_SLICES
        if reference.at(*where) is not None
    }
    return ColWiseCheck(fold, gaps, time_ratio)


# ── 段 3（Q4）──────────────────────────────────────────────────
@dataclass(frozen=True)
class ColWise:
    """Q3 の答え。**F1・F2 のそれぞれで**満たせば、L6 を使ってよい（§4.6）。"""

    checks: tuple[ColWiseCheck, ...]

    @property
    def lacking(self) -> tuple[str, ...]:
        """まだ比べられない主の折り（C0・A0・A0s のどれかが済んでいない）。"""
        have = {one.fold for one in self.checks}
        return tuple(fold for fold in MAIN_FOLDS if fold not in have)

    @property
    def passes(self) -> bool:
        """**主の折りがそろい、どれでも満たす**ときだけ（片方の折りでは使ってよいと言わない）。"""
        return not self.lacking and all(one.passes for one in self.checks)


@dataclass(frozen=True)
class LaterStart:
    """A3（10-05 から）か A1+（09-07 から）を、A1 と比べた答え。"""

    arm: str
    #: 判定に要る折り（A3 は F1・F2、A1+ は F1）
    folds: tuple[str, ...]
    #: 折り → （A1 に対する改善、雑音）。**走っていない折りは入らない**
    by_fold: Mapping[str, tuple[float, float]]

    @property
    def complete(self) -> bool:
        return set(self.folds) <= set(self.by_fold)

    @property
    def adopted(self) -> bool:
        """**要る折りのどれでも、A1 より雑音の 2 倍以上良い**ときだけ採る。"""
        return self.complete and all(
            value >= NOISE_MULTIPLE * noise for value, noise in self.by_fold.values()
        )


def later_start(
    arm: str, scores: FoldScores, noise: Mapping[str, float], folds: Sequence[str]
) -> LaterStart:
    usable = [
        fold for fold in folds if fold in noise and {arm, ALL_DAYS_ARM} <= set(scores.get(fold, {}))
    ]
    by_fold = {
        fold: (gain(scores[fold][arm], scores[fold][ALL_DAYS_ARM]), noise[fold]) for fold in usable
    }
    return LaterStart(arm, tuple(folds), by_fold)


# ── 段 F（§16.3）：足す列の族 ─────────────────────────────────
# 規則 1〜4 は段 1 と同じ（`fold_check`・`Verdict`。基準は A0、雑音は A0s。線は +0.5%）。
#: 段 F の腕。**並びは簡単な順**（FL は表を足さない → LG → FLG）。
FAMILY_ARMS: Final[tuple[str, ...]] = ("FL", "LG", "FLG")
#: 2 折りの平均の改善が、満たすものの最大の何割以上なら、簡単な方を選ぶか。
FAMILY_SHARE_OF_BEST: Final[float] = 0.8
#: 単調制約の確かめ：FLG と、足した制約を外した FLG−。
CONSTRAINED_ARM: Final[str] = "FLG"
UNCONSTRAINED_ARM: Final[str] = "FLG-"
#: 段 F の腕は**主の 2 折りがそろえば**決まる（割れは満たさない側。F3 は走らせない）。
FAMILY_SETTLED: Final[frozenset[str]] = frozenset({PASS, FAIL, SPLIT})


@dataclass(frozen=True)
class FamilyChoice:
    """段 F の答え。**`arm` が None で `pending` でなければ、v4 のまま**（§18.6）。"""

    arm: str | None
    pending: bool
    best_gain: float | None
    reason: str


def choose_family(verdicts: Mapping[str, Verdict]) -> FamilyChoice:
    """§16.3 の判定。**満たす族のうち、平均の改善が最良の 8 割以上で、いちばん簡単なもの。**"""
    waiting = unsettled(verdicts, FAMILY_ARMS, FAMILY_SETTLED)
    if waiting:
        return FamilyChoice(None, True, None, f"段 F の判定を待つ（{waiting}）")
    passed = [name for name in FAMILY_ARMS if verdicts[name].outcome == PASS]
    if not passed:
        return FamilyChoice(None, False, None, "FL・LG・FLG のどれも満たさないので、v4 のまま")
    best = max(verdicts[name].mean_improvement for name in passed)
    chosen = next(
        name for name in passed if verdicts[name].mean_improvement >= FAMILY_SHARE_OF_BEST * best
    )
    reason = (
        f"満たす族（{'・'.join(passed)}）のうち、平均の改善が最良（{best:+.3%}）の 8 割以上で、"
        "いちばん簡単なもの（FL → LG → FLG の順）"
    )
    return FamilyChoice(chosen, False, best, reason)


@dataclass(frozen=True)
class ConstraintChoice:
    """足した単調制約を外すか（§16.3）。**F1・F2 の両方で、FLG− が FLG より雑音の 2 倍以上
    良いときだけ外す。** 折りがそろうまでは決めない（`drop` が None）。
    """

    #: 折り → （FLG に対する FLG− の改善、雑音）
    by_fold: Mapping[str, tuple[float, float]]

    @property
    def drop(self) -> bool | None:
        if not set(MAIN_FOLDS) <= set(self.by_fold):
            return None
        return all(value >= NOISE_MULTIPLE * noise for value, noise in self.by_fold.values())


def choose_constraints(scores: FoldScores, noise: Mapping[str, float]) -> ConstraintChoice:
    pair = {CONSTRAINED_ARM, UNCONSTRAINED_ARM}
    usable = [fold for fold in MAIN_FOLDS if fold in noise and pair <= set(scores.get(fold, {}))]
    return ConstraintChoice(
        {
            fold: (
                gain(scores[fold][UNCONSTRAINED_ARM], scores[fold][CONSTRAINED_ARM]),
                noise[fold],
            )
            for fold in usable
        }
    )


# ── 段 G（§17.2）：森のつまみ ─────────────────────────────────
#: 段 G の基準（G1 ＝ A1 と v5）と雑音（G1s）。
KNOB_BASE_ARM: Final[str] = "G1"
KNOB_NOISE_ARM: Final[str] = "G1s"
#: つまみの腕と、改善の下限（G1 に対して）。**費用の無い G2 は低く、推論の費用が増える G3・G4 は
#: 高くした**（§17.2 の「線の決め方」）。
KNOB_FLOORS: Final[Mapping[str, float]] = {"G2": 0.001, "G3": 0.002, "G4": 0.003}
KNOB_ARMS: Final[tuple[str, ...]] = tuple(KNOB_FLOORS)
#: G3（葉 255）は、検証の行を予測する時間が G1 の何倍までか（同じ機械・同じスレッド）。
LEAVES_ARM: Final[str] = "G3"
LEAVES_TIME_RATIO: Final[float] = 1.15
#: G4（100 本）は予算の承認が要る。**CHAL-05 で承認済み**（2026-12-21。規則を満たせば入れてよい）。
TREES_ARM: Final[str] = "G4"
TREES_BUDGET_APPROVED: Final[bool] = True
#: 2 つ以上通ったときに走らせる、組み合わせの腕（`study_arms.ARMS` の G5-*）。
COMBINED_ARMS: Final[Mapping[frozenset[str], str]] = {
    frozenset({"G2", "G3"}): "G5-23",
    frozenset({"G2", "G4"}): "G5-24",
    frozenset({"G3", "G4"}): "G5-34",
    frozenset({"G2", "G3", "G4"}): "G5-234",
}


@dataclass(frozen=True)
class KnobCheck:
    """1 つの折りの、つまみの規則（§17.2）。**守り**は §15.2 の 2〜4（バケツ・雨の夜・ECE）。"""

    fold: str
    improvement: float
    noise: float
    floor: float
    #: （切り口、札）→ G1 に対する改善。**検証の行に無い札は入らない**
    weak: Mapping[tuple[str, str], float]
    ece_passes: bool
    #: 予測の時間の比（G1 に対して）。G3 だけが見る
    time_ratio: float | None = None
    needs_time: bool = False

    @property
    def threshold(self) -> float:
        return max(self.floor, NOISE_MULTIPLE * self.noise)

    @property
    def gains_enough(self) -> bool:
        return self.improvement >= self.threshold

    @property
    def guarded(self) -> bool:
        weak = all(value >= WEAK_FLOORS[where] for where, value in self.weak.items())
        return weak and self.ece_passes

    @property
    def fast_enough(self) -> bool:
        if not self.needs_time:
            return True
        return self.time_ratio is not None and self.time_ratio <= LEAVES_TIME_RATIO

    @property
    def passes(self) -> bool:
        return self.gains_enough and self.guarded and self.fast_enough


def knob_check(
    fold: str,
    arm: str,
    scores: Mapping[str, Scores],
    ece_passes: bool,
    time_ratio: float | None = None,
) -> KnobCheck:
    """1 つの折りで、つまみの腕を G1 と比べる。**雑音は G1s と G1 の差**（全体）。"""
    ours, base = scores[arm], scores[KNOB_BASE_ARM]
    weak = {where: gain(ours, base, *where) for where in WEAK_FLOORS if ours.at(*where) is not None}
    return KnobCheck(
        fold=fold,
        improvement=gain(ours, base),
        noise=abs(gain(scores[KNOB_NOISE_ARM], base)),
        floor=KNOB_FLOORS[arm],
        weak=weak,
        ece_passes=ece_passes,
        time_ratio=time_ratio,
        needs_time=arm == LEAVES_ARM,
    )


@dataclass(frozen=True)
class KnobVerdict:
    """つまみの判定。**F1・F2 の両方で満たし**、G4 は予算の承認もあるときだけ PASS。"""

    arm: str
    checks: tuple[KnobCheck, ...]

    @property
    def complete(self) -> bool:
        return set(MAIN_FOLDS) <= {one.fold for one in self.checks}

    @property
    def approved(self) -> bool:
        return self.arm != TREES_ARM or TREES_BUDGET_APPROVED

    @property
    def outcome(self) -> str:
        if not self.complete:
            return INCOMPLETE
        return PASS if self.approved and all(one.passes for one in self.checks) else FAIL

    @property
    def mean_improvement(self) -> float:
        return (
            sum(one.improvement for one in self.checks) / len(self.checks) if self.checks else 0.0
        )


@dataclass(frozen=True)
class KnobChoice:
    """段 G の答え。`chosen` は G1（つまみを入れない）・つまみの腕・G5 のどれか。"""

    passed: tuple[str, ...]
    #: 2 つ以上通ったときの組み合わせの腕（走らせる回）
    combined: str | None
    chosen: str | None
    pending: bool
    reason: str


def choose_knobs(
    verdicts: Mapping[str, KnobVerdict], scores: FoldScores, noise: Mapping[str, float]
) -> KnobChoice:
    """§17.2 の判定。**2 つ以上通ったら G5 を走らせ、G5 が最良より −noise_G 以上なら G5。**"""
    waiting = [arm for arm in KNOB_ARMS if arm not in verdicts or not verdicts[arm].complete]
    if waiting:
        return KnobChoice((), None, None, True, f"段 G の判定を待つ（{'・'.join(waiting)}）")
    passed = tuple(arm for arm in KNOB_ARMS if verdicts[arm].outcome == PASS)
    if not passed:
        return KnobChoice((), None, KNOB_BASE_ARM, False, "どのつまみも満たさないので、G1 のまま")
    best = max(passed, key=lambda arm: verdicts[arm].mean_improvement)
    if len(passed) == 1:
        return KnobChoice(passed, None, best, False, f"満たすつまみは {best} だけ")
    return _combined_choice(passed, best, scores, noise)


def _combined_choice(
    passed: tuple[str, ...], best: str, scores: FoldScores, noise: Mapping[str, float]
) -> KnobChoice:
    combined = COMBINED_ARMS[frozenset(passed)]
    if not all(fold in noise and combined in scores.get(fold, {}) for fold in MAIN_FOLDS):
        reason = f"{combined} を F1・F2 で走らせる（--only F1/{combined},F2/{combined}）"
        return KnobChoice(passed, combined, None, True, reason)
    keeps = all(
        gain(scores[fold][combined], scores[fold][best]) >= -noise[fold] for fold in MAIN_FOLDS
    )
    chosen = combined if keeps else best
    reason = f"{combined} は最良の {best} より −noise_G 以上{'' if keeps else 'に届かない'}"
    return KnobChoice(passed, combined, chosen, False, reason)


# ── Q7（§15.2）：全日の行は、直近 28 日より悪くないか ──────────
#: 段 F の族 → （全日の腕、直近 28 日の腕）。族が無ければ段 1 の A1 と A0（v4）で見る。
ROWS_PAIRS: Final[Mapping[str | None, tuple[str, str]]] = {
    "FLG": ("G1", "FLG"),
    "FL": ("G1-FL", "FL"),
    "LG": ("G1-LG", "LG"),
    None: ("A1", "A0"),
}


@dataclass(frozen=True)
class RowsCheck:
    """1 つの折りの Q7（§15.2 の規則 1〜4）。改善は全日の腕の、直近 28 日の腕に対する値。"""

    fold: str
    improvement: float
    noise: float
    weak: Mapping[tuple[str, str], float]
    ece_passes: bool

    @property
    def passes(self) -> bool:
        weak = all(value >= WEAK_FLOORS[where] for where, value in self.weak.items())
        return self.improvement >= -self.noise and weak and self.ece_passes


@dataclass(frozen=True)
class RowsChoice:
    """Q7 の答え。**F1・F2 の両方で満たせば全日（A1）**、満たさなければ直近 28 日と雨の夜。"""

    pair: tuple[str, str]
    checks: tuple[RowsCheck, ...]

    @property
    def complete(self) -> bool:
        return set(MAIN_FOLDS) <= {one.fold for one in self.checks}

    @property
    def all_days(self) -> bool | None:
        return all(one.passes for one in self.checks) if self.complete else None


def rows_check(
    fold: str, pair: tuple[str, str], scores: Mapping[str, Scores], noise: float, ece_passes: bool
) -> RowsCheck:
    ours, theirs = scores[pair[0]], scores[pair[1]]
    weak = {
        where: gain(ours, theirs, *where) for where in WEAK_FLOORS if ours.at(*where) is not None
    }
    return RowsCheck(fold, gain(ours, theirs), noise, weak, ece_passes)


# ── R0（§4.7）：木の構造の突き合わせ ───────────────────────────
#: 値ではなく形を決める欄。**ここが 1 つでも違えば、違う森である。**
STRUCTURE_FIELDS: Final[tuple[str, ...]] = tuple(
    one.name for one in fields(Forest) if one.init and one.name not in ("threshold", "value")
)


@dataclass(frozen=True)
class ForestGap:
    """2 つの森の違い。**形が同じなら、閾値と葉の値の差の最大も出す。**"""

    target: str
    differing: tuple[str, ...]
    threshold_gap: float | None
    value_gap: float | None

    @property
    def same_structure(self) -> bool:
        return not self.differing

    @property
    def identical(self) -> bool:
        return self.same_structure and self.threshold_gap == 0.0 and self.value_gap == 0.0


def forest_gap(target: str, ours: Forest, theirs: Forest) -> ForestGap:
    differing = tuple(
        name
        for name in STRUCTURE_FIELDS
        if not np.array_equal(getattr(ours, name), getattr(theirs, name))
    )
    if differing:
        return ForestGap(target, differing, None, None)
    return ForestGap(
        target,
        (),
        _largest_gap(ours.threshold, theirs.threshold),
        _largest_gap(ours.value, theirs.value),
    )


def _largest_gap(ours: Float64, theirs: Float64) -> float | None:
    """差の最大。**NaN どうし・同じ無限大は同じ**とみなす（葉の閾値は NaN を持つ）。

    片方だけが NaN か無限大なら、差は無限大とする（比べられない値が違う）。
    """
    if ours.shape != theirs.shape:
        return None
    same = (ours == theirs) | (np.isnan(ours) & np.isnan(theirs))
    if bool(np.all(same)):
        return 0.0
    with np.errstate(invalid="ignore"):
        gaps = np.abs(ours[~same] - theirs[~same])
    return float(np.max(np.where(np.isfinite(gaps), gaps, np.inf)))


# ── 表から読む小さな道具 ────────────────────────────────────
def _float64(table: pa.Table, name: str) -> Float64:
    return np.asarray(table.column(name).to_numpy(), dtype=np.float64)


def _float32(table: pa.Table, name: str) -> Float32:
    return np.asarray(table.column(name).to_numpy(), dtype=np.float32)


def _int16(table: pa.Table, name: str) -> Int16:
    return np.asarray(table.column(name).to_numpy(), dtype=np.int16)


def _dictionary(table: pa.Table, name: str) -> tuple[Int64, tuple[str, ...]]:
    """辞書の列の番号と語。**辞書でなければ辞書にする**（並びは出た順）。"""
    column = table.column(name).combine_chunks()
    encoded = column if isinstance(column, pa.DictionaryArray) else column.dictionary_encode()
    codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False), dtype=np.int64)
    return codes, tuple(str(one) for one in encoded.dictionary.to_pylist())


def _mapping(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"予測の表のメタデータの {where} が辞書ではありません")
    return {str(key): one for key, one in value.items()}


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"文字列のはずの値が {type(value).__name__} です")
    return value


#: 成果物の欄のうち、**同じ作りなら同じになるもの**（版の名前と作った時刻は除く）。
ARTIFACT_FIELDS: Final[tuple[str, ...]] = (
    "feature_set",
    "train_days",
    "horizons_min",
    "columns",
    "categorical",
    "vocabularies",
    "params",
)


@dataclass(frozen=True)
class ArtifactGap:
    """R0 といまの森の違い（§4.7）。**欄と、ターゲットごとの森。**"""

    differing: tuple[str, ...]
    forests: tuple[ForestGap, ...]

    @property
    def identical(self) -> bool:
        return not self.differing and all(one.identical for one in self.forests)

    @property
    def same_structure(self) -> bool:
        return not self.differing and all(one.same_structure for one in self.forests)


def artifact_gap(ours: LightGbmArtifact, theirs: LightGbmArtifact) -> ArtifactGap:
    differing = tuple(
        name for name in ARTIFACT_FIELDS if getattr(ours, name) != getattr(theirs, name)
    )
    targets = sorted(set(ours.forests) | set(theirs.forests))
    missing = tuple(
        f"forests.{name}"
        for name in targets
        if name not in ours.forests or name not in theirs.forests
    )
    forests = tuple(
        forest_gap(name, ours.forests[name], theirs.forests[name])
        for name in targets
        if name in ours.forests and name in theirs.forests
    )
    return ArtifactGap((*differing, *missing), forests)


# ── 段 F の前の確かめ（§5.6）：A0 を E1・E2 のコードで当てはめ直す ─────
@dataclass(frozen=True)
class RerunCheck:
    """F1 の A0e（いまのコード）と A0（段 1 のコード）。**森も確率も、ビット単位で同じか。**

    同じなら、段 1 の A0・A0s・A1 を段 F・G の基準に使い回してよい（§16.3）。
    """

    gap: ArtifactGap
    #: 候補（森）の確率の差の最大（ターゲットをまとめて）
    probability_gap: float

    @property
    def identical(self) -> bool:
        return self.gap.identical and self.probability_gap == 0.0


def candidate_gap(ours: Probabilities, theirs: Probabilities) -> float:
    """**候補（森）の確率の差の最大。** 同じ森なら 0（同じ行・同じ歩き方）。

    ターゲットか行の数が食い違えば、同じ森とは言えないので無限大（比べを止めない）。
    """
    if set(ours.candidate) != set(theirs.candidate):
        return math.inf
    gaps = [_probability_gap(ours.candidate[t], theirs.candidate[t]) for t in ours.candidate]
    return max(gaps, default=0.0)


def _probability_gap(ours: Float32, theirs: Float32) -> float:
    if ours.shape != theirs.shape:
        return math.inf
    return float(np.max(np.abs(ours - theirs), initial=0.0))
