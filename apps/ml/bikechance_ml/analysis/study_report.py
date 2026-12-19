"""学習の窓の調べの比べを、判定と表にする（`docs/261219_PLAN_memory.md` §4.5〜§4.7・§5.4）。

**計算だけ。** 読むのは `analysis/window_study.py`。ここは読んだものを受け取り、判定を
組み立て、Markdown と JSON にする。数の計算と規則は `analysis/study_compare.py` にある。
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.analysis.study_arms import ARMS, FOLDS, NOISE_ARM, REFERENCE_ARM
from bikechance_ml.eval.metrics import ReliabilityBin

#: JSON の書式の版。
FORMAT: Final[int] = 1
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
    )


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
class Study:
    """比べの全体（§4.6 の段 1〜3 と R0）。"""

    results: Results
    noise: Mapping[str, float]
    verdicts: Mapping[str, compare.Verdict]
    form: compare.FormChoice
    col_wise: compare.ColWise
    later: tuple[compare.LaterStart, ...]
    r0: compare.ArtifactGap | None


def study_of(results: Results, r0: compare.ArtifactGap | None) -> Study:
    noise = noise_of(results)
    scores = scores_of(results)
    verdicts = {
        arm: verdict_of(arm, results)
        for arm in VERDICT_ARMS
        if any(arm in by_arm for by_arm in results.values())
    }
    return Study(
        results=results,
        noise=noise,
        verdicts=verdicts,
        form=compare.choose_form(verdicts, scores, noise),
        col_wise=col_wise_of(results),
        later=tuple(
            compare.later_start(arm, scores, noise, folds)
            for arm, folds in LATER_STARTS.items()
            if any(arm in by_arm for by_arm in results.values())
        ),
        r0=r0,
    )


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


def _slices_section(study: Study) -> list[str]:
    lines = ["## 6. 折りごとの切り口（A0 の Brier と、腕ごとの改善）", ""]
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
        "## 7. 確率の質",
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
        "## 8. 配る形（門を当てた形の、B3 に対する改善。検証日ぜんぶ）",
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
        "## 9. 重さ",
        "",
        "| 折り | 腕 | 学習の行 | 検証の行 | 山（GiB） | 山の段 | 時間（分） |",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    for fold, by_arm in study.results.items():
        lines += [_weight_row(fold, one) for one in _ordered(by_arm)]
    return [*lines, ""]


def _weight_row(fold: str, one: ArmResult) -> str:
    facts = one.facts
    peak = NONE if facts.peak_kib is None else f"{facts.peak_kib / KIB_PER_GIB:.2f}"
    minutes = NONE if facts.seconds is None else f"{facts.seconds / SECONDS_PER_MINUTE:.1f}"
    cells = [fold, one.arm, f"{facts.n_fit:,}", f"{facts.n_eval:,}", peak]
    return _row([*cells, facts.peak_phase or NONE, minutes])


def _alignment_section(study: Study) -> list[str]:
    worst = max(
        (one.reference_gap for by_arm in study.results.values() for one in by_arm.values()),
        default=0.0,
    )
    return [
        "## 10. 揃いの確かめ",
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
