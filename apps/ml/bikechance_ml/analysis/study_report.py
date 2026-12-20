"""学習の窓の調べの比べを、判定と表にする（`docs/261219_PLAN_memory.md` §4.5〜§4.7・§5.4・
§15.2・§16.3・§17.2）。

**計算だけ。** 読むのは `analysis/window_study.py`。ここは読んだものを受け取り、判定を
組み立て、Markdown と JSON にする。数の計算と規則は `analysis/study_compare.py` にある。
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.analysis.study_arms import ARMS, FOLDS, NOISE_ARM, REFERENCE_ARM
from bikechance_ml.eval.metrics import ReliabilityBin

#: JSON の書式の版（2：段 F・G・Q7・A0e の確かめを足した）。
FORMAT: Final[int] = 2
#: 判定に使う腕（Q1・Q2）。
VERDICT_ARMS: Final[tuple[str, ...]] = (
    *compare.STAGE1_ARMS,
    *compare.SMALL_BUDGET_ARMS,
    *compare.LARGE_BUDGET_ARMS,
)
COL_WISE_ARM: Final[str] = "C0"
LATER_STARTS: Final[Mapping[str, tuple[str, ...]]] = {"A3": compare.MAIN_FOLDS, "A1+": ("F1",)}
KIB_PER_GIB: Final[int] = 1024 * 1024
SECONDS_PER_MINUTE: Final[float] = 60.0
PERCENT: Final[float] = 100.0
YES: Final[str] = "○"
NO: Final[str] = "×"
NONE: Final[str] = "—"


# ── 読んだもの ────────────────────────────────────────────────
@dataclass(frozen=True)
class ArmFacts:
    """予測の表のメタデータと測った値のうち、比べに使うもの。"""

    n_fit: int
    n_eval: int
    ece_passes: bool
    ece: Mapping[str, object]
    served: Mapping[str, object]
    gates: Mapping[str, object]
    thinning: object
    software: Mapping[str, object]
    #: B2 の作り方（報告書の「気候値」と同じ 1 行。学習の最終日の版のプロファイルのはず。§4.4）
    climate: str
    seconds: float | None
    peak_kib: int | None
    #: 常駐の高水位が最後の値に届いた段（`jobs/memory_trace.py` の印）
    peak_phase: str | None
    #: 検証の行すべてを歩く秒の見積り（`fit_lightgbm._timing_rows`。段 G の G3）
    predict_seconds: float | None = None
    #: 走らせた機械（CPU とコアの数）。**G3 の時間の比は、同じ機械の回どうしだけで見る**
    machine: str | None = None


@dataclass(frozen=True)
class ArmResult:
    """1 回ぶんの比べの材料。**確率の列は持たない**（腕が多いと載らない）。"""

    fold: str
    arm: str
    scores: compare.Scores
    reliability: Mapping[str, tuple[ReliabilityBin, ...]]
    reference_gap: float
    facts: ArmFacts


def facts_from(
    table_facts: Mapping[str, object],
    measured: Mapping[str, object] | None,
    trace: Sequence[Mapping[str, object]],
) -> ArmFacts:
    """予測の表のメタデータ（`fit_lightgbm.prediction_facts`）と測った値から拾う。"""
    one = _only_candidate(table_facts)
    ece = _mapping(one.get("ece"), "ece")
    return ArmFacts(
        n_fit=_int(table_facts.get("n_fit"), "n_fit"),
        n_eval=_int(table_facts.get("n_eval"), "n_eval"),
        ece_passes=ece.get("passes") is True,
        ece=ece,
        served=_mapping(one.get("served"), "served"),
        gates={"horizons": one.get("horizons"), "cells": one.get("cells")},
        thinning=table_facts.get("thinning"),
        software=_mapping(table_facts.get("software"), "software"),
        climate=str(table_facts.get("climate") or NONE),
        seconds=_number(measured, "seconds"),
        peak_kib=_whole(measured, "peak_kib"),
        peak_phase=peak_phase(trace),
        predict_seconds=_number(_optional_mapping(one.get("timing")), "predict_seconds"),
        machine=machine_text(measured),
    )


def machine_text(measured: Mapping[str, object] | None) -> str | None:
    """機械を 1 行で（CPU の名前とコアの数）。**CPU の名前が無ければ `None`**（段 1 の回）。"""
    machine = _optional_mapping(None if measured is None else measured.get("machine"))
    model = None if machine is None else machine.get("cpu_model")
    if not isinstance(model, str) or not model:
        return None
    return f"{model}・{_whole(machine, 'cpus')} コア"


def _only_candidate(table_facts: Mapping[str, object]) -> Mapping[str, object]:
    found = _mapping(table_facts.get("candidates"), "candidates")
    if len(found) != 1:
        raise ValueError(f"候補はちょうど 1 つのはずです: {sorted(found)}")
    return _mapping(next(iter(found.values())), "candidate")


def peak_phase(trace: Sequence[Mapping[str, object]]) -> str | None:
    """**高水位が最後の値に初めて届いた印。** 山はその印の手前の段で出た。"""
    marks = [
        (str(one.get("phase")), value)
        for one in trace
        if isinstance(value := one.get("hwm_kib"), int)
    ]
    if not marks:
        return None
    top = max(value for _, value in marks)
    return next(phase for phase, value in marks if value == top)


# ── 判定を組み立てる ──────────────────────────────────────────
#: 折り → 腕 → 結果。
type Results = Mapping[str, Mapping[str, ArmResult]]


@dataclass(frozen=True)
class StageF:
    """段 F（§16.3）：族の判定（基準は A0、雑音は A0s）と選び、足した単調制約。"""

    verdicts: Mapping[str, compare.Verdict]
    family: compare.FamilyChoice
    constraints: compare.ConstraintChoice


@dataclass(frozen=True)
class StageG:
    """段 G（§17.2）：雑音 noise_G（G1s と G1 の差）、つまみの判定と選び。"""

    noise: Mapping[str, float]
    verdicts: Mapping[str, compare.KnobVerdict]
    choice: compare.KnobChoice


@dataclass(frozen=True)
class Study:
    """比べの全体（§4.6 の段 1〜3 と R0、§16.3 の段 F、§17.2 の段 G、§15.2 の Q7）。"""

    results: Results
    noise: Mapping[str, float]
    verdicts: Mapping[str, compare.Verdict]
    form: compare.FormChoice
    col_wise: compare.ColWise
    later: tuple[compare.LaterStart, ...]
    r0: compare.ArtifactGap | None
    rerun: compare.RerunCheck | None = None
    stage_f: StageF | None = None
    stage_g: StageG | None = None
    #: Q7。**段 F の族が決まるまでは `None`**
    rows: compare.RowsChoice | None = None


def study_of(
    results: Results, r0: compare.ArtifactGap | None, rerun: compare.RerunCheck | None = None
) -> Study:
    noise = noise_of(results)
    scores = scores_of(results)
    verdicts = {arm: verdict_of(arm, results) for arm in VERDICT_ARMS if ran(arm, results)}
    stage_f = stage_f_of(results, noise, rerun)
    stage_g = stage_g_of(results)
    return Study(
        results=results,
        noise=noise,
        verdicts=verdicts,
        form=compare.choose_form(verdicts, scores, noise),
        col_wise=col_wise_of(results),
        later=tuple(
            compare.later_start(arm, scores, noise, folds)
            for arm, folds in LATER_STARTS.items()
            if ran(arm, results)
        ),
        r0=r0,
        rerun=rerun,
        stage_f=stage_f,
        stage_g=stage_g,
        rows=rows_of(results, stage_f.family, noise, stage_g.noise),
    )


def ran(arm: str, results: Results) -> bool:
    """どれかの折りで済んだか。"""
    return any(arm in by_arm for by_arm in results.values())


# ── 段 F（§16.3）────────────────────────────────────────────────
def stage_f_of(
    results: Results, noise: Mapping[str, float], rerun: compare.RerunCheck | None
) -> StageF:
    """族の判定は段 1 と同じ規則（`verdict_of`）。**A0e の確かめが済むまで、族は選ばない。**"""
    verdicts = {arm: verdict_of(arm, results) for arm in compare.FAMILY_ARMS if ran(arm, results)}
    family = compare.choose_family(verdicts)
    return StageF(
        verdicts=verdicts,
        family=family if family.pending else gated_by_rerun(family, rerun),
        constraints=compare.choose_constraints(scores_of(results), noise),
    )


def gated_by_rerun(
    family: compare.FamilyChoice, rerun: compare.RerunCheck | None
) -> compare.FamilyChoice:
    """**段 1 の A0 を使い回してよいと分かるまで、族を言わない**（§5.6・§16.3）。"""
    if rerun is None:
        reason = "F1 の A0e（段 1 の A0 と同じ森かの確かめ）を待つ"
    elif not rerun.identical:
        reason = "A0e が段 1 の A0 と違う。基準（A0・A0s・A1）を、いまのコードで走らせ直す"
    else:
        return family
    return compare.FamilyChoice(None, True, family.best_gain, reason)


# ── 段 G（§17.2）────────────────────────────────────────────────
def stage_g_of(results: Results) -> StageG:
    noise = knob_noise_of(results)
    verdicts = {
        arm: knob_verdict_of(arm, results) for arm in compare.KNOB_ARMS if ran(arm, results)
    }
    return StageG(noise, verdicts, compare.choose_knobs(verdicts, scores_of(results), noise))


def knob_noise_of(results: Results) -> dict[str, float]:
    """折りごとの noise_G（G1s と G1 の差の大きさ。全体）。"""
    base, other = compare.KNOB_BASE_ARM, compare.KNOB_NOISE_ARM
    return {
        fold: abs(compare.gain(by_arm[other].scores, by_arm[base].scores))
        for fold, by_arm in results.items()
        if {base, other} <= set(by_arm)
    }


def knob_verdict_of(arm: str, results: Results) -> compare.KnobVerdict:
    """主の折りで、つまみの腕を G1 と比べる。"""
    needed = {arm, compare.KNOB_BASE_ARM, compare.KNOB_NOISE_ARM}
    checks = tuple(
        compare.knob_check(
            fold,
            arm,
            {name: one.scores for name, one in results[fold].items()},
            results[fold][arm].facts.ece_passes,
            time_ratio(results[fold], arm),
        )
        for fold in compare.MAIN_FOLDS
        if needed <= set(results.get(fold, {}))
    )
    return compare.KnobVerdict(arm, checks)


def time_ratio(by_arm: Mapping[str, ArmResult], arm: str) -> float | None:
    """G3 の予測の時間の比（G1 に対して）。**同じ機械で測った回どうしだけ**（違えば `None`）。"""
    if arm != compare.LEAVES_ARM:
        return None
    ours, base = by_arm[arm].facts, by_arm[compare.KNOB_BASE_ARM].facts
    if ours.machine is None or ours.machine != base.machine:
        return None
    return _ratio(ours.predict_seconds, base.predict_seconds)


# ── Q7（§15.2）──────────────────────────────────────────────────
def rows_of(
    results: Results,
    family: compare.FamilyChoice,
    stage1_noise: Mapping[str, float],
    knob_noise: Mapping[str, float],
) -> compare.RowsChoice | None:
    """**段 F の族が決まるまで言わない。** 族が無ければ、段 1 の A1 と A0 を段 1 の雑音で見る。"""
    if family.pending:
        return None
    pair = compare.ROWS_PAIRS[family.arm]
    noise = stage1_noise if family.arm is None else knob_noise
    checks = tuple(
        compare.rows_check(
            fold,
            pair,
            {name: one.scores for name, one in results[fold].items()},
            noise[fold],
            results[fold][pair[0]].facts.ece_passes,
        )
        for fold in compare.MAIN_FOLDS
        if set(pair) <= set(results.get(fold, {})) and fold in noise
    )
    return compare.RowsChoice(pair, checks)


def scores_of(results: Results) -> compare.FoldScores:
    return {
        fold: {arm: one.scores for arm, one in by_arm.items()} for fold, by_arm in results.items()
    }


def noise_of(results: Results) -> dict[str, float]:
    """折りごとの雑音（A0s と A0 の差の大きさ。全体）。"""
    return {
        fold: abs(compare.gain(by_arm[NOISE_ARM].scores, by_arm[REFERENCE_ARM].scores))
        for fold, by_arm in results.items()
        if {NOISE_ARM, REFERENCE_ARM} <= set(by_arm)
    }


def verdict_of(arm: str, results: Results) -> compare.Verdict:
    """主の折りと、あれば F3 で規則 1・3・4 を見て、段 1 の判定にする。"""
    checks = tuple(
        compare.fold_check(
            fold,
            results[fold][arm].scores,
            results[fold][REFERENCE_ARM].scores,
            results[fold][NOISE_ARM].scores,
            results[fold][arm].facts.ece_passes,
        )
        for fold in (*compare.MAIN_FOLDS, compare.TIEBREAK_FOLD)
        if {arm, REFERENCE_ARM, NOISE_ARM} <= set(results.get(fold, {}))
    )
    return compare.Verdict(arm, checks)


def col_wise_of(results: Results) -> compare.ColWise:
    checks = tuple(
        compare.col_wise_check(
            fold,
            by_arm[COL_WISE_ARM].scores,
            by_arm[REFERENCE_ARM].scores,
            by_arm[NOISE_ARM].scores,
            _ratio(by_arm[COL_WISE_ARM].facts.seconds, by_arm[REFERENCE_ARM].facts.seconds),
        )
        for fold, by_arm in results.items()
        if {COL_WISE_ARM, REFERENCE_ARM, NOISE_ARM} <= set(by_arm)
    )
    return compare.ColWise(checks)


def _ratio(top: float | None, bottom: float | None) -> float | None:
    if top is None or bottom is None or bottom <= 0:
        return None
    return top / bottom


# ── Markdown ──────────────────────────────────────────────────
def to_markdown(study: Study, header: Mapping[str, str]) -> str:
    parts = [
        *_title(header),
        *_q1_section(study),
        *_q2_section(study),
        *_q3_section(study),
        *_q4_section(study),
        *_r0_section(study),
        *_stage_f_section(study),
        *_stage_g_section(study),
        *_q7_section(study),
        *_slices_section(study),
        *_quality_section(study),
        *_served_section(study),
        *_weight_section(study),
        *_alignment_section(study),
    ]
    return "\n".join(parts) + "\n"


def _title(header: Mapping[str, str]) -> list[str]:
    lines = ["# 学習の窓の調べ：比べ", ""]
    lines += [f"- **{key}**：{value}" for key, value in header.items()]
    lines += [
        "- **規則**：`docs/261219_PLAN_memory.md` §4.6。数はすべて"
        " `analysis/study_compare.py` の定数で判定した（走らせる前に固定。MEM-05）",
        "- **改善**は A0 に対する重み付き Brier の改善"
        "（2 系統 × 2 ターゲットを合わせる。正なら良い）",
        "",
    ]
    return lines


def _q1_section(study: Study) -> list[str]:
    lines = ["## 1. Q1：学習の日を増やすと良くなるか（段 1）", ""]
    stage1 = [study.verdicts[arm] for arm in compare.STAGE1_ARMS if arm in study.verdicts]
    if not stage1:
        return [*lines, "（段 1 の腕がまだ走っていない）", ""]
    return [*lines, *_verdict_table(stage1), *_q1_conclusion(study.verdicts), ""]


def _verdict_table(verdicts: Sequence[compare.Verdict]) -> list[str]:
    lines = [
        "| 腕 | 折り | 改善 | 雑音 | しきい値 | 規則 1 | 良い日 | バケツ 0 | バケツ 1 | バケツ 2 "
        "| 夕方〜夜 × 雨 | 規則 3 | ECE | 折りで満たす |",
        "|---|---|---:|---:|---:|:-:|---:|---:|---:|---:|---:|:-:|:-:|:-:|",
    ]
    for verdict in verdicts:
        lines += [_check_row(verdict.arm, check) for check in verdict.checks]
        lines.append(_verdict_row(verdict))
    return lines


def _check_row(arm: str, check: compare.FoldCheck) -> str:
    weak = [_weak_cell(check, where) for where in compare.WEAK_FLOORS]
    cells = [
        arm,
        check.fold,
        _pct(check.improvement),
        _pct(check.noise, sign=False),
        _pct(check.threshold, sign=False),
        _mark(check.rule1),
        f"{check.better_days}/{check.days}",
        *weak,
        _mark(check.rule3),
        _mark(check.ece_passes),
        _mark(check.passes),
    ]
    return _row(cells)


def _weak_cell(check: compare.FoldCheck, where: tuple[str, str]) -> str:
    value = check.weak.get(where)
    return NONE if value is None else _pct(value)


def _verdict_row(verdict: compare.Verdict) -> str:
    days = f"{verdict.better_days}/{verdict.days}（要 {verdict.days_needed}）"
    return (
        f"| **{verdict.arm}** | **判定** | 平均 {_pct(verdict.mean_improvement)} | | | | {days} "
        f"| | | | | | | **{verdict.outcome}** |"
    )


def _q1_conclusion(verdicts: Mapping[str, compare.Verdict]) -> list[str]:
    """**「止める」は、A5・A1 がどちらも FAIL と決まったときだけ**（走っていない腕を数えない）。"""
    arms = compare.STAGE1_ARMS
    outcomes = {arm: verdicts[arm].outcome for arm in arms if arm in verdicts}
    waiting = compare.unsettled(verdicts, arms, compare.STAGE1_SETTLED)
    if compare.PASS in outcomes.values():
        text = "日を増やすと良くなる（満たす腕：" + _names(outcomes, compare.PASS) + "）"
    elif compare.SPLIT in outcomes.values():
        text = (
            "片方の折りでだけ満たす（" + _names(outcomes, compare.SPLIT) + "）→ 段 3 の F3 で決める"
        )
    elif waiting:
        text = f"主の折りがそろっていない（{waiting}）"
    else:
        text = "満たす腕が無い → 止める（D-49 の作りのまま）"
    return ["", f"**結論**：{text}"]


def _names(outcomes: Mapping[str, str], wanted: str) -> str:
    return "・".join(arm for arm, outcome in outcomes.items() if outcome == wanted)


def _q2_section(study: Study) -> list[str]:
    lines = ["## 2. Q2：どの形で載せるか（段 2）", ""]
    thinned = [study.verdicts[arm] for arm in VERDICT_ARMS[2:] if arm in study.verdicts]
    if thinned:
        lines += [*_verdict_table(thinned), ""]
    form = study.form
    best = NONE if form.best_gain is None else _pct(form.best_gain)
    lines += [
        f"- **段 1 の最良の改善 G**：{best}（8 割は {_eighty(form.best_gain)}）",
        f"- **形**：**{form.form}**（{form.arm or NONE}）。{form.reason}",
        "",
    ]
    return lines


def _eighty(best: float | None) -> str:
    return NONE if best is None else _pct(best * compare.SHARE_OF_BEST)


def _q3_section(study: Study) -> list[str]:
    lines = ["## 3. Q3：列ごとの作り（C0）は森を悪くしないか（段 2）", ""]
    checks = study.col_wise.checks
    if not checks:
        return [*lines, "（C0 がまだ走っていない）", ""]
    header = " | ".join(_slice_name(where) for where in compare.COL_WISE_SLICES)
    lines += [
        f"| 折り | {header} | 時間の比 | 差は雑音と ±0.1% の内 | 時間は 1.5 倍の内 | 満たす |",
        "|---|" + "---:|" * len(compare.COL_WISE_SLICES) + "---:|:-:|:-:|:-:|",
    ]
    lines += [_col_wise_row(check) for check in checks]
    return [*lines, "", f"**結論**：{_col_wise_text(study.col_wise)}", ""]


def _col_wise_text(col_wise: compare.ColWise) -> str:
    """**F1・F2 がそろうまで言わない**（§4.6 は、どちらの折りでも満たすことを求める）。"""
    if col_wise.lacking:
        return f"まだ言えない（{'・'.join(col_wise.lacking)} がそろっていない）"
    return f"L6（列ごと）は{'使ってよい' if col_wise.passes else '使わない'}"


def _col_wise_row(check: compare.ColWiseCheck) -> str:
    gaps = [
        NONE if where not in check.gaps else _gap_cell(*check.gaps[where])
        for where in compare.COL_WISE_SLICES
    ]
    ratio = NONE if check.time_ratio is None else f"{check.time_ratio:.2f}"
    marks = [_mark(check.within), _mark(check.fast_enough), _mark(check.passes)]
    return _row([check.fold, *gaps, ratio, *marks])


def _gap_cell(gap: float, noise: float) -> str:
    return f"{_pct(gap)}（雑音 {_pct(noise, sign=False)}）"


def _q4_section(study: Study) -> list[str]:
    lines = ["## 4. Q4：学習の始まりを変えるか（段 3）", ""]
    if not study.later:
        return [*lines, "（A3・A1+ がまだ走っていない）", ""]
    lines += ["| 腕 | 折り | A1 に対する改善 | 雑音の 2 倍 |", "|---|---|---:|---:|"]
    for later in study.later:
        lines += [
            f"| {later.arm} | {fold} | {_pct(value)} | {_twice(noise)} |"
            for fold, (value, noise) in later.by_fold.items()
        ]
    lines.append("")
    lines += [f"- **{one.arm}**：{_later_text(one)}" for one in study.later]
    return [*lines, ""]


def _twice(noise: float) -> str:
    return _pct(compare.NOISE_MULTIPLE * noise, sign=False)


def _later_text(later: compare.LaterStart) -> str:
    if not later.complete:
        return f"要る折り（{'・'.join(later.folds)}）がそろっていない"
    return "採る" if later.adopted else "採らない（A1 より雑音の 2 倍以上良い、に届かない）"


def _r0_section(study: Study) -> list[str]:
    lines = ["## 5. R0：いまの森の再現（§4.7）", ""]
    gap = study.r0
    if gap is None:
        return [*lines, "（R0 の成果物か、いまの森の写しが無い）", ""]
    lines += [
        "| ターゲット | 形 | 閾値の差の最大 | 葉の値の差の最大 | 違う欄 |",
        "|---|:-:|---:|---:|---|",
    ]
    lines += [_forest_row(one) for one in gap.forests]
    verdict = "一致" if gap.identical else "形は一致" if gap.same_structure else "違う"
    differing = "・".join(gap.differing) or "無し"
    return [*lines, "", f"**結論**：{verdict}（成果物の欄の違い：{differing}）", ""]


def _forest_row(one: compare.ForestGap) -> str:
    cells = [
        one.target,
        _mark(one.same_structure),
        _float(one.threshold_gap),
        _float(one.value_gap),
        "・".join(one.differing) or NONE,
    ]
    return _row(cells)


def _stage_f_section(study: Study) -> list[str]:
    lines = ["## 6. 段 F：足す列の族（§16.3。基準は段 1 の A0、雑音は A0s）", ""]
    lines += [f"- **確かめ（A0e）**：{_rerun_text(study.rerun)}", ""]
    stage = study.stage_f
    if stage is None or not stage.verdicts:
        return [*lines, "（FL・LG・FLG がまだ走っていない）", ""]
    lines += _verdict_table([stage.verdicts[arm] for arm in stage.verdicts])
    family = stage.family
    chosen = "まだ選ばない" if family.pending else family.arm or "v4 のまま"
    lines += ["", f"**結論**：**{chosen}**。{family.reason}", ""]
    return [*lines, *_constraint_lines(stage.constraints), ""]


def _rerun_text(rerun: compare.RerunCheck | None) -> str:
    if rerun is None:
        return "F1 の A0e がまだ走っていない（段 1 の A0 を使い回してよいか、まだ言えない）"
    forests = "・".join(_forest_text(one) for one in rerun.gap.forests) or NONE
    differing = "・".join(rerun.gap.differing) or "無し"
    verdict = "同じ。段 1 の A0・A0s・A1 を使い回す" if rerun.identical else "**違う**"
    return (
        f"F1 の A0e（いまのコード）と段 1 の A0：森 {forests}、欄の違い {differing}、"
        f"確率の差の最大 {_float(rerun.probability_gap)} → {verdict}"
    )


def _forest_text(one: compare.ForestGap) -> str:
    if not one.same_structure:
        return f"{one.target} は形が違う"
    gaps = f"閾値 {_float(one.threshold_gap)}・葉 {_float(one.value_gap)}"
    return f"{one.target} は{'一致' if one.identical else '値が違う'}（差の最大 {gaps}）"


def _constraint_lines(choice: compare.ConstraintChoice) -> list[str]:
    lines = ["| 折り | FLG に対する FLG− の改善 | 雑音の 2 倍 |", "|---|---:|---:|"]
    lines += [
        f"| {fold} | {_pct(value)} | {_twice(noise)} |"
        for fold, (value, noise) in choice.by_fold.items()
    ]
    drop = choice.drop
    text = (
        "まだ言えない（F1・F2 がそろっていない）"
        if drop is None
        else "外す"
        if drop
        else "外さない"
    )
    return [*lines, "", f"- **足した単調制約**：{text}"]


def _stage_g_section(study: Study) -> list[str]:
    lines = ["## 7. 段 G：森のつまみ（§17.2。基準は G1、雑音は G1s）", ""]
    stage = study.stage_g
    if stage is None or not stage.verdicts:
        return [*lines, "（G2・G3・G4 がまだ走っていない）", ""]
    lines += [f"- **noise_G**（G1s と G1 の差）：{_noise_text(stage.noise)}"]
    lines += [f"- **G4 の予算の承認**（CHAL-05）：{_mark(compare.TREES_BUDGET_APPROVED)}", ""]
    lines += _knob_table(tuple(stage.verdicts.values()))
    choice = stage.choice
    chosen = "まだ選ばない" if choice.pending else choice.chosen or NONE
    return [*lines, "", f"**結論**：**{chosen}**。{choice.reason}", ""]


def _knob_table(verdicts: Sequence[compare.KnobVerdict]) -> list[str]:
    weak = " | ".join(_slice_name(where) for where in compare.WEAK_FLOORS)
    lines = [
        f"| 腕 | 折り | G1 に対する改善 | noise_G | しきい値 | 線を越える | {weak} | ECE "
        "| 時間の比 | 満たす |",
        "|---|---|---:|---:|---:|:-:|" + "---:|" * len(compare.WEAK_FLOORS) + ":-:|---:|:-:|",
    ]
    for verdict in verdicts:
        lines += [_knob_row(verdict.arm, check) for check in verdict.checks]
        lines.append(_knob_verdict_row(verdict))
    return lines


def _knob_row(arm: str, check: compare.KnobCheck) -> str:
    weak = [_weak_value(check.weak, where) for where in compare.WEAK_FLOORS]
    cells = [arm, check.fold, _pct(check.improvement), _pct(check.noise, sign=False)]
    cells += [_pct(check.threshold, sign=False), _mark(check.gains_enough), *weak]
    cells += [_mark(check.ece_passes), _time_cell(check), _mark(check.passes)]
    return _row(cells)


def _weak_value(weak: Mapping[tuple[str, str], float], where: tuple[str, str]) -> str:
    value = weak.get(where)
    return NONE if value is None else _pct(value)


def _time_cell(check: compare.KnobCheck) -> str:
    """G3 だけが見る。**比が無ければ「—」**（同じ機械の回が無い・時間が無い）。"""
    if not check.needs_time:
        return NONE
    ratio = NONE if check.time_ratio is None else f"{check.time_ratio:.2f}"
    return f"{ratio}（上限 {compare.LEAVES_TIME_RATIO:.2f}）"


def _knob_verdict_row(verdict: compare.KnobVerdict) -> str:
    blanks = ["" for _ in range(4 + len(compare.WEAK_FLOORS) + 2)]
    cells = [f"**{verdict.arm}**", "**判定**", f"平均 {_pct(verdict.mean_improvement)}", *blanks]
    return _row([*cells[:-1], f"**{verdict.outcome}**"])


def _q7_section(study: Study) -> list[str]:
    lines = ["## 8. Q7：全日の行は、直近 28 日より悪くないか（§15.2）", ""]
    rows = study.rows
    if rows is None:
        return [*lines, "（段 F の族が決まるまで言わない）", "", *_headline(study)]
    ours, theirs = rows.pair
    weak = " | ".join(_slice_name(where) for where in compare.WEAK_FLOORS)
    lines += [
        f"| 折り | {ours} の {theirs} に対する改善 | −雑音 | {weak} | ECE | 満たす |",
        "|---|---:|---:|" + "---:|" * len(compare.WEAK_FLOORS) + ":-:|:-:|",
    ]
    lines += [_rows_row(check) for check in rows.checks]
    return [*lines, "", f"**結論**：{_rows_text(rows)}", "", *_headline(study)]


def _rows_row(check: compare.RowsCheck) -> str:
    weak = [_weak_value(check.weak, where) for where in compare.WEAK_FLOORS]
    cells = [check.fold, _pct(check.improvement), _pct(-check.noise), *weak]
    return _row([*cells, _mark(check.ece_passes), _mark(check.passes)])


def _rows_text(rows: compare.RowsChoice) -> str:
    if rows.all_days is None:
        return f"まだ言えない（{'・'.join(rows.pair)} が F1・F2 でそろっていない）"
    if rows.all_days:
        return "全日（A1）の行で当てはめる"
    return "直近 28 日と強い雨の夜（D-49）の行にする（列は段 F で選んだ族。§15.2）"


#: まとめの表の腕（段 1 の A0 に対する改善）。
HEADLINE_ARMS: Final[tuple[str, ...]] = ("A1", *compare.FAMILY_ARMS, compare.KNOB_BASE_ARM)


def _headline(study: Study) -> list[str]:
    """段 1 の A0 に対する改善（資料に載せる数。判定には使わない）。"""
    chosen = None if study.stage_g is None else study.stage_g.choice.chosen
    arms = [*HEADLINE_ARMS, *([chosen] if chosen and chosen not in HEADLINE_ARMS else [])]
    lines = ["### まとめ：段 1 の A0 に対する改善（参考。判定には使わない）", ""]
    lines += [_row(["折り", *arms]), _row(["---", *("---:" for _ in arms)])]
    for fold, by_arm in study.results.items():
        if fold in compare.MAIN_FOLDS and REFERENCE_ARM in by_arm:
            lines.append(_row([fold, *(_gain_cell(by_arm, arm) for arm in arms)]))
    return [*lines, ""]


def _gain_cell(by_arm: Mapping[str, ArmResult], arm: str) -> str:
    if arm not in by_arm:
        return NONE
    return _pct(compare.gain(by_arm[arm].scores, by_arm[REFERENCE_ARM].scores))


def _slices_section(study: Study) -> list[str]:
    lines = ["## 9. 折りごとの切り口（A0 の Brier と、腕ごとの改善）", ""]
    for fold, by_arm in study.results.items():
        if REFERENCE_ARM in by_arm:
            lines += _fold_tables(fold, by_arm)
    return lines


#: 切り口の表の並び（§4.5）。
SLICE_GROUPINGS: Final[tuple[str, ...]] = (
    compare.OVERALL,
    compare.DAY,
    compare.SYSTEM_TARGET,
    compare.BUCKET,
    compare.HORIZON,
    compare.EVENING,
)


def _fold_tables(fold: str, by_arm: Mapping[str, ArmResult]) -> list[str]:
    arms = [arm for arm in ARMS if arm in by_arm and arm != REFERENCE_ARM]
    days = FOLDS[fold].evaluate if fold in FOLDS else ()
    span = f"{days[0]}〜{days[-1]}" if days else NONE
    reference = by_arm[REFERENCE_ARM].scores
    others = {arm: by_arm[arm].scores for arm in arms}
    tables = [_slice_table(grouping, reference, others) for grouping in SLICE_GROUPINGS]
    return [f"### {fold}（検証 {span}）", "", *(line for table in tables for line in table)]


def _slice_table(
    grouping: str, reference: compare.Scores, others: Mapping[str, compare.Scores]
) -> list[str]:
    """基準の腕の Brier と、ほかの腕の改善。**腕が基準だけでも表の形は崩さない。**"""
    header = _row([_grouping_name(grouping), REFERENCE_ARM, *others])
    rule = _row(["---", "---:", *("---:" for _ in others)])
    rows = [
        _row(
            [
                label,
                f"{brier:.5f}",
                *(_pct(compare.gain(arm, reference, grouping, label)) for arm in others.values()),
            ]
        )
        for label, brier in reference.brier.get(grouping, {}).items()
    ]
    return [header, rule, *rows, ""]


def _row(cells: Sequence[str]) -> str:
    """Markdown の表の 1 行。"""
    return "| " + " | ".join(cells) + " |"


def _quality_section(study: Study) -> list[str]:
    lines = [
        "## 10. 確率の質",
        "",
        "ECE の合否と最大は本番の決め方（分位 15 区間、水平・バケツ・曜日種別ごと）。"
        "信頼度の差は等幅 10 区間（系統はまとめる）で、合否には使わない。",
        "",
        "| 折り | 腕 | ECE の合否 | 水平の最大 | 曜日種別の最大 "
        "| 信頼度の差（自転車） | （返却） | B3 の差の最大 |",
        "|---|---|:-:|---:|---:|---:|---:|---:|",
    ]
    for fold, by_arm in study.results.items():
        lines += [_quality_row(fold, one) for one in _ordered(by_arm)]
    return [*lines, ""]


def _quality_row(fold: str, one: ArmResult) -> str:
    ece = one.facts.ece
    gaps = [_float(compare.reliability_gap(one.reliability[t]), 4) for t in ("bike", "dock")]
    cells = [
        fold,
        one.arm,
        _mark(one.facts.ece_passes),
        _float(_number(ece, "horizon_max"), 4),
        _float(_number(ece, "dow_type_max"), 4),
        *gaps,
        f"{one.reference_gap:.1e}",
    ]
    return _row(cells)


def _served_section(study: Study) -> list[str]:
    lines = [
        "## 11. 配る形（門を当てた形の、B3 に対する改善。検証日ぜんぶ）",
        "",
        "| 折り | 腕 | 改善（水平の門） | 森の割合 | 改善（セルの門） | 森の割合 "
        "| 通る水平 | 通るセル |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for fold, by_arm in study.results.items():
        lines += [_served_row(fold, one) for one in _ordered(by_arm)]
    return [*lines, ""]


def _served_row(fold: str, one: ArmResult) -> str:
    whole = _mapping(one.facts.served.get("whole"), "served.whole")
    cells = [fold, one.arm]
    for unit in ("horizon", "cell"):
        served = whole.get(unit)
        found = served if isinstance(served, dict) else {}
        cells += [_pct_or_none(found.get("improvement")), _pct_or_none(found.get("forest_share"))]
    cells += [_passed(one.facts.gates.get("horizons")), _passed(one.facts.gates.get("cells"))]
    return _row(cells)


def _weight_section(study: Study) -> list[str]:
    lines = [
        "## 12. 重さ",
        "",
        "| 折り | 腕 | 学習の行 | 検証の行 | 山（GiB） | 山の段 | 時間（分） "
        "| 予測（秒。見積り） |",
        "|---|---|---:|---:|---:|---|---:|---:|",
    ]
    for fold, by_arm in study.results.items():
        lines += [_weight_row(fold, one) for one in _ordered(by_arm)]
    return [*lines, ""]


def _weight_row(fold: str, one: ArmResult) -> str:
    facts = one.facts
    peak = NONE if facts.peak_kib is None else f"{facts.peak_kib / KIB_PER_GIB:.2f}"
    minutes = NONE if facts.seconds is None else f"{facts.seconds / SECONDS_PER_MINUTE:.1f}"
    cells = [fold, one.arm, f"{facts.n_fit:,}", f"{facts.n_eval:,}", peak]
    predict = NONE if facts.predict_seconds is None else f"{facts.predict_seconds:.1f}"
    return _row([*cells, facts.peak_phase or NONE, minutes, predict])


def _alignment_section(study: Study) -> list[str]:
    worst = max(
        (one.reference_gap for by_arm in study.results.values() for one in by_arm.values()),
        default=0.0,
    )
    return [
        "## 13. 揃いの確かめ",
        "",
        "- **検証の行**：どの折りでも、全腕の鍵・答え・重み・台数・雨の列が基準の腕と同じ"
        "（違えば比べる前に止まる）",
        "- **B3 を当てはめた日**：どの折りでも、全腕が基準の腕と同じ（学習の最後の 7 日）",
        f"- **B3 の確率の差の最大**：{worst:.1e}（許容 {compare.B3_TOLERANCE:.0e}）",
        f"- **B2 の作り方**：{_per_fold(study, lambda facts: facts.climate)}",
        f"- **版**：{_per_fold(study, _versions)}",
        f"- **雑音（A0s と A0 の差）**：{_noise_text(study.noise)}",
        "",
    ]


def _per_fold(study: Study, read: Callable[[ArmFacts], str]) -> str:
    """折りごとの値。**腕で違えば印を付ける**（同じ作り・同じ版で比べている確かめ）。

    どの折りでも 1 つの同じ値なら、1 度だけ書く。
    """
    seen = {
        fold: sorted({read(one.facts) for one in by_arm.values()})
        for fold, by_arm in study.results.items()
    }
    distinct = {tuple(values) for values in seen.values()}
    if len(distinct) == 1 and len(only := next(iter(distinct))) == 1:
        return f"どの折りも {only[0]}"
    return "、".join(_fold_values(fold, values) for fold, values in seen.items()) or NONE


def _fold_values(fold: str, seen: Sequence[str]) -> str:
    mark = "" if len(seen) <= 1 else "（**腕で違う**）"
    return f"{fold}：{' / '.join(seen)}{mark}"


def _versions(facts: ArmFacts) -> str:
    return "・".join(f"{name} {value}" for name, value in sorted(facts.software.items()))


def _noise_text(noise: Mapping[str, float]) -> str:
    return "、".join(f"{fold} {_pct(value, sign=False)}" for fold, value in noise.items()) or NONE


# ── JSON ──────────────────────────────────────────────────────
def to_json(study: Study, header: Mapping[str, str]) -> dict[str, object]:
    """機械で読む形。**数は丸めない**（後で切り口を足して読む）。"""
    return {
        "format": FORMAT,
        "header": dict(header),
        "rules": rules_json(),
        "noise": dict(study.noise),
        "verdicts": {arm: _verdict_json(one) for arm, one in study.verdicts.items()},
        "form": _form_json(study.form),
        "col_wise": _col_wise_json(study.col_wise),
        "later_starts": [_later_json(one) for one in study.later],
        "r0": None if study.r0 is None else _r0_json(study.r0),
        "rerun": None if study.rerun is None else _rerun_json(study.rerun),
        "stage_f": None if study.stage_f is None else _stage_f_json(study.stage_f),
        "stage_g": None if study.stage_g is None else _stage_g_json(study.stage_g),
        "q7": None if study.rows is None else _rows_json(study.rows),
        "folds": {
            fold: {arm: _result_json(one) for arm, one in by_arm.items()}
            for fold, by_arm in study.results.items()
        },
    }


def rules_json() -> dict[str, object]:
    return {
        "improvement_min": compare.IMPROVEMENT_MIN,
        "noise_multiple": compare.NOISE_MULTIPLE,
        "day_share_min": str(compare.DAY_SHARE_MIN),
        "bucket_floor": compare.BUCKET_FLOOR,
        "evening_rain_floor": compare.EVENING_RAIN_FLOOR,
        "share_of_best": compare.SHARE_OF_BEST,
        "col_wise_limit": compare.COL_WISE_LIMIT,
        "col_wise_time_ratio": compare.COL_WISE_TIME_RATIO,
        "b3_tolerance": compare.B3_TOLERANCE,
        "family_share_of_best": compare.FAMILY_SHARE_OF_BEST,
        "knob_floors": dict(compare.KNOB_FLOORS),
        "leaves_time_ratio": compare.LEAVES_TIME_RATIO,
        "trees_budget_approved": compare.TREES_BUDGET_APPROVED,
    }


def _verdict_json(verdict: compare.Verdict) -> dict[str, object]:
    return {
        "outcome": verdict.outcome,
        "better_days": verdict.better_days,
        "days": verdict.days,
        "days_needed": verdict.days_needed,
        "mean_improvement": verdict.mean_improvement,
        "checks": [_check_json(one) for one in verdict.checks],
    }


def _check_json(check: compare.FoldCheck) -> dict[str, object]:
    return {
        "fold": check.fold,
        "improvement": check.improvement,
        "noise": check.noise,
        "threshold": check.threshold,
        "better_days": check.better_days,
        "days": check.days,
        "weak": {"/".join(where): value for where, value in check.weak.items()},
        "ece_passes": check.ece_passes,
        "rules": {"1": check.rule1, "3": check.rule3, "4": check.ece_passes},
        "passes": check.passes,
    }


def _form_json(form: compare.FormChoice) -> dict[str, object]:
    return {"form": form.form, "arm": form.arm, "best_gain": form.best_gain, "reason": form.reason}


def _col_wise_json(col_wise: compare.ColWise) -> dict[str, object]:
    return {
        "checks": [_col_wise_check_json(one) for one in col_wise.checks],
        "lacking": list(col_wise.lacking),
        "passes": col_wise.passes,
    }


def _col_wise_check_json(check: compare.ColWiseCheck) -> dict[str, object]:
    return {
        "fold": check.fold,
        "gaps": {
            "/".join(where): {"gain": gap, "noise": noise}
            for where, (gap, noise) in check.gaps.items()
        },
        "time_ratio": check.time_ratio,
        "within": check.within,
        "fast_enough": check.fast_enough,
        "passes": check.passes,
    }


def _later_json(later: compare.LaterStart) -> dict[str, object]:
    return {
        "arm": later.arm,
        "folds": list(later.folds),
        "by_fold": {fold: {"gain": v, "noise": n} for fold, (v, n) in later.by_fold.items()},
        "complete": later.complete,
        "adopted": later.adopted,
    }


def _rerun_json(rerun: compare.RerunCheck) -> dict[str, object]:
    return {
        "identical": rerun.identical,
        "probability_gap": rerun.probability_gap,
        "artifact": _r0_json(rerun.gap),
    }


def _stage_f_json(stage: StageF) -> dict[str, object]:
    family = stage.family
    return {
        "verdicts": {arm: _verdict_json(one) for arm, one in stage.verdicts.items()},
        "family": {
            "arm": family.arm,
            "pending": family.pending,
            "best_gain": family.best_gain,
            "reason": family.reason,
        },
        "constraints": {
            "by_fold": {
                fold: {"gain": value, "noise": noise}
                for fold, (value, noise) in stage.constraints.by_fold.items()
            },
            "drop": stage.constraints.drop,
        },
    }


def _stage_g_json(stage: StageG) -> dict[str, object]:
    choice = stage.choice
    return {
        "noise": dict(stage.noise),
        "verdicts": {arm: _knob_verdict_json(one) for arm, one in stage.verdicts.items()},
        "choice": {
            "passed": list(choice.passed),
            "combined": choice.combined,
            "chosen": choice.chosen,
            "pending": choice.pending,
            "reason": choice.reason,
        },
    }


def _knob_verdict_json(verdict: compare.KnobVerdict) -> dict[str, object]:
    return {
        "outcome": verdict.outcome,
        "approved": verdict.approved,
        "mean_improvement": verdict.mean_improvement,
        "checks": [
            {
                "fold": one.fold,
                "improvement": one.improvement,
                "noise": one.noise,
                "floor": one.floor,
                "threshold": one.threshold,
                "weak": {"/".join(where): value for where, value in one.weak.items()},
                "ece_passes": one.ece_passes,
                "time_ratio": one.time_ratio,
                "passes": one.passes,
            }
            for one in verdict.checks
        ],
    }


def _rows_json(rows: compare.RowsChoice) -> dict[str, object]:
    return {
        "pair": list(rows.pair),
        "all_days": rows.all_days,
        "checks": [
            {
                "fold": one.fold,
                "improvement": one.improvement,
                "noise": one.noise,
                "weak": {"/".join(where): value for where, value in one.weak.items()},
                "ece_passes": one.ece_passes,
                "passes": one.passes,
            }
            for one in rows.checks
        ],
    }


def _r0_json(gap: compare.ArtifactGap) -> dict[str, object]:
    return {
        "identical": gap.identical,
        "same_structure": gap.same_structure,
        "differing": list(gap.differing),
        "forests": [
            {
                "target": one.target,
                "differing": list(one.differing),
                "threshold_gap": one.threshold_gap,
                "value_gap": one.value_gap,
            }
            for one in gap.forests
        ],
    }


def _result_json(one: ArmResult) -> dict[str, object]:
    facts = one.facts
    return {
        "brier": {name: dict(by_label) for name, by_label in one.scores.brier.items()},
        "reliability": {
            target: [_bin_json(part) for part in bins] for target, bins in one.reliability.items()
        },
        "reference_gap": one.reference_gap,
        "facts": {
            "n_fit": facts.n_fit,
            "n_eval": facts.n_eval,
            "ece": dict(facts.ece),
            "served": dict(facts.served),
            "gates": dict(facts.gates),
            "thinning": facts.thinning,
            "software": dict(facts.software),
            "climate": facts.climate,
            "seconds": facts.seconds,
            "peak_kib": facts.peak_kib,
            "peak_phase": facts.peak_phase,
            "predict_seconds": facts.predict_seconds,
            "machine": facts.machine,
        },
    }


def _bin_json(part: ReliabilityBin) -> dict[str, float]:
    return {
        "low": part.low,
        "high": part.high,
        "n": part.n,
        "weight": part.weight,
        "mean_predicted": part.mean_predicted,
        "mean_observed": part.mean_observed,
    }


# ── 小さな道具 ────────────────────────────────────────────────
def _ordered(by_arm: Mapping[str, ArmResult]) -> list[ArmResult]:
    """腕を計画の表の順に並べる。"""
    return [by_arm[arm] for arm in ARMS if arm in by_arm]


def _pct(value: float, *, sign: bool = True) -> str:
    return f"{value * PERCENT:+.3f}%" if sign else f"{value * PERCENT:.3f}%"


def _pct_or_none(value: object) -> str:
    return _pct(float(value)) if isinstance(value, int | float) else NONE


def _float(value: float | None, digits: int = 3) -> str:
    return NONE if value is None else f"{value:.{digits}g}" if value else "0"


def _mark(value: bool) -> str:
    return YES if value else NO


def _passed(value: object) -> str:
    if not isinstance(value, dict):
        return NONE
    return f"{value.get('passed', NONE)}/{value.get('total', NONE)}"


def _grouping_name(grouping: str) -> str:
    return {
        compare.OVERALL: "全体",
        compare.DAY: "日",
        compare.SYSTEM_TARGET: "系統 / ターゲット",
        compare.BUCKET: "バケツ",
        compare.HORIZON: "水平（分）",
        compare.EVENING: "夕方〜夜 16-23",
    }[grouping]


def _slice_name(where: tuple[str, str]) -> str:
    grouping, label = where
    if grouping == compare.OVERALL:
        return "全体"
    if grouping == compare.EVENING:
        return "夕方〜夜 × 雨"
    return f"バケツ {label}"


def _mapping(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} が辞書ではありません")
    return {str(key): one for key, one in value.items()}


def _optional_mapping(value: object) -> Mapping[str, object] | None:
    """辞書なら辞書（キーは文字列）、ほかは `None`。**段 1 の回に無い欄を読む。**"""
    return {str(key): one for key, one in value.items()} if isinstance(value, dict) else None


def _int(value: object, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{where} が整数ではありません")
    return value


def _number(found: Mapping[str, object] | None, key: str) -> float | None:
    value = None if found is None else found.get(key)
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _whole(found: Mapping[str, object] | None, key: str) -> int | None:
    value = None if found is None else found.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None
