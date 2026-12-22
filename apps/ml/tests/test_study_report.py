"""比べの判定の組み立てと、表の書き出し（`analysis/study_report.py`）。"""

import json
from dataclasses import replace

import pytest

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.analysis import study_report as report
from bikechance_ml.models.artifact import from_bytes, to_bytes
from tests.test_model_artifact import ARTIFACT

FACTS: dict[str, object] = {
    "n_fit": 19_000_000,
    "n_eval": 4_300_000,
    "candidates": {
        "70:0.15": {
            "ece": {"passes": True, "horizon_max": 0.02, "dow_type_max": 0.01},
            "served": {"whole": {"cell": {"improvement": 0.12, "forest_share": 0.6}}},
            "horizons": {"passed": 8, "total": 10},
            "cells": {"passed": 40, "total": 60},
        }
    },
    "thinning": None,
    "software": {"lightgbm": "4.6.0"},
    "climate": "プロファイル（profiles/date=2026-12-10、引ける日 7）",
}


def _result(fold: str, arm: str, overall: float, seconds: float = 600.0) -> report.ArmResult:
    weak = {"0": overall * 2, "1": overall * 2, "2": overall * 2}
    scores = compare.Scores(
        {
            compare.OVERALL: {compare.ALL_ROWS: overall},
            compare.DAY: {f"d{index}": overall for index in range(7)},
            compare.BUCKET: weak,
            compare.EVENING: {compare.EVENING_RAIN: overall * 3},
        }
    )
    facts = report.facts_from(FACTS, {"seconds": seconds, "peak_kib": 15 * 1024 * 1024}, [])
    return report.ArmResult(fold, arm, scores, {"bike": (), "dock": ()}, 0.0, facts)


def _results() -> report.Results:
    return {
        fold: {
            "A0": _result(fold, "A0", 0.1),
            "A0s": _result(fold, "A0s", 0.09999),
            "A5": _result(fold, "A5", 0.099),
            "A1": _result(fold, "A1", 0.098),
            "C0": _result(fold, "C0", 0.1, seconds=660.0),
            "A3": _result(fold, "A3", 0.0981),
        }
        for fold in ("F1", "F2")
    }


def test_the_peak_phase_is_where_the_high_water_mark_was_reached() -> None:
    trace: list[dict[str, object]] = [
        {"phase": "start", "hwm_kib": 100},
        {"phase": "window", "hwm_kib": 200},
        {"phase": "fitted", "hwm_kib": 500},
        {"phase": "scored", "hwm_kib": 500},
        {"phase": "done"},
    ]
    assert report.peak_phase(trace) == "fitted"
    assert report.peak_phase([]) is None


def test_the_alignment_section_shows_how_b2_was_made_and_the_versions() -> None:
    """**B2 の作り方と版を折りごとに出す。腕で違えば印を付ける**（同じ作りで比べている確かめ）。"""
    same = from_bytes(to_bytes(ARTIFACT))
    results = _results()
    text = report.to_markdown(report.study_of(results, compare.artifact_gap(same, ARTIFACT)), {})
    assert "どの折りも プロファイル（profiles/date=2026-12-10、引ける日 7）" in text
    assert "どの折りも lightgbm 4.6.0" in text
    assert "腕で違う" not in text

    other = report.facts_from({**FACTS, "software": {"lightgbm": "4.5.0"}}, None, [])
    odd = {**results, "F2": {**results["F2"], "A5": replace(results["F2"]["A5"], facts=other)}}
    text = report.to_markdown(report.study_of(odd, None), {})
    assert "F1：lightgbm 4.6.0、F2：lightgbm 4.5.0 / lightgbm 4.6.0（**腕で違う**）" in text


def test_a_fold_with_only_the_reference_arm_keeps_its_tables_well_formed() -> None:
    """**腕が基準だけの折り（R）でも、表の見出しと区切りの列の数が揃う**（GitHub で表になる）。"""
    results = {**_results(), "R": {"A0": _result("R", "A0", 0.1)}}
    text = report.to_markdown(report.study_of(results, None), {})
    section = text.split("## 9.")[1].split("## 10.")[0]
    tables = [block.splitlines() for block in section.split("\n\n") if block.startswith("|")]
    assert len(tables) == 3 * len(report.SLICE_GROUPINGS)
    for header, rule, *_ in tables:
        assert header.count("|") == rule.count("|"), (header, rule)


def test_the_facts_need_exactly_one_candidate() -> None:
    two = {**FACTS, "candidates": {"70:0.15": {}, "100:0.1": {}}}
    with pytest.raises(ValueError, match="ちょうど 1 つ"):
        report.facts_from(two, None, [])
    with pytest.raises(ValueError, match="n_fit"):
        report.facts_from({**FACTS, "n_fit": None}, None, [])


def test_the_study_reads_all_questions() -> None:
    """Q1〜Q4 と R0 がそろう。**表も JSON も書ける。**"""
    same = from_bytes(to_bytes(ARTIFACT))
    study = report.study_of(_results(), compare.artifact_gap(same, ARTIFACT))
    assert study.verdicts["A1"].outcome == compare.PASS
    assert study.verdicts["A5"].outcome == compare.PASS
    assert study.noise == pytest.approx({"F1": 1e-4, "F2": 1e-4})
    assert [one.passes for one in study.col_wise.checks] == [True, True]
    assert study.col_wise.passes
    (a3,) = study.later
    assert a3.arm == "A3" and not a3.adopted
    text = report.to_markdown(study, {"コード": "abc"})
    headings = ("## 1. Q1", "## 2. Q2", "## 3. Q3", "## 4. Q4", "## 5. R0", "## 6. 段 F")
    for heading in (*headings, "## 7. 段 G", "## 8. Q7", "## 12. 重さ", "## 13. 揃い"):
        assert heading in text
    assert "**結論**：一致" in text
    json.dumps(report.to_json(study, {"コード": "abc"}), ensure_ascii=False)


def test_the_form_waits_for_stage_two_then_follows_the_verdicts() -> None:
    """**段 1 だけでは形を言わない**（「未定」）。薄める腕がそろえば、§4.6 の表どおりに選ぶ。"""
    study = report.study_of(_results(), None)
    assert (study.form.form, study.form.arm) == (compare.FORM_PENDING, None)
    assert study.form.best_gain == pytest.approx(0.02)
    assert "**形**：**未定**（—）。段 2 の判定を待つ" in report.to_markdown(study, {})
    thinned = {"T19u": 0.0983, "T19e": 0.0985, "T38u": 0.099, "T38e": 0.099}
    results = {
        fold: {**by_arm, **{arm: _result(fold, arm, value) for arm, value in thinned.items()}}
        for fold, by_arm in _results().items()
    }
    study = report.study_of(results, None)
    assert (study.form.form, study.form.arm) == (compare.FORM_SMALL, "T19u")


def test_stage_one_says_stop_only_when_both_arms_failed() -> None:
    """**A1 が走っていなければ「止める」と言わない**（OOM で落ちた腕を、満たさないに数えない）。"""
    results = {
        fold: {**{a: one for a, one in by_arm.items() if a != "A1"}, "A5": _result(fold, "A5", 0.1)}
        for fold, by_arm in _results().items()
    }
    section = report.to_markdown(report.study_of(results, None), {}).split("## 2.")[0]
    assert "**結論**：主の折りがそろっていない（A1 まだ）" in section
    assert "止める" not in section
    both = {fold: {**by_arm, "A1": _result(fold, "A1", 0.1)} for fold, by_arm in results.items()}
    section = report.to_markdown(report.study_of(both, None), {}).split("## 2.")[0]
    assert "**結論**：満たす腕が無い → 止める（D-49 の作りのまま）" in section


def test_column_wise_says_nothing_until_both_folds_are_in() -> None:
    """**C0 が片方の折りだけなら、Q3 は結論を出さない**（落ちた F2 を「使ってよい」に数えない）。"""
    results = _results()
    partial = {**results, "F2": {arm: one for arm, one in results["F2"].items() if arm != "C0"}}
    study = report.study_of(partial, None)
    section = report.to_markdown(study, {}).split("## 3.")[1].split("## 4.")[0]
    assert "**結論**：まだ言えない（F2 がそろっていない）" in section
    assert "使ってよい" not in section
    found = report.to_json(study, {})["col_wise"]
    assert isinstance(found, dict)
    assert (found["lacking"], found["passes"]) == (["F2"], False)
