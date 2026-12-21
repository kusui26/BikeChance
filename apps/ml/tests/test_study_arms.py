"""学習の窓の調べの折りと腕（`analysis/study_arms.py`）。**事前登録を留める。**

ここが変わるのは、計画の版を上げたときだけ（`docs/261219_PLAN_memory.md` §4.1・§4.2）。
**引数は本物の `fit_lightgbm` の入り口に通して**、窓・分割・旗が計画どおりかを見る。
"""

from datetime import date, timedelta
from pathlib import Path

import pytest

from bikechance_ml.analysis import study_arms as arms
from bikechance_ml.eval.split import split_days
from bikechance_ml.jobs import fit_lightgbm as fit
from bikechance_ml.jobs import measure_fit
from bikechance_ml.jobs.window import days_between
from bikechance_ml.models import thinning

LOCAL = Path("/data")
RUNS = Path("/runs")
RAIN = arms.RAIN_NIGHT_DAYS


def _request(run: arms.Run) -> fit.Request:
    """引数を本物の入り口に通す（**Python の実行ファイルと `-m` を除いた残り**）。"""
    argv = arms.fit_argv(run, LOCAL, arms.paths_of(RUNS, run))
    assert argv[1:3] == ("-m", "bikechance_ml.jobs.fit_lightgbm")
    return fit.request_of(fit._arguments(list(argv[3:])))


def _every_run() -> tuple[arms.Run, ...]:
    return tuple(run for stage in arms.STAGES for run in arms.runs_of(stage))


def _d(text: str) -> date:
    return date.fromisoformat(text)


# ── 折り ──────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("name", "purge", "first_eval", "last_eval"),
    [
        ("F1", "2026-12-11", "2026-12-12", "2026-12-18"),
        ("F2", "2026-12-04", "2026-12-05", "2026-12-11"),
        ("F3", "2026-11-20", "2026-11-21", "2026-11-27"),
        ("R", "2026-12-06", "2026-12-07", "2026-12-08"),
        ("P", "2026-12-21", "2026-12-22", "2026-12-28"),
    ],
)
def test_the_folds_are_the_planned_ones(
    name: str, purge: str, first_eval: str, last_eval: str
) -> None:
    """**§4.1 の表のとおり。** 検証は土〜金の 7 日（R はいまの森と同じ 2 日）。

    **P は入賞の森を置く回**（§15.1）：学習 〜12-20、パージ 12-21、検証 12-22〜12-28 の 7 日。
    """
    fold = arms.FOLDS[name]
    assert fold.last_fit + timedelta(days=1) == _d(purge)
    assert fold.evaluate == days_between(_d(first_eval), _d(last_eval))
    assert fold.end == _d(last_eval)
    if name not in ("R", "P"):
        assert [day.weekday() for day in (fold.evaluate[0], fold.evaluate[-1])] == [5, 4]


def test_the_two_main_folds_do_not_share_a_validation_day() -> None:
    """**F1 と F2 の検証は重ならない**（14 日を別々の日として数える。規則 2）。"""
    assert not set(arms.FOLDS["F1"].evaluate) & set(arms.FOLDS["F2"].evaluate)


def test_the_baseline_days_are_the_last_seven_fit_days_for_every_arm() -> None:
    """**門の相手の B3 の日**は、学習の最後の 7 暦日（`fit_lightgbm.baseline_days` と同じ）。

    **どの腕でも同じ**であること。B0〜B3 はこの日の行だけで当てはめるので、腕で違えば B3 が
    揃わず、比べる側（`study_compare.refuse_other_baseline_days`）が止まる。
    """
    for fold in arms.FOLDS.values():
        assert fold.recent == days_between(fold.last_fit - timedelta(days=6), fold.last_fit)
        for arm in arms.ARMS.values():
            run = arms.Run(fold, arm)
            assert fit.baseline_days(arms.fit_days(run)) == fold.recent, run.label


# ── 腕の窓 ────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("label", "first", "count"),
    [
        ("F1/A0", "2026-11-13", 28),
        ("F1/A5", "2026-10-16", 56),
        ("F1/A1", "2026-09-08", 94),
        ("F1/A3", "2026-10-05", 67),
        ("F1/A1+", "2026-09-07", 95),
        ("F2/A0", "2026-11-06", 28),
        ("F2/A1", "2026-09-08", 87),
        ("F3/A5", "2026-09-25", 56),
        ("R/A0", "2026-11-08", 28),
    ],
)
def test_the_fit_days_are_the_planned_ones(label: str, first: str, count: int) -> None:
    """**§4.2 の表のとおり**（直近の窓の腕には、強い雨の夜の 3 日が前に付く）。"""
    run = arms.run_of(label)
    days = arms.fit_days(run)
    recent = days[len(run.arm.extra_days) :]
    assert (recent[0], len(recent), recent[-1]) == (_d(first), count, run.fold.last_fit)
    assert days[: len(run.arm.extra_days)] == run.arm.extra_days


def _all_arms_on(fold: str) -> tuple[arms.Run, ...]:
    """段に入らない腕（結果しだいで足す回）も含めた、1 つの折りのすべての腕。"""
    return tuple(arms.Run(arms.FOLDS[fold], arm) for arm in arms.ARMS.values())


def test_every_run_passes_through_the_real_entry() -> None:
    """**本物の入り口に通る。** 窓と分割が、道具の数えたとおりになる。

    段の回に加えて、**結果しだいで足す回と、置く回（P）の腕**も通す（走らせる日に止まらない）。
    """
    for run in (*_every_run(), *_all_arms_on("F1"), *_all_arms_on(arms.PLACING_FOLD)):
        request = _request(run)
        assert request.days == arms.window_days(run), run.label
        split = split_days(request.days, request.eval_days, request.purge_days)
        assert split.fit == arms.fit_days(run), run.label
        assert split.evaluate == run.fold.evaluate, run.label
        assert request.allow_mixed_weather, run.label
        assert request.local == LOCAL
        assert not request.needs_storage, f"{run.label} が Storage を開きます"


def test_no_run_writes_to_storage() -> None:
    """**書く旗は 1 つも入らない**（`measure_fit` の口も断るが、ここでも留める）。置く回（P）も
    Colab では置かない（置いて登録するのは手元の Mac。§18.1）。
    """
    for run in (*_every_run(), *_all_arms_on(arms.PLACING_FOLD)):
        argv = arms.fit_argv(run, LOCAL, arms.paths_of(RUNS, run))
        assert not set(argv) & set(measure_fit.FORBIDDEN_ARGUMENTS), run.label
        measure_fit.refuse_forbidden(argv)
        request = _request(run)
        assert not (request.upload or request.register), run.label


def test_the_reproduction_uses_the_arguments_of_the_forest_in_service() -> None:
    """**R0 はいまの森と同じ引数**（モデルカード：学習 09-08・09-20〜21・11-08〜12-05）。"""
    request = _request(arms.run_of("R/A0"))
    assert request.extra_days == RAIN
    assert request.tuning == fit.DEFAULT_TUNING
    assert [one.spec for one in request.candidates] == ["70:0.15"]
    assert request.chosen is not None
    split = split_days(request.days, request.eval_days, request.purge_days)
    assert split.fit == (*RAIN, *days_between(_d("2026-11-08"), _d("2026-12-05")))
    assert split.purge == (_d("2026-12-06"),)


@pytest.mark.parametrize(
    ("arm", "seed", "col_wise", "thin"),
    [
        ("A0", None, False, None),
        ("A0s", arms.NOISE_SEED, False, None),
        ("C0", None, True, None),
        ("T19u", None, False, "u:19200000"),
        ("T19e", None, False, "e:19200000:28"),
        ("T38u", None, False, "u:38000000"),
        ("T38e", None, False, "e:38000000:28"),
    ],
)
def test_the_arms_change_only_their_own_flags(
    arm: str, seed: int | None, col_wise: bool, thin: str | None
) -> None:
    """**腕の違いは旗だけ。** 薄める腕は強い雨の夜の 3 日を守る。"""
    request = _request(arms.Run(arms.FOLDS["F1"], arms.ARMS[arm]))
    tuning = request.tuning
    assert (tuning.seed, tuning.col_wise) == (seed, col_wise)
    assert (None if tuning.thin is None else tuning.thin.describe()) == (
        None if thin is None else thinning.parse_spec(thin, RAIN).describe()
    )
    if thin is not None:
        assert tuning.thin is not None
        assert tuning.thin.keep_days == RAIN


def test_the_noise_seed_is_not_the_seed_in_service() -> None:
    """**A0s の種は、いまの種と違う**（同じなら雑音が 0 に見える）。"""
    assert fit.PARAMS["seed"] != arms.NOISE_SEED


# ── 段 ────────────────────────────────────────────────────────
def test_the_stages_are_the_planned_runs() -> None:
    """**段 1 は R0 から**、同じ回を 2 度書かない。段 1 は 9 回、段 2 は 10 回、段 3 は 7 回、
    段 F・G は 19 回（2 折り × 9 腕と確かめ 1。§5.5 の表）。
    """
    labels = [label for stage in arms.STAGES.values() for label in stage]
    assert len(labels) == len(set(labels))
    assert [len(arms.STAGES[stage]) for stage in ("1", "2", "3", "FG")] == [9, 10, 7, 19]
    assert arms.STAGES["1"][0] == "R/A0"
    assert {arms.run_of(label).fold.name for label in arms.STAGES["1"]} == {"R", "F1", "F2"}


def test_stage_fg_checks_first_then_runs_f_before_g_in_each_fold() -> None:
    """**段 F・G は確かめ（A0e）から**、折りごとに段 F（軽い）→ 段 G（基準と雑音が先）。

    結果しだいで足す回（G1-FL・G1-LG・G5-*）は段に入らない（`--only` で走らせる）。
    """
    order = [arms.run_of(label) for label in arms.STAGES["FG"]]
    assert order[0].label == f"{arms.RERUN_FOLD}/{arms.RERUN_ARM}" == "F1/A0e"
    per_fold = ["FL", "LG", "FLG", "FLG-", "G1", "G1s", "G2", "G3", "G4"]
    assert [one.arm.name for one in order if one.fold.name == "F1"] == ["A0e", *per_fold]
    assert [one.arm.name for one in order if one.fold.name == "F2"] == per_fold
    later = {"G1-FL", "G1-LG", "G5-23", "G5-24", "G5-34", "G5-234"}
    assert not later & {one.arm.name for one in order}
    assert later <= set(arms.ARMS)


@pytest.mark.parametrize(("fold", "count"), [("F1", 10), ("F2", 9), ("F3", 0)])
def test_a_stage_can_be_split_by_fold(fold: str, count: int) -> None:
    """**2 つのセッションに分けて並べる**（§5.6）：折りで絞っても、並びは段のまま。"""
    chosen = arms.runs_of("FG", fold)
    assert len(chosen) == count
    assert {one.fold.name for one in chosen} <= {fold}
    whole = [one.label for one in arms.runs_of("FG")]
    assert [one.label for one in chosen] == [label for label in whole if label.startswith(fold)]


def test_an_unknown_fold_or_stage_is_refused() -> None:
    with pytest.raises(KeyError):
        arms.runs_of("FG", "F9")
    with pytest.raises(KeyError):
        arms.runs_of("4")


def test_every_fold_has_its_reference_and_noise_first() -> None:
    """**どの折りも A0 と A0s が、他の腕より先に走る**（比べる相手と雑音が先にそろう）。"""
    order = [label for stage in sorted(arms.STAGES) for label in arms.STAGES[stage]]
    for label in order:
        run = arms.run_of(label)
        if run.fold.name == "R" or run.arm.name in (arms.REFERENCE_ARM, arms.NOISE_ARM):
            continue
        before = order[: order.index(label)]
        for needed in (arms.REFERENCE_ARM, arms.NOISE_ARM):
            if run.arm.name in ("A3", "A1+"):
                needed = "A1" if needed == arms.REFERENCE_ARM else needed
            assert f"{run.fold.name}/{needed}" in before, label


@pytest.mark.parametrize("label", ["F9/A0", "F1/A9", "F1", "", "F1/A0/x"])
def test_an_unknown_run_is_refused(label: str) -> None:
    with pytest.raises(KeyError):
        arms.run_of(label)


# ── 入力の前もっての確かめ ────────────────────────────────────
def test_the_required_inputs_are_the_samples_the_profile_and_the_dailies() -> None:
    """**黙って落ちる 3 つ**：学習サンプルの日、学習の最終日の版、B3 の 7 日の日次。"""
    run = arms.run_of("F1/A0")
    required = arms.required_paths(run)
    samples, profile, dailies = 3 + 28 + 1 + 7, 1, 7  # 雨の夜・学習・パージ・検証
    assert len(required) == samples + profile + dailies
    assert "profiles/date=2026-12-10/profile.parquet" in required
    assert "profiles/date=2026-12-04/daily.parquet" in required
    assert "features/date=2026-09-20/part.parquet" in required
    assert "features/date=2026-12-18/part.parquet" in required


def test_a_missing_input_is_reported(tmp_path: Path) -> None:
    """**1 つでも欠ければ名前が出る**（欠けた日は黙って飛ばされ、分割がずれる）。"""
    run = arms.run_of("F1/A0")
    for path in arms.required_paths(run):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(b"")
    assert arms.missing_inputs(run, tmp_path) == ()
    (tmp_path / "profiles/date=2026-12-10/profile.parquet").unlink()
    (tmp_path / "features/date=2026-12-15/part.parquet").unlink()
    assert arms.missing_inputs(run, tmp_path) == (
        "features/date=2026-12-15/part.parquet",
        "profiles/date=2026-12-10/profile.parquet",
    )


# ── 段 F・G の腕（§16.3・§17.2）────────────────────────────────
def _paths_free(argv: tuple[str, ...]) -> tuple[str, ...]:
    """書き出しのパス（回ごとに違う）を除いた引数。"""
    outputs = {"--report", "--predictions", "--out", "--gates", "--card"}
    kept = [one for index, one in enumerate(argv) if index == 0 or argv[index - 1] not in outputs]
    return tuple(one for one in kept if one not in outputs)


def test_the_rerun_has_exactly_the_arguments_of_a0() -> None:
    """**A0e は A0 と同じ引数**（いまのコードで当てはめ直して、段 1 と同じ森か確かめる。§5.6）。"""
    fold = arms.FOLDS[arms.RERUN_FOLD]
    ours, theirs = (arms.Run(fold, arms.ARMS[name]) for name in (arms.RERUN_ARM, "A0"))
    assert _paths_free(arms.fit_argv(ours, LOCAL, arms.paths_of(RUNS, ours))) == _paths_free(
        arms.fit_argv(theirs, LOCAL, arms.paths_of(RUNS, theirs))
    )


def test_the_v4_arms_keep_their_stage_one_arguments() -> None:
    """**段 1〜3 の腕の引数は変わらない**（列・つまみの旗は v5 の腕にだけ付く）。"""
    added = {
        "--feature-set",
        "--added-monotone",
        "--no-added-monotone",
        "--recency-half-life",
        "--num-leaves",
        "--compare-forests",
        "--registration",
    }
    for label in (*arms.STAGES["1"], *arms.STAGES["2"], *arms.STAGES["3"]):
        run = arms.run_of(label)
        argv = arms.fit_argv(run, LOCAL, arms.paths_of(RUNS, run))
        assert not added & set(argv), label
        assert argv[argv.index("--candidates") + 1] == arms.CANDIDATE, label


@pytest.mark.parametrize(
    ("arm", "feature_set", "monotone"),
    [("FL", "v5-fl", True), ("LG", "v5-lg", None), ("FLG", "v5", True), ("FLG-", "v5", False)],
)
def test_stage_f_arms_add_columns_to_the_a0_rows(
    arm: str, feature_set: str, monotone: bool | None
) -> None:
    """**段 F は行を A0 のまま**、列だけを足す（FLG− は足した単調制約を外す）。

    **測ったときの作りを明示する**——v5 の決まりが「外す」に変わっても（段 F の判定）、FLG は
    付けたまま測り直せる。LG は FL の族が無いので、付ける列が無い（`None`）。
    """
    run = arms.run_of(f"F1/{arm}")
    request = _request(run)
    assert request.feature_set.name == feature_set
    assert request.tuning == fit.Tuning(added_monotone=monotone)
    assert request.days == _request(arms.run_of("F1/A0")).days
    assert request.extra_days == RAIN
    assert [one.spec for one in request.candidates] == [arms.CANDIDATE]


@pytest.mark.parametrize(
    ("arm", "seed", "recency", "leaves", "candidate"),
    [
        ("G1", None, None, None, "70:0.15"),
        ("G1s", arms.NOISE_SEED, None, None, "70:0.15"),
        ("G2", None, 28.0, None, "70:0.15"),
        ("G3", None, None, 255, "70:0.15"),
        ("G4", None, None, None, "100:0.15"),
        ("G5-23", None, 28.0, 255, "70:0.15"),
        ("G5-24", None, 28.0, None, "100:0.15"),
        ("G5-34", None, None, 255, "100:0.15"),
        ("G5-234", None, 28.0, 255, "100:0.15"),
    ],
)
def test_stage_g_arms_change_one_knob_on_all_days_with_v5(
    arm: str, seed: int | None, recency: float | None, leaves: int | None, candidate: str
) -> None:
    """**段 G は行を A1（09-08 からの全日）、列を v5** にし、つまみを 1 つずつ変える。"""
    request = _request(arms.run_of(f"F1/{arm}"))
    assert request.feature_set.name == "v5"
    tuning = request.tuning
    assert (tuning.seed, tuning.recency_half_life_days, tuning.num_leaves) == (
        seed,
        recency,
        leaves,
    )
    assert tuning.added_monotone is True, "段 G は足した単調制約を付けて測った（明示する）"
    assert tuning.thin is None and not tuning.col_wise
    assert [one.spec for one in request.candidates] == [candidate]
    assert request.days == _request(arms.run_of("F1/A1")).days
    assert request.extra_days == ()


@pytest.mark.parametrize(
    ("arm", "feature_set", "monotone"), [("G1-FL", "v5-fl", True), ("G1-LG", "v5-lg", None)]
)
def test_the_q7_arms_follow_the_family_chosen_in_stage_f(
    arm: str, feature_set: str, monotone: bool | None
) -> None:
    """**段 F が FLG 以外を選んだら、Q7 はその族の G1 で見る**（§15.2）。"""
    request = _request(arms.run_of(f"F2/{arm}"))
    assert request.feature_set.name == feature_set
    assert request.tuning == fit.Tuning(added_monotone=monotone)
    assert request.days == _request(arms.run_of("F2/A1")).days


@pytest.mark.parametrize(("arm", "candidate"), [("G4-", "100:0.15"), ("G1-", "70:0.15")])
def test_the_decided_arms_use_the_rule_of_v5(arm: str, candidate: str) -> None:
    """**段 F・G の規則で決めた作り**（FLG・足した単調制約は外す・全日の行。計画の §13）。

    旗は付けない——**版の決まりのまま**なので、置く回でも通る（`refuse_tuning_when_placing`）。
    G4− は入賞の森（100 本）、G1− は層 2 で 100 本の効きを分ける腕（70 本。§21.7）。
    """
    run = arms.run_of(f"P/{arm}")
    argv = arms.fit_argv(run, LOCAL, arms.paths_of(RUNS, run))
    assert "--added-monotone" not in argv and "--no-added-monotone" not in argv
    request = _request(run)
    assert request.feature_set.name == "v5"
    assert request.tuning == fit.DEFAULT_TUNING
    assert request.tuning.resolved(request.feature_set).added_monotone is False
    assert [one.spec for one in request.candidates] == [candidate]
    assert request.days == _request(arms.run_of("P/A1")).days
    assert request.extra_days == ()


def test_the_g4_trees_are_the_planned_budget() -> None:
    """G4 は 100 本 × 0.15（§17.2）。G3 は葉 255、G2 は段 2 の e と同じ半減期 4 週。"""
    assert arms.G4_CANDIDATE == "100:0.15"
    assert arms.G3_LEAVES == 255
    assert arms.RECENCY_HALF_LIFE_DAYS == arms.HALF_LIFE_DAYS == 28


# ── v5 の腕の入力 ──────────────────────────────────────────────
def _dailies(required: tuple[str, ...]) -> set[date]:
    return {
        _d(path.split("date=")[1].split("/")[0])
        for path in required
        if path.endswith("daily.parquet")
    }


@pytest.mark.parametrize(
    ("label", "last"),
    [
        ("F1/FL", "2026-12-17"),
        ("F1/LG", "2026-12-17"),
        ("F2/FLG", "2026-12-10"),
        ("F2/G1", "2026-12-10"),
        ("P/G1", "2026-12-27"),
    ],
)
def test_the_v5_arms_require_the_dailies_their_columns_read(label: str, last: str) -> None:
    """**v5 の列が読む日次は、無ければ走らせない**（無い日は黙って窓から抜ける）。

    読むのは、最も長い窓の最初の日から、最後の日の前日まで**続けて**（ポートの並びを、読む日次の
    和で決めるため。`profile_days.needed_days`）。どの腕も 09-08 を読むので、窓の最初は
    データの始まり（09-07）で切れる——**09-07 より前は本当に無い日**で、どの腕でも同じく抜ける。
    """
    run = arms.run_of(label)
    dailies = _dailies(arms.required_paths(run))
    assert set(run.fold.recent) <= dailies
    assert dailies == set(days_between(arms.FIRST_SAMPLE_DAY, _d(last)))


def test_the_v4_arms_require_only_the_baseline_dailies() -> None:
    """**v4 の腕は、B3 の 7 日の日次だけ**（段 1 と同じ入力）。"""
    run = arms.run_of("F1/A1")
    assert _dailies(arms.required_paths(run)) == set(run.fold.recent)
    assert arms.added_days(run) == ()


# ── 置く回（P。§18.1）──────────────────────────────────────────
def test_the_placing_run_also_writes_the_gates_the_card_and_the_registration() -> None:
    """**置く回は門の表・モデルカード・登録の本文も書く**（手元の Mac で照らして置く。E3）。

    段の回と、置く窓のほかの腕は書かない。
    """
    run = arms.run_of(f"{arms.PLACING_FOLD}/{arms.PLACING_ARM}")
    paths = arms.paths_of(RUNS, run)
    argv = arms.fit_argv(run, LOCAL, paths)
    assert argv[argv.index("--gates") + 1] == str(paths.gates)
    assert argv[argv.index("--card") + 1] == str(paths.card)
    assert argv[argv.index("--registration") + 1] == str(paths.registration)
    assert arms.required_outputs(run) == (
        *arms.REQUIRED_OUTPUTS,
        "gates.json.gz",
        "card.md",
        "registration.json",
    )
    request = _request(run)
    assert request.chosen is not None and not request.upload
    assert request.outputs.registration == str(paths.registration)
    split = split_days(request.days, request.eval_days, request.purge_days)
    assert (split.fit[0], split.fit[-1], len(split.fit)) == (
        _d("2026-09-08"),
        _d("2026-12-20"),
        104,
    )
    for label in ("F1/G1", f"{arms.PLACING_FOLD}/G1"):
        study = arms.run_of(label)
        argv = arms.fit_argv(study, LOCAL, arms.paths_of(RUNS, study))
        assert not {"--gates", "--card", "--registration"} & set(argv), label
        assert arms.required_outputs(study) == arms.REQUIRED_OUTPUTS, label


@pytest.mark.parametrize(("label", "compared"), [("P/G4-", True), ("P/A0", True), ("F1/G1", False)])
def test_the_placing_rows_measure_the_forest_in_service(label: str, compared: bool) -> None:
    """**置く窓の回は、いまの森を同じ検証の行で測る**（写しの成果物から。D-51・層 2）。

    段の回は測らない（段 1〜G の引数は変えない）。測る回は、写しに森の成果物が要る。
    """
    run = arms.run_of(label)
    argv = arms.fit_argv(run, LOCAL, arms.paths_of(RUNS, run))
    forest = f"models/lightgbm/{arms.PRODUCTION_FOREST}.json.gz"
    if compared:
        assert argv[argv.index("--compare-forests") + 1] == arms.PRODUCTION_FOREST
        assert forest in arms.required_paths(run)
        assert _request(run).compare_forests == (arms.PRODUCTION_FOREST,)
    else:
        assert "--compare-forests" not in argv
        assert forest not in arms.required_paths(run)
