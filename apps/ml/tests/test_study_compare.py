"""学習の窓の調べの比べ（`analysis/study_compare.py`）。**規則の境目と、行の揃いを留める。**

表は本物の道（`eval/prediction_table.build` と Parquet の往復）で作る。数は手で数えた値と比べる。
"""

import io
from dataclasses import replace
from datetime import date

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.eval import prediction_table
from bikechance_ml.eval.dataset import Samples, merge, to_chunk
from bikechance_ml.eval.split import mask_of
from bikechance_ml.features.arrays import Bools, Float64
from bikechance_ml.models.artifact import from_bytes, to_bytes
from tests import eval_fixture as eval_rows
from tests.test_model_artifact import ARTIFACT

DAY_OLD, DAY_A, DAY_B = eval_rows.DAYS
CANDIDATE = "LGBM 70×0.15"
ROLES = {"B3": prediction_table.REFERENCE, CANDIDATE: prediction_table.CANDIDATE}
#: 10:00 と 17:00（17:00 の 30 分先は夕方〜夜）
MINUTES = (600, 1020)


def _rows(day: date, stations: tuple[str, ...]) -> list[dict[str, object]]:
    """系統 2 × ポート × 水平 2 × 時刻 2。台数は 0〜3 を回し、答えは交互にする。"""
    combos = [
        (system, station, h, minute)
        for system in ("docomo-cycle", "hellocycling")
        for station in stations
        for h in (5, 30)
        for minute in MINUTES
    ]
    return [
        eval_rows.row(
            day,
            system,
            station,
            h,
            bikes=index % 4,
            docks=(index + 1) % 4,
            y_bike=index % 2,
            y_dock=(index // 2) % 2,
            weight=float(1 + index % 3),
            minute_of_day=minute,
        )
        for index, (system, station, h, minute) in enumerate(combos)
    ]


def _samples(*days: tuple[date, tuple[str, ...]]) -> Samples:
    return merge([to_chunk(eval_rows.to_table(_rows(day, stations))) for day, stations in days])


SHORT = _samples((DAY_A, ("a", "b")), (DAY_B, ("b", "c")))
LONG = _samples((DAY_OLD, ("z",)), (DAY_A, ("a", "b")), (DAY_B, ("b", "c")))
EVAL_DAYS = (DAY_A, DAY_B)


def _evaluated(samples: Samples) -> Samples:
    return samples.take(mask_of(samples, EVAL_DAYS))


def _rain(rows: int) -> Float64:
    """3 行に 1 行は雨（1.5 mm）、1 行は雨なし、1 行は不明。"""
    return np.asarray(np.tile([1.5, 0.0, np.nan], rows)[:rows], dtype=np.float64)


def _answers(samples: Samples) -> dict[str, Float64]:
    evaluated = _evaluated(samples)
    return {t: evaluated.labels[f"y_{t}"].astype(np.float64) for t in ("bike", "dock")}


def _table(samples: Samples, candidate: dict[str, Float64], b3: dict[str, Float64]) -> pa.Table:
    """**Parquet を往復させる**（比べる側が読むのは書いた後の表）。"""
    evaluated = _evaluated(samples)
    probability = {t: {"B3": b3[t], CANDIDATE: candidate[t]} for t in ("bike", "dock")}
    built = prediction_table.build(evaluated, _rain(len(evaluated)), probability, ROLES, {})
    sink = io.BytesIO()
    pq.write_table(built, sink, compression="zstd")
    return pq.read_table(io.BytesIO(sink.getvalue()))


def _constant(samples: Samples, value: float) -> dict[str, Float64]:
    rows = len(_evaluated(samples))
    return {t: np.full(rows, value, dtype=np.float64) for t in ("bike", "dock")}


def _toward_answers(samples: Samples, share: float) -> dict[str, Float64]:
    """答えに `share` だけ寄せた確率（0.5 から）。"""
    return {t: 0.5 + share * (y - 0.5) for t, y in _answers(samples).items()}


# ── 行の揃い ──────────────────────────────────────────────────
def test_arms_with_different_windows_are_aligned_after_parquet() -> None:
    """**窓の長さが違う腕でも、同じ検証の行なら揃う**（Parquet を往復させても）。"""
    half = _constant(SHORT, 0.5)
    compare.refuse_misaligned(_table(SHORT, half, half), _table(LONG, half, half), "F1/A1")


def test_different_validation_rows_are_refused() -> None:
    """**検証の行が違えば止める**（ポートが 1 つ違う）。"""
    other = _samples((DAY_A, ("a", "b")), (DAY_B, ("b", "d")))
    half, other_half = _constant(SHORT, 0.5), _constant(other, 0.5)
    with pytest.raises(compare.MisalignedArmsError, match="port"):
        compare.refuse_misaligned(
            _table(SHORT, half, half), _table(other, other_half, other_half), "F1/A1"
        )


def test_a_drifting_reference_is_refused() -> None:
    """**B3 の確率が腕で違えば止める**（比べる相手が揃っていない）。"""
    half = _constant(SHORT, 0.5)
    ours = compare.probabilities_of(_table(SHORT, half, half))
    moved = compare.probabilities_of(_table(SHORT, half, _constant(SHORT, 0.5001)))
    assert compare.reference_gap(ours, ours) == 0.0
    compare.refuse_reference_drift(compare.reference_gap(ours, ours), "F1/A0s")
    with pytest.raises(compare.ReferenceDriftError):
        compare.refuse_reference_drift(compare.reference_gap(ours, moved), "F1/A0s")


def test_other_baseline_days_are_refused_before_the_probabilities() -> None:
    """**B3 を当てはめた日が腕で違えば止める**（学習が 7 日に満たない腕。原因を名指しする）。"""
    week: dict[str, object] = {"baseline": ["2026-12-04", "2026-12-10"]}
    compare.refuse_other_baseline_days(week, dict(week), "F1/A1")
    with pytest.raises(compare.BaselineDaysError, match="F1/A1 の B3 を当てはめた日"):
        compare.refuse_other_baseline_days(week, {"baseline": ["2026-12-10"]}, "F1/A1")


def test_the_columns_are_found_by_their_roles() -> None:
    """**列は名前ではなくメタデータの役割で引く。**"""
    candidate, b3 = _toward_answers(SHORT, 0.2), _constant(SHORT, 0.5)
    found = compare.probabilities_of(_table(SHORT, candidate, b3))
    for target in ("bike", "dock"):
        assert np.allclose(found.candidate[target], candidate[target].astype(np.float32))
        assert np.allclose(found.reference[target], 0.5)


# ── Brier ─────────────────────────────────────────────────────
def _hand_brier(samples: Samples, probability: dict[str, Float64], keep: Bools) -> float:
    evaluated = _evaluated(samples)
    weight = evaluated.weight.astype(np.float64)
    top = sum(
        float(np.sum(weight[keep] * (probability[t][keep] - y[keep]) ** 2))
        for t, y in _answers(samples).items()
    )
    return top / (2 * float(np.sum(weight[keep])))


def test_the_pooled_brier_matches_a_hand_count() -> None:
    """**2 系統 × 2 ターゲットを合わせた重み付き Brier**（全体・日）。"""
    probability = _toward_answers(SHORT, 0.3)
    table = _table(SHORT, probability, _constant(SHORT, 0.5))
    frame = compare.frame_of(table)
    scores = compare.scores_of(frame, compare.probabilities_of(table).candidate)
    stored = {t: p.astype(np.float32).astype(np.float64) for t, p in probability.items()}
    rows = len(_evaluated(SHORT))
    overall = scores.at(compare.OVERALL)
    assert overall == pytest.approx(_hand_brier(SHORT, stored, np.ones(rows, dtype=np.bool_)))
    day = np.asarray(_evaluated(SHORT).day == DAY_B.toordinal(), dtype=np.bool_)
    assert scores.at(compare.DAY, DAY_B.isoformat()) == pytest.approx(
        _hand_brier(SHORT, stored, day)
    )


def test_the_buckets_follow_the_count_of_each_target() -> None:
    """**自転車は台数、返却は空きでバケツに割る**（同じ行が 2 つの札に入りうる）。"""
    table = _table(SHORT, _constant(SHORT, 0.5), _constant(SHORT, 0.5))
    frame = compare.frame_of(table)
    bucket = next(one for one in frame.groupings if one.name == compare.BUCKET)
    evaluated = _evaluated(SHORT)
    assert np.array_equal(bucket.keys["bike"], np.minimum(evaluated.counts["bikes"], 3))
    assert np.array_equal(bucket.keys["dock"], np.minimum(evaluated.counts["docks"], 3))


def test_the_evening_rain_slice() -> None:
    """**到着 16 時以降 × 雨（0.5 mm 以上）**。17:00 発の行だけが夕方〜夜に入る。"""
    table = _table(SHORT, _constant(SHORT, 0.5), _constant(SHORT, 0.5))
    frame = compare.frame_of(table)
    evening = next(one for one in frame.groupings if one.name == compare.EVENING)
    evaluated = _evaluated(SHORT)
    late = evaluated.minute_of_day == MINUTES[1]
    rain = _rain(len(evaluated))
    assert np.array_equal(evening.keys["bike"] == 0, late & (rain >= 0.5))
    assert np.array_equal(evening.keys["bike"] == 1, late & (rain == 0.0))


def test_a_better_arm_gains_everywhere() -> None:
    """答えに寄せた腕は、0.5 の腕に対して全体・日・切り口のどれでも改善が正になる。"""
    table_a0 = _table(SHORT, _constant(SHORT, 0.5), _constant(SHORT, 0.5))
    table_arm = _table(SHORT, _toward_answers(SHORT, 0.4), _constant(SHORT, 0.5))
    frame = compare.frame_of(table_a0)
    a0 = compare.scores_of(frame, compare.probabilities_of(table_a0).candidate)
    arm = compare.scores_of(frame, compare.probabilities_of(table_arm).candidate)
    # 0.5 → 0.25 の誤差：0.25 と 0.09（寄せた分 0.4 × 0.5 = 0.2 だけ近い）
    assert compare.gain(arm, a0) == pytest.approx((0.25 - 0.09) / 0.25)
    every = compare.gains(arm, a0)
    assert all(value > 0 for by_label in every.values() for value in by_label.values())
    assert set(every[compare.DAY]) == {DAY_A.isoformat(), DAY_B.isoformat()}


def test_a_missing_slice_has_no_gain() -> None:
    """**札の無い所では差を作らない**（雨の無い週の夕方〜夜 × 雨など）。"""
    empty = compare.Scores({compare.OVERALL: {compare.ALL_ROWS: 0.2}})
    other = compare.Scores({compare.OVERALL: {compare.ALL_ROWS: 0.1}})
    assert compare.gain(other, empty, compare.EVENING, compare.EVENING_RAIN) == 0.0


# ── 規則 1・3・4（折りごと）─────────────────────────────────
def _scores(overall: float, **slices: float) -> compare.Scores:
    brier: dict[str, dict[str, float]] = {compare.OVERALL: {compare.ALL_ROWS: overall}}
    for key, value in slices.items():
        grouping, _, label = key.partition("__")
        brier.setdefault(grouping, {})[label] = value
    return compare.Scores(brier)


def test_rule_one_needs_half_a_percent_and_twice_the_noise() -> None:
    """**+0.5% 以上で、かつ雑音の 2 倍以上。** 雑音が大きければ、しきい値が上がる。"""
    a0, quiet, loud = _scores(0.1), _scores(0.0999), _scores(0.0990)
    check = compare.fold_check("F1", _scores(0.0995), a0, quiet, True)
    assert check.threshold == pytest.approx(0.005)
    assert check.rule1
    louder = compare.fold_check("F1", _scores(0.0985), a0, loud, True)
    assert louder.threshold == pytest.approx(0.02)
    assert not louder.rule1
    assert not compare.fold_check("F1", _scores(0.09951), a0, quiet, True).rule1


def test_rule_three_floors() -> None:
    """**バケツ 0〜2 は −0.3% まで、夕方〜夜 × 雨は −0.5% まで。** 札の無い所は見ない。"""
    a0 = _scores(0.1, bucket__0=0.2, bucket__1=0.2, bucket__2=0.2, evening__rain=0.2)
    noise = _scores(0.1)
    edge = _scores(0.09, bucket__0=0.20059, bucket__1=0.2, bucket__2=0.2, evening__rain=0.20099)
    assert compare.fold_check("F1", edge, a0, noise, True).rule3
    worse = _scores(0.09, bucket__0=0.20061, bucket__1=0.2, bucket__2=0.2)
    assert not compare.fold_check("F1", worse, a0, noise, True).rule3
    rainy = _scores(0.09, bucket__0=0.2, bucket__1=0.2, bucket__2=0.2, evening__rain=0.20101)
    assert not compare.fold_check("F1", rainy, a0, noise, True).rule3
    dry_week = _scores(0.09, bucket__0=0.2, bucket__1=0.2, bucket__2=0.2)
    check = compare.fold_check("F1", dry_week, a0, noise, True)
    assert (compare.EVENING, compare.EVENING_RAIN) not in check.weak
    assert check.rule3


def test_rule_four_is_the_ece_of_the_report() -> None:
    a0, noise, arm = _scores(0.1), _scores(0.1), _scores(0.09)
    assert compare.fold_check("F1", arm, a0, noise, True).passes
    assert not compare.fold_check("F1", arm, a0, noise, False).passes


def test_the_days_are_counted_strictly_better() -> None:
    """**A0 より良い日**だけ数える（同じ日は数えない）。"""
    a0 = _scores(0.1, day__d1=0.1, day__d2=0.1, day__d3=0.1)
    arm = _scores(0.09, day__d1=0.09, day__d2=0.1, day__d3=0.11)
    check = compare.fold_check("F1", arm, a0, _scores(0.1), True)
    assert (check.better_days, check.days) == (1, 3)


# ── 段 1 の判定 ───────────────────────────────────────────────
def _check(fold: str, passes: bool, better: int = 7, days: int = 7) -> compare.FoldCheck:
    return compare.FoldCheck(
        fold=fold,
        improvement=0.01 if passes else 0.0,
        noise=0.001,
        better_days=better,
        days=days,
        weak={},
        ece_passes=True,
    )


@pytest.mark.parametrize(
    ("checks", "expected"),
    [
        ((("F1", True, 7), ("F2", True, 3)), compare.PASS),
        ((("F1", True, 6), ("F2", True, 3)), compare.SPLIT),
        ((("F1", True, 7), ("F2", False, 7)), compare.SPLIT),
        ((("F1", False, 7), ("F2", False, 7)), compare.FAIL),
        ((("F1", True, 7),), compare.INCOMPLETE),
        ((("F1", True, 5), ("F2", False, 5), ("F3", True, 5)), compare.PASS),
        ((("F1", True, 5), ("F2", False, 4), ("F3", True, 5)), compare.FAIL),
        ((("F1", True, 7), ("F2", False, 7), ("F3", False, 7)), compare.FAIL),
    ],
)
def test_the_outcome(checks: tuple[tuple[str, bool, int], ...], expected: str) -> None:
    """**2 折りは両方と 14 日のうち 10 日、3 折りは 2 つ以上と 21 日のうち 15 日。**"""
    verdict = compare.Verdict("A1", tuple(_check(f, p, better) for f, p, better in checks))
    assert verdict.outcome == expected


@pytest.mark.parametrize(("days", "needed"), [(14, 10), (21, 15), (7, 5)])
def test_the_days_needed(days: int, needed: int) -> None:
    verdict = compare.Verdict("A1", (replace(_check("F1", True), days=days),))
    assert verdict.days_needed == needed


# ── 段 2：形 ──────────────────────────────────────────────────
NOISE = {"F1": 0.001, "F2": 0.001}


def _verdict(arm: str, gain_f1: float, gain_f2: float, passes: bool = True) -> compare.Verdict:
    checks = tuple(
        replace(_check(fold, passes), improvement=value)
        for fold, value in (("F1", gain_f1), ("F2", gain_f2))
    )
    return compare.Verdict(arm, checks)


def _fold_scores(**by_arm: tuple[float, float]) -> compare.FoldScores:
    """腕 → （F1 の Brier、F2 の Brier）。A0 は 0.1。"""
    return {
        fold: {
            "A0": _scores(0.1),
            **{arm: _scores(values[index]) for arm, values in by_arm.items()},
        }
        for index, fold in enumerate(("F1", "F2"))
    }


def _every_arm(**given: compare.Verdict) -> dict[str, compare.Verdict]:
    """段 1 と薄める腕が**みな走り終えた**判定。渡さなかった腕は満たさない（FAIL）。"""
    names = (*compare.STAGE1_ARMS, *compare.THINNED_ARMS)
    return {name: given.get(name, _verdict(name, 0.0, 0.0, passes=False)) for name in names}


def _split(arm: str) -> compare.Verdict:
    """F1 でだけ満たす（割れ）。"""
    return compare.Verdict(arm, (_check("F1", True), _check("F2", False)))


def test_the_small_budget_wins_when_it_keeps_most_of_the_gain() -> None:
    """**1,920 万行の形**：T19 が段 1 を満たし、改善が最良の 8 割以上。u と e が並べば u。"""
    verdicts = _every_arm(
        A1=_verdict("A1", 0.02, 0.02),
        T19u=_verdict("T19u", 0.016, 0.016),
        T19e=_verdict("T19e", 0.0165, 0.0165),
    )
    scores = _fold_scores(A1=(0.098, 0.098), T19u=(0.0984, 0.0984), T19e=(0.09835, 0.09835))
    choice = compare.choose_form(verdicts, scores, NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_SMALL, "T19u")
    assert choice.best_gain == pytest.approx(0.02)


def test_the_recent_thinning_wins_only_when_clearly_better() -> None:
    """e が u より、どの折りでも雑音の 2 倍以上良ければ e。"""
    verdicts = _every_arm(
        A1=_verdict("A1", 0.02, 0.02),
        T19u=_verdict("T19u", 0.016, 0.016),
        T19e=_verdict("T19e", 0.019, 0.019),
    )
    scores = _fold_scores(A1=(0.098, 0.098), T19u=(0.0984, 0.0984), T19e=(0.0981, 0.0981))
    assert compare.choose_form(verdicts, scores, NOISE).arm == "T19e"


def test_the_large_budget_when_the_small_one_loses_too_much() -> None:
    """**3,800 万行の形**：T19 の改善が 8 割に届かない。T38 と A5 が並べば T38。"""
    verdicts = _every_arm(
        A1=_verdict("A1", 0.02, 0.02),
        A5=_verdict("A5", 0.018, 0.018),
        T19u=_verdict("T19u", 0.01, 0.01),
        T38u=_verdict("T38u", 0.0179, 0.0179),
    )
    scores = _fold_scores(A5=(0.0982, 0.0982), T38u=(0.09821, 0.09821))
    choice = compare.choose_form(verdicts, scores, NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_LARGE, "T38u")


def test_only_all_days_means_a_larger_budget() -> None:
    """**もっと大きな予算**：A1 だけが満たす。"""
    verdicts = _every_arm(A1=_verdict("A1", 0.02, 0.02))
    choice = compare.choose_form(verdicts, _fold_scores(), NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_LARGER, "A1")


def test_a_small_budget_short_of_four_fifths_of_the_best_is_not_enough() -> None:
    """T19 が満たしても G の 8 割に届かず、T38・A5 も満たさなければ、もっと大きな予算（§4.6）。"""
    verdicts = _every_arm(A1=_verdict("A1", 0.02, 0.02), T19u=_verdict("T19u", 0.015, 0.015))
    assert verdicts["T19u"].outcome == compare.PASS
    choice = compare.choose_form(verdicts, _fold_scores(), NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_LARGER, "A1")
    assert "A1 が満たす" in choice.reason


def test_no_form_without_stage_one() -> None:
    """段 1 を満たす腕が無ければ、薄める腕が満たしても形を選ばない（§4.6）。"""
    verdicts = _every_arm(T19u=_verdict("T19u", 0.02, 0.02))
    choice = compare.choose_form(verdicts, _fold_scores(), NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_NONE, None)


def test_no_stage_one_pass_is_final_without_stage_two() -> None:
    """段 1 で満たす腕が無ければ、**段 2 を待たずに**「選ばない」と決まる（止める）。"""
    failed = {arm: _verdict(arm, 0.0, 0.0, passes=False) for arm in compare.STAGE1_ARMS}
    choice = compare.choose_form(failed, _fold_scores(), NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_NONE, None)


def test_the_form_waits_for_the_arms_it_needs() -> None:
    """**要る腕の判定がそろうまで、形は「未定」。** 段 1 だけの比べで形を言わない（§4.6）。"""
    after_stage1 = {"A1": _verdict("A1", 0.02, 0.02), "A5": _verdict("A5", 0.018, 0.018)}
    choice = compare.choose_form(after_stage1, _fold_scores(), NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_PENDING, None)
    assert choice.best_gain == pytest.approx(0.02)
    assert choice.reason == "段 2 の判定を待つ（T19u まだ・T19e まだ・T38u まだ・T38e まだ）"
    half = compare.Verdict("T38e", (_check("F1", True),))
    verdicts = _every_arm(A1=_verdict("A1", 0.02, 0.02), T38e=half)
    choice = compare.choose_form(verdicts, _fold_scores(), NOISE)
    assert (choice.form, choice.reason) == (
        compare.FORM_PENDING,
        "段 2 の判定を待つ（T38e INCOMPLETE）",
    )
    choice = compare.choose_form({"A1": _verdict("A1", 0.02, 0.02)}, _fold_scores(), NOISE)
    assert (choice.form, choice.reason) == (compare.FORM_PENDING, "段 1 の判定を待つ（A5 まだ）")


def test_a_split_stage_one_arm_waits_for_f3() -> None:
    """**段 1 の腕が割れたら、F3 で決まるまで「未定」**（満たす腕が無い、とも言わない）。"""
    verdicts = _every_arm(A1=_split("A1"))
    assert verdicts["A1"].outcome == compare.SPLIT
    choice = compare.choose_form(verdicts, _fold_scores(), NOISE)
    assert (choice.form, choice.reason) == (compare.FORM_PENDING, "段 1 の判定を待つ（A1 SPLIT）")


def test_a_split_thinned_arm_counts_as_not_passing() -> None:
    """**薄める腕の割れは「満たさない」で決まり**（F3 は選んだ形にだけ足す。§5.5）。"""
    verdicts = _every_arm(A1=_verdict("A1", 0.02, 0.02), T19u=_split("T19u"))
    choice = compare.choose_form(verdicts, _fold_scores(), NOISE)
    assert (choice.form, choice.arm) == (compare.FORM_LARGER, "A1")


# ── 段 2：列ごとの作り ────────────────────────────────────────
def test_column_wise_within_the_noise_and_the_limit() -> None:
    """**差が雑音の 2 倍の内で、かつ ±0.1% の内。** 時間は 1.5 倍まで。"""
    a0 = _scores(0.1, bucket__0=0.2)
    noise = _scores(0.09995, bucket__0=0.1999)
    same = compare.col_wise_check("F1", _scores(0.1, bucket__0=0.2), a0, noise, 1.2)
    assert same.passes
    near = compare.col_wise_check("F1", _scores(0.09991, bucket__0=0.2), a0, noise, 1.2)
    assert near.within
    off = compare.col_wise_check("F1", _scores(0.0998, bucket__0=0.2), a0, noise, 1.2)
    assert not off.within
    capped = compare.col_wise_check("F1", _scores(0.1, bucket__0=0.1997), a0, noise, 1.2)
    assert not capped.within, "雑音が大きくても ±0.1% を超えれば外"
    assert not compare.col_wise_check("F1", _scores(0.1), a0, noise, 1.6).passes
    assert not compare.col_wise_check("F1", _scores(0.1), a0, noise, None).passes


def test_column_wise_needs_both_main_folds() -> None:
    """**F1・F2 のそれぞれで**満たして初めて使ってよい。片方の折りだけでは言わない（§4.6）。"""
    a0, noise = _scores(0.1), _scores(0.09995)
    f1 = compare.col_wise_check("F1", _scores(0.1), a0, noise, 1.2)
    f2 = compare.col_wise_check("F2", _scores(0.1), a0, noise, 1.2)
    assert f1.passes and f2.passes
    only_f1 = compare.ColWise((f1,))
    assert (only_f1.lacking, only_f1.passes) == (("F2",), False)
    assert compare.ColWise((f1, f2)).passes
    slow = compare.ColWise((f1, compare.col_wise_check("F2", _scores(0.1), a0, noise, 1.6)))
    assert (slow.lacking, slow.passes) == ((), False)


# ── 段 3 ──────────────────────────────────────────────────────
def test_a_later_start_must_be_clearly_better_in_every_fold() -> None:
    """**A3（10-05 から）は、どの折りでも A1 より雑音の 2 倍以上良いときだけ採る。**"""
    scores = _fold_scores(A1=(0.1, 0.1), A3=(0.0997, 0.0999))
    assert compare.later_start("A3", scores, NOISE, ("F1", "F2")).adopted is False
    clear = _fold_scores(A1=(0.1, 0.1), A3=(0.0997, 0.0997))
    assert compare.later_start("A3", clear, NOISE, ("F1", "F2")).adopted
    assert not compare.later_start("A1+", clear, NOISE, ("F1",)).adopted


# ── R0 ────────────────────────────────────────────────────────
def test_the_same_forest_is_identical() -> None:
    again = from_bytes(to_bytes(ARTIFACT))
    for target, forest in ARTIFACT.forests.items():
        assert compare.forest_gap(target, forest, again.forests[target]).identical


def test_a_moved_leaf_keeps_the_structure() -> None:
    forest = ARTIFACT.forests["bike"]
    moved = replace(forest, value=forest.value + 1e-9)
    gap = compare.forest_gap("bike", forest, moved)
    assert gap.same_structure and not gap.identical
    assert gap.value_gap == pytest.approx(1e-9)
    assert gap.threshold_gap == 0.0


def test_a_different_split_is_a_different_forest() -> None:
    forest = ARTIFACT.forests["bike"]
    flipped = replace(forest, default_left=~forest.default_left)
    gap = compare.forest_gap("bike", forest, flipped)
    assert gap.differing == ("default_left",)
    assert gap.value_gap is None


def test_missing_weather_is_the_same_on_both_sides() -> None:
    """**NaN（天気の無い行）どうしは同じ。** Arrow の `equals` は NaN を違うとする。"""
    half = _constant(SHORT, 0.5)
    ours, theirs = _table(SHORT, half, half), _table(SHORT, half, half)
    assert not ours.column(prediction_table.RAIN_COLUMN).equals(
        theirs.column(prediction_table.RAIN_COLUMN)
    ), "Arrow が NaN を同じとみなすようになったら、この確かめは要らない"
    assert compare.same_column(ours, theirs, prediction_table.RAIN_COLUMN)
