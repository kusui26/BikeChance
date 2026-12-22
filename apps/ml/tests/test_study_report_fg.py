"""段 F・G・Q7 と A0e の確かめを、判定と表にする（`analysis/study_report.py`）。

**重く見るのは、結論を早く言わないこと。** A0e の確かめが済むまで族を選ばず、族が決まるまで
Q7 を言わず、G3 の時間は同じ機械の回どうしでだけ比べる。
"""

import json
from dataclasses import replace

import pytest

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.analysis import study_report as report
from bikechance_ml.models.artifact import from_bytes, to_bytes
from tests.test_model_artifact import ARTIFACT
from tests.test_study_report import FACTS, _result, _results

#: 段 F の腕の Brier（A0 は 0.1。FL・LG・FLG は満たし、FLG− は FLG と同じ）。
STAGE_F = {"FL": 0.0985, "LG": 0.099, "FLG": 0.098, "FLG-": 0.098}
#: 段 G の腕の Brier（G1 は 0.097。G2 だけが線を越える）。
STAGE_G = {"G1": 0.097, "G1s": 0.096999, "G2": 0.0968, "G3": 0.09695, "G4": 0.097}
XEON = {"cpu_model": "Intel(R) Xeon(R) CPU @ 2.20GHz", "cpus": 8}
#: noise_G（G1s と G1 の差。|1 − 0.096999 / 0.097|）。
NOISE_G = 0.000001 / 0.097


def _timed(
    fold: str, arm: str, overall: float, seconds: float, machine: dict[str, object]
) -> report.ArmResult:
    """予測の時間（見積り）と、走らせた機械を持つ回。"""
    candidate = {**FACTS["candidates"]["70:0.15"], "timing": {"predict_seconds": seconds}}  # type: ignore[index]
    facts = report.facts_from(
        {**FACTS, "candidates": {"70:0.15": candidate}},
        {"seconds": 600.0, "peak_kib": 1024, "machine": machine},
        [],
    )
    return replace(_result(fold, arm, overall), facts=facts)


def _fg_results(*, cpu: dict[str, object] = XEON, g3_seconds: float = 11.0) -> report.Results:
    """段 1 の結果に、段 F と段 G の回を足す（どの折りも同じ値）。"""
    return {
        fold: {
            **by_arm,
            **{arm: _result(fold, arm, value) for arm, value in STAGE_F.items()},
            **{
                arm: _timed(
                    fold,
                    arm,
                    value,
                    g3_seconds if arm == "G3" else 10.0,
                    cpu if arm == "G3" else XEON,
                )
                for arm, value in STAGE_G.items()
            },
        }
        for fold, by_arm in _results().items()
    }


def _same() -> compare.RerunCheck:
    return compare.RerunCheck(compare.artifact_gap(from_bytes(to_bytes(ARTIFACT)), ARTIFACT), 0.0)


# ── 読んだもの ────────────────────────────────────────────────
def test_the_facts_carry_the_predict_time_and_the_machine() -> None:
    """**予測の時間は候補の `timing`、機械は測った値の `machine`**（段 1 の回には無い）。"""
    one = _timed("F1", "G1", 0.1, 12.5, XEON)
    assert one.facts.predict_seconds == 12.5
    assert one.facts.machine == "Intel(R) Xeon(R) CPU @ 2.20GHz・8 コア"
    old = report.facts_from(FACTS, {"seconds": 1.0, "machine": {"cpus": 8}}, [])
    assert (old.predict_seconds, old.machine) == (None, None)


# ── 段 F ──────────────────────────────────────────────────────
def test_stage_f_chooses_the_family_once_the_rerun_is_identical() -> None:
    study = report.study_of(_fg_results(), None, _same())
    stage = study.stage_f
    assert stage is not None
    assert {arm: one.outcome for arm, one in stage.verdicts.items()} == dict.fromkeys(
        compare.FAMILY_ARMS, compare.PASS
    )
    # 最良は FLG（+2%）。FL は +1.5% で 8 割（+1.6%）に届かない。LG は +1%
    assert (stage.family.arm, stage.family.pending) == ("FLG", False)
    assert stage.constraints.drop is False
    text = report.to_markdown(study, {})
    section = text.split("## 6.")[1].split("## 7.")[0]
    assert "→ 同じ。段 1 の A0・A0s・A1 を使い回す" in section
    assert "**結論**：**FLG**" in section
    assert "- **足した単調制約**：外さない" in section


@pytest.mark.parametrize(
    ("rerun", "reason"),
    [
        (None, "A0e（段 1 の A0 と同じ森かの確かめ）を待つ"),
        ("moved", "A0e が段 1 の A0 と違う"),
    ],
)
def test_stage_f_waits_for_an_identical_rerun(rerun: str | None, reason: str) -> None:
    """**段 1 の A0 を使い回してよいと分かるまで、族を言わない**（§5.6）。Q7 も言わない。"""
    check = None if rerun is None else replace(_same(), probability_gap=1e-7)
    study = report.study_of(_fg_results(), None, check)
    assert study.stage_f is not None
    family = study.stage_f.family
    assert (family.arm, family.pending) == (None, True)
    assert reason in family.reason
    assert study.rows is None
    assert "（段 F の族が決まるまで言わない）" in report.to_markdown(study, {})


def test_a_stage_one_study_says_stage_f_has_not_run() -> None:
    """**段 1 だけ**の比べでも書ける（段 F・G・Q7 は「まだ」）。"""
    study = report.study_of(_results(), None)
    text = report.to_markdown(study, {})
    assert "（FL・LG・FLG がまだ走っていない）" in text
    assert "（G2・G3・G4 がまだ走っていない）" in text
    assert study.stage_g is not None and study.stage_g.choice.pending


# ── 段 G ──────────────────────────────────────────────────────
def test_stage_g_checks_each_knob_against_g1() -> None:
    """G2 は +0.21%（線 +0.1%）で満たす。G3 は +0.05%（線 +0.2%）、G4 は 0% で満たさない。"""
    study = report.study_of(_fg_results(), None, _same())
    stage = study.stage_g
    assert stage is not None
    assert stage.noise == pytest.approx(dict.fromkeys(("F1", "F2"), NOISE_G))
    outcomes = {arm: one.outcome for arm, one in stage.verdicts.items()}
    assert outcomes == {"G2": compare.PASS, "G3": compare.FAIL, "G4": compare.FAIL}
    assert (stage.choice.chosen, stage.choice.pending) == ("G2", False)
    g3 = stage.verdicts["G3"].checks[0]
    assert g3.time_ratio == pytest.approx(1.1)
    text = report.to_markdown(study, {})
    section = text.split("## 7.")[1].split("## 8.")[0]
    assert "**結論**：**G2**" in section
    assert "1.10（上限 1.15）" in section
    table = [line for line in section.splitlines() if line.startswith("|")]
    assert table[0].startswith("| 腕 | 折り | G1 に対する改善")
    assert len(table) == 2 + 3 * 3  # 見出し・区切り、腕ごとに 2 折りと判定
    assert {line.count("|") for line in table} == {table[0].count("|")}


def test_g3_time_is_compared_only_on_the_same_machine() -> None:
    """**G1 と G3 を違う CPU で測ったら、時間の比を出さない**（G3 は満たさない）。"""
    other = {"cpu_model": "AMD EPYC 7B12", "cpus": 8}
    study = report.study_of(_fg_results(cpu=other), None, _same())
    assert study.stage_g is not None
    check = study.stage_g.verdicts["G3"].checks[0]
    assert check.time_ratio is None and not check.fast_enough
    assert report.time_ratio(study.results["F1"], "G2") is None


# ── Q7 ────────────────────────────────────────────────────────
def test_q7_compares_g1_with_the_chosen_family() -> None:
    """**族が FLG なら G1 と FLG**（全日は直近 28 日より +1%）。満たせば全日。"""
    study = report.study_of(_fg_results(), None, _same())
    rows = study.rows
    assert rows is not None
    assert rows.pair == ("G1", "FLG")
    assert rows.all_days is True
    assert [one.noise for one in rows.checks] == pytest.approx([NOISE_G, NOISE_G])
    text = report.to_markdown(study, {})
    assert "**結論**：全日（A1）の行で当てはめる" in text
    headline = text.split("### まとめ")[1].split("## 9.")[0]
    assert "| 折り | A1 | FL | LG | FLG | G1 | G2 |" in headline
    assert "| F1 | +2.000% | +1.500% | +1.000% | +2.000% | +3.000% | +3.200% |" in headline


def test_q7_without_a_family_compares_the_stage_one_arms() -> None:
    """**どの族も満たさなければ v4 のまま**で、Q7 は段 1 の A1 と A0（雑音も段 1）。"""
    results = {
        fold: {**by_arm, **{arm: _result(fold, arm, 0.1) for arm in STAGE_F}}
        for fold, by_arm in _results().items()
    }
    study = report.study_of(results, None, _same())
    assert study.stage_f is not None
    assert (study.stage_f.family.arm, study.stage_f.family.pending) == (None, False)
    rows = study.rows
    assert rows is not None and rows.pair == ("A1", "A0")
    assert [one.noise for one in rows.checks] == pytest.approx([1e-4, 1e-4])
    assert rows.all_days is True


def test_q7_waits_for_the_pair_in_both_folds() -> None:
    results = _fg_results()
    del results["F2"]["G1"]  # type: ignore[attr-defined]
    study = report.study_of(results, None, _same())
    assert study.rows is not None and study.rows.all_days is None
    assert "まだ言えない（G1・FLG が F1・F2 でそろっていない）" in report.to_markdown(study, {})


# ── JSON ──────────────────────────────────────────────────────
def test_the_json_carries_the_new_stages() -> None:
    study = report.study_of(_fg_results(), None, _same())
    found = report.to_json(study, {"コード": "abc"})
    assert found["format"] == 2
    assert found["rerun"] == {
        "identical": True,
        "probability_gap": 0.0,
        "artifact": found["rerun"]["artifact"],  # type: ignore[index]
    }
    assert found["stage_f"]["family"]["arm"] == "FLG"  # type: ignore[index]
    assert found["stage_g"]["choice"]["chosen"] == "G2"  # type: ignore[index]
    assert found["q7"]["pair"] == ["G1", "FLG"]  # type: ignore[index]
    rules = found["rules"]
    assert rules["knob_floors"] == {"G2": 0.001, "G3": 0.002, "G4": 0.003}  # type: ignore[index]
    json.dumps(found, ensure_ascii=False)
