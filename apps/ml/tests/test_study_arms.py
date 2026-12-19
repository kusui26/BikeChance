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
    ],
)
def test_the_folds_are_the_planned_ones(
    name: str, purge: str, first_eval: str, last_eval: str
) -> None:
    """**§4.1 の表のとおり。** 検証は土〜金の 7 日（R はいまの森と同じ 2 日）。"""
    fold = arms.FOLDS[name]
    assert fold.last_fit + timedelta(days=1) == _d(purge)
    assert fold.evaluate == days_between(_d(first_eval), _d(last_eval))
    assert fold.end == _d(last_eval)
    if name != "R":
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


def test_every_run_passes_through_the_real_entry() -> None:
    """**本物の入り口に通る。** 窓と分割が、道具の数えたとおりになる。"""
    for run in _every_run():
        request = _request(run)
        assert request.days == arms.window_days(run), run.label
        split = split_days(request.days, request.eval_days, request.purge_days)
        assert split.fit == arms.fit_days(run), run.label
        assert split.evaluate == run.fold.evaluate, run.label
        assert request.allow_mixed_weather, run.label
        assert request.local == LOCAL
        assert not request.needs_storage, f"{run.label} が Storage を開きます"


def test_no_run_writes_to_storage() -> None:
    """**書く旗は 1 つも入らない**（`measure_fit` の口も断るが、ここでも留める）。"""
    for run in _every_run():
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
    """**段 1 は R0 から**、同じ回を 2 度書かない。段 1 は 9 回、段 2 は 10 回、段 3 は 7 回。"""
    labels = [label for stage in arms.STAGES.values() for label in stage]
    assert len(labels) == len(set(labels))
    assert [len(arms.STAGES[stage]) for stage in (1, 2, 3)] == [9, 10, 7]
    assert arms.STAGES[1][0] == "R/A0"
    assert {arms.run_of(label).fold.name for label in arms.STAGES[1]} == {"R", "F1", "F2"}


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
