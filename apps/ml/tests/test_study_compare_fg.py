"""段 F・G・Q7 と A0e の確かめの規則（`analysis/study_compare.py`）。**境目を留める。**

規則は走らせる前に固定した（`docs/261219_PLAN_memory.md` §15.2・§16.3・§17.2。MEM-05）。
ここが変わるのは、計画の版を上げたときだけ。
"""

import math
from dataclasses import replace

import numpy as np
import pytest

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.models.artifact import from_bytes, to_bytes
from tests.test_model_artifact import ARTIFACT
from tests.test_study_compare import _check, _scores, _verdict

#: 弱い所の Brier（基準と同じなら改善 0）。
WEAK = {"bucket__0": 0.2, "bucket__1": 0.2, "bucket__2": 0.2, "evening__rain": 0.2}


# ── 段 F：族を選ぶ ────────────────────────────────────────────
def _families(fl: float, lg: float, flg: float) -> dict[str, compare.Verdict]:
    """3 つの族がみな満たす（2 折りとも同じ改善）。"""
    return {
        name: _verdict(name, value, value) for name, value in (("FL", fl), ("LG", lg), ("FLG", flg))
    }


def test_the_rules_are_the_registered_numbers() -> None:
    """**§16.3・§17.2 の数**（走らせる前に固定）。"""
    assert compare.FAMILY_ARMS == ("FL", "LG", "FLG")
    assert compare.FAMILY_SHARE_OF_BEST == 0.8
    assert compare.KNOB_FLOORS == {"G2": 0.001, "G3": 0.002, "G4": 0.003}
    assert compare.LEAVES_TIME_RATIO == 1.15
    assert compare.TREES_BUDGET_APPROVED is True
    assert compare.ROWS_PAIRS == {
        "FLG": ("G1", "FLG"),
        "FL": ("G1-FL", "FL"),
        "LG": ("G1-LG", "LG"),
        None: ("A1", "A0"),
    }


def test_the_simplest_family_within_four_fifths_of_the_best_is_chosen() -> None:
    """**最良の 8 割以上なら簡単な方**（FL → LG → FLG の順）。"""
    choice = compare.choose_family(_families(0.0121, 0.013, 0.015))
    assert (choice.arm, choice.pending) == ("FL", False)
    assert choice.best_gain == pytest.approx(0.015)
    assert compare.choose_family(_families(0.0119, 0.0121, 0.015)).arm == "LG"
    assert compare.choose_family(_families(0.0119, 0.0119, 0.015)).arm == "FLG"


def test_only_passing_families_are_chosen() -> None:
    """**割れ・満たさない族は選ばない**（FL が大きくても、満たさなければ数えない）。"""
    verdicts = _families(0.03, 0.01, 0.015)
    verdicts["FL"] = compare.Verdict("FL", (_check("F1", True), _check("F2", False)))
    verdicts["LG"] = _verdict("LG", 0.0, 0.0, passes=False)
    choice = compare.choose_family(verdicts)
    assert verdicts["FL"].outcome == compare.SPLIT
    assert verdicts["LG"].outcome == compare.FAIL
    assert choice.arm == "FLG"
    assert choice.best_gain == pytest.approx(0.015)


def test_no_passing_family_keeps_v4() -> None:
    """**どれも満たさなければ v4 のまま**（決まった答えで、待ちではない。§18.6）。"""
    verdicts = {name: _verdict(name, 0.0, 0.0, passes=False) for name in compare.FAMILY_ARMS}
    choice = compare.choose_family(verdicts)
    assert (choice.arm, choice.pending, choice.best_gain) == (None, False, None)
    assert "v4 のまま" in choice.reason


def test_the_family_waits_for_every_arm() -> None:
    """**要る回がそろうまで結論を出さない**（走っていない・片方の折りだけの腕）。"""
    verdicts = _families(0.02, 0.02, 0.02)
    del verdicts["LG"]
    assert compare.choose_family(verdicts).pending
    verdicts["LG"] = compare.Verdict("LG", (_check("F1", True),))
    choice = compare.choose_family(verdicts)
    assert choice.pending and choice.arm is None
    assert "LG INCOMPLETE" in choice.reason


def _two_folds(**by_arm: tuple[float, float]) -> compare.FoldScores:
    return {
        fold: {arm: _scores(values[index]) for arm, values in by_arm.items()}
        for index, fold in enumerate(("F1", "F2"))
    }


def test_the_constraints_go_only_when_clearly_better_in_both_folds() -> None:
    """**FLG− が F1・F2 の両方で FLG より 2 × noise_F 以上良いときだけ外す。**"""
    noise = {"F1": 0.001, "F2": 0.001}
    both = _two_folds(FLG=(0.1, 0.1), **{"FLG-": (0.0997, 0.0997)})
    assert compare.choose_constraints(both, noise).drop is True
    one = _two_folds(FLG=(0.1, 0.1), **{"FLG-": (0.0997, 0.0999)})
    assert compare.choose_constraints(one, noise).drop is False
    louder = {"F1": 0.002, "F2": 0.001}
    assert compare.choose_constraints(both, louder).drop is False
    assert compare.choose_constraints({"F1": both["F1"]}, noise).drop is None
    assert compare.choose_constraints(both, {"F1": 0.001}).drop is None


# ── 段 G：つまみ ──────────────────────────────────────────────
def _knob(
    arm: str, overall: float, noise: float = 0.09999, **weak: float
) -> dict[str, compare.Scores]:
    """G1 は 0.1、G1s は `noise`（G1 との差が noise_G）、腕は `overall`。"""
    return {
        compare.KNOB_BASE_ARM: _scores(0.1, **WEAK),
        compare.KNOB_NOISE_ARM: _scores(noise),
        arm: _scores(overall, **{**WEAK, **weak}),
    }


@pytest.mark.parametrize(
    ("arm", "enough", "short"),
    [("G2", 0.0998, 0.09992), ("G4", 0.0996, 0.0998)],
)
def test_a_knob_needs_its_floor(arm: str, enough: float, short: float) -> None:
    """**費用の無い G2 は +0.1%、本数の G4 は +0.3%**（雑音が小さいとき、線は下限）。"""
    check = compare.knob_check("F1", arm, _knob(arm, enough), True)
    assert check.threshold == pytest.approx(compare.KNOB_FLOORS[arm])
    assert check.gains_enough and check.passes
    assert not compare.knob_check("F1", arm, _knob(arm, short), True).gains_enough


def test_a_loud_noise_raises_the_line() -> None:
    """**雑音の 2 倍が下限より大きければ、線は雑音の 2 倍。**"""
    check = compare.knob_check("F1", "G2", _knob("G2", 0.0985, noise=0.0990), True)
    assert check.noise == pytest.approx(0.01)
    assert check.threshold == pytest.approx(0.02)
    assert not check.passes


def test_the_knob_guards_are_the_floors_of_q7() -> None:
    """**守り**：バケツ 0〜2 は −0.3%、夕方〜夜 × 雨は −0.5%（G1 に対して）、ECE。"""
    edge = compare.knob_check("F1", "G2", _knob("G2", 0.099, bucket__0=0.20059), True)
    assert edge.guarded and edge.passes
    worse = compare.knob_check("F1", "G2", _knob("G2", 0.099, bucket__2=0.20061), True)
    assert not worse.guarded and not worse.passes
    rainy = compare.knob_check("F1", "G2", _knob("G2", 0.099, evening__rain=0.20101), True)
    assert not rainy.passes
    assert not compare.knob_check("F1", "G2", _knob("G2", 0.099), False).passes


@pytest.mark.parametrize(
    ("ratio", "passes"), [(None, False), (1.0, True), (1.15, True), (1.151, False)]
)
def test_g3_must_predict_within_the_time_ratio(ratio: float | None, passes: bool) -> None:
    """**G3 は予測の時間が G1 の 1.15 倍まで。** 測れていなければ満たさない（ほかの腕は見ない）。"""
    check = compare.knob_check("F1", "G3", _knob("G3", 0.099), True, ratio)
    assert check.needs_time
    assert check.passes is passes
    other = compare.knob_check("F1", "G2", _knob("G2", 0.099), True, None)
    assert other.fast_enough


def _knob_verdict(arm: str, *folds: tuple[str, float]) -> compare.KnobVerdict:
    """折りごとの腕の Brier（G1 は 0.1）。G3 の時間の比は 1。"""
    ratio = 1.0 if arm == compare.LEAVES_ARM else None
    checks = tuple(
        compare.knob_check(fold, arm, _knob(arm, value), True, ratio) for fold, value in folds
    )
    return compare.KnobVerdict(arm, checks)


def test_a_knob_passes_only_in_both_folds() -> None:
    assert _knob_verdict("G2", ("F1", 0.099), ("F2", 0.099)).outcome == compare.PASS
    assert _knob_verdict("G2", ("F1", 0.099), ("F2", 0.1)).outcome == compare.FAIL
    assert _knob_verdict("G2", ("F1", 0.099)).outcome == compare.INCOMPLETE


def test_g4_needs_the_budget_approval(monkeypatch: pytest.MonkeyPatch) -> None:
    """**本数の G4 は予算の承認も要る**（CHAL-05 で承認済み。外せば満たしても FAIL）。"""
    assert _knob_verdict("G4", ("F1", 0.099), ("F2", 0.099)).outcome == compare.PASS
    monkeypatch.setattr(compare, "TREES_BUDGET_APPROVED", False)
    refused = _knob_verdict("G4", ("F1", 0.099), ("F2", 0.099))
    assert all(one.passes for one in refused.checks)
    assert not refused.approved
    assert refused.outcome == compare.FAIL
    assert _knob_verdict("G2", ("F1", 0.099), ("F2", 0.099)).approved


def _knob_verdicts(**gains: tuple[float, float]) -> dict[str, compare.KnobVerdict]:
    """つまみの腕の、F1・F2 の Brier（渡さなかった腕は G1 と同じで満たさない）。"""
    return {
        arm: _knob_verdict(arm, *zip(("F1", "F2"), gains.get(arm, (0.1, 0.1)), strict=True))
        for arm in compare.KNOB_ARMS
    }


def _knob_scores(**by_arm: tuple[float, float]) -> compare.FoldScores:
    return _two_folds(G1=(0.1, 0.1), **by_arm)


NOISE_G = {"F1": 0.0001, "F2": 0.0001}


def test_the_knobs_wait_for_every_knob() -> None:
    verdicts = _knob_verdicts(G2=(0.099, 0.099))
    del verdicts["G3"]
    choice = compare.choose_knobs(verdicts, _knob_scores(), NOISE_G)
    assert choice.pending and choice.chosen is None
    assert "G3" in choice.reason


def test_no_passing_knob_keeps_g1() -> None:
    choice = compare.choose_knobs(_knob_verdicts(), _knob_scores(), NOISE_G)
    assert (choice.chosen, choice.pending, choice.passed) == ("G1", False, ())


def test_one_passing_knob_is_chosen() -> None:
    choice = compare.choose_knobs(_knob_verdicts(G3=(0.099, 0.099)), _knob_scores(), NOISE_G)
    assert (choice.chosen, choice.combined, choice.passed) == ("G3", None, ("G3",))


def test_two_passing_knobs_ask_for_the_combination() -> None:
    """**2 つ以上通ったら G5 を F1・F2 で走らせる**（走るまで選ばない）。"""
    verdicts = _knob_verdicts(G2=(0.099, 0.099), G3=(0.098, 0.098))
    choice = compare.choose_knobs(verdicts, _knob_scores(), NOISE_G)
    assert (choice.combined, choice.chosen, choice.pending) == ("G5-23", None, True)
    assert "--only F1/G5-23,F2/G5-23" in choice.reason
    three = _knob_verdicts(G2=(0.099, 0.099), G3=(0.098, 0.098), G4=(0.0985, 0.0985))
    assert compare.choose_knobs(three, _knob_scores(), NOISE_G).combined == "G5-234"


@pytest.mark.parametrize(("g5", "chosen"), [(0.098009, "G5-23"), (0.098, "G5-23"), (0.09801, "G3")])
def test_the_combination_is_kept_within_the_noise_of_the_best(g5: float, chosen: str) -> None:
    """**G5 が最良の 1 つより −noise_G 以上なら G5**、そうでなければ最良の 1 つ。

    最良は G3（0.098）。noise_G は 0.01% なので、G5 の Brier は 0.098 × 1.0001 ＝ 0.0980098 まで。
    """
    verdicts = _knob_verdicts(G2=(0.099, 0.099), G3=(0.098, 0.098))
    scores = _knob_scores(G2=(0.099, 0.099), G3=(0.098, 0.098), **{"G5-23": (g5, g5)})
    choice = compare.choose_knobs(verdicts, scores, NOISE_G)
    assert (choice.combined, choice.chosen, choice.pending) == ("G5-23", chosen, False)


# ── Q7 ────────────────────────────────────────────────────────
def _rows_scores(ours: float, **weak: float) -> dict[str, compare.Scores]:
    return {"G1": _scores(ours, **{**WEAK, **weak}), "FLG": _scores(0.1, **WEAK)}


@pytest.mark.parametrize(("ours", "passes"), [(0.1, True), (0.10001, True), (0.10002, False)])
def test_q7_allows_all_days_to_be_no_worse_than_the_noise(ours: float, passes: bool) -> None:
    """**全日は −noise_G まで悪くてよい**（改善を求める問いではない。§15.2 の規則 1）。"""
    check = compare.rows_check("F1", ("G1", "FLG"), _rows_scores(ours), 0.0001, True)
    assert check.passes is passes


def test_q7_keeps_the_guards() -> None:
    pair = ("G1", "FLG")
    assert not compare.rows_check(
        "F1", pair, _rows_scores(0.09, bucket__1=0.20061), 0.0001, True
    ).passes
    assert not compare.rows_check(
        "F1", pair, _rows_scores(0.09, evening__rain=0.20101), 0.0001, True
    ).passes
    assert not compare.rows_check("F1", pair, _rows_scores(0.09), 0.0001, False).passes


def test_q7_answers_only_with_both_folds() -> None:
    pair = ("G1", "FLG")
    good = compare.rows_check("F1", pair, _rows_scores(0.099), 0.0001, True)
    bad = replace(good, fold="F2", ece_passes=False)
    assert compare.RowsChoice(pair, (good,)).all_days is None
    assert compare.RowsChoice(pair, (good, replace(good, fold="F2"))).all_days is True
    assert compare.RowsChoice(pair, (good, bad)).all_days is False


# ── A0e の確かめ ──────────────────────────────────────────────
def _probabilities(bike: list[float]) -> compare.Probabilities:
    values = {
        "bike": np.array(bike, dtype=np.float32),
        "dock": np.array([0.5, 0.5], dtype=np.float32),
    }
    return compare.Probabilities(candidate=values, reference=values)


def test_the_rerun_must_be_the_same_forest_and_the_same_probabilities() -> None:
    """**森も確率もビット単位で同じ**ときだけ、段 1 の A0 を使い回してよい（§5.6）。"""
    same = compare.artifact_gap(from_bytes(to_bytes(ARTIFACT)), ARTIFACT)
    ours = _probabilities([0.1, 0.2])
    assert compare.candidate_gap(ours, _probabilities([0.1, 0.2])) == 0.0
    assert compare.RerunCheck(same, 0.0).identical
    moved = compare.candidate_gap(
        ours, _probabilities([0.1, np.nextafter(np.float32(0.2), np.float32(1))])
    )
    assert 0.0 < moved < 1e-7
    assert not compare.RerunCheck(same, moved).identical
    forest = ARTIFACT.forests["bike"]
    other = replace(
        ARTIFACT, forests={**ARTIFACT.forests, "bike": replace(forest, value=forest.value + 1e-12)}
    )
    assert not compare.RerunCheck(compare.artifact_gap(other, ARTIFACT), 0.0).identical


def test_a_rerun_on_other_rows_is_not_the_same_forest() -> None:
    """**行の数かターゲットが食い違えば、同じ森とは言わない**（比べは止めない）。"""
    ours = _probabilities([0.1, 0.2])
    assert compare.candidate_gap(ours, _probabilities([0.1, 0.2, 0.3])) == math.inf
    bike_only = compare.Probabilities(
        candidate={"bike": ours.candidate["bike"]}, reference=ours.reference
    )
    assert compare.candidate_gap(ours, bike_only) == math.inf
    assert compare.candidate_gap(bike_only, bike_only) == 0.0
