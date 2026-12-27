"""学習の窓の調べのために `fit_lightgbm` に足した旗を留める（`docs/261219_PLAN_memory.md` §5.3）。

**ここで重く見るのは 3 つ。**

1. **置く回の振る舞いを変えないこと。** 旗を付けなければ、学習の行・パラメータ・成果物は
   いまのまま。森の作りを変える旗（種・列ごとの作り・薄め方）は、置く回では断る
2. **`--local` だけの回は秘密を読まないこと**（Colab で走らせる。MEM-03）
3. **薄めた行が、行列とラベルと重みに同じ並びで届くこと。** ずれると、別の行のラベルで学ぶ
"""

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from bikechance_ml.baselines.climatology import FromSamples
from bikechance_ml.eval import prediction_table
from bikechance_ml.eval.candidates import Candidate
from bikechance_ml.eval.dataset import TARGETS, Samples
from bikechance_ml.eval.split import DaySplit, mask_of
from bikechance_ml.jobs import fit_lightgbm as fit
from bikechance_ml.jobs import memory_trace
from bikechance_ml.jobs.window import Window, matrix_of
from bikechance_ml.models import matrix, thinning
from tests.test_fit_lightgbm import CANDIDATE, VERSION, Unbinned, _dataset, _fitted
from tests.test_model_artifact import ARTIFACT
from tests.test_window import read_local, write_samples

#: 15 日の窓（学習 13 日・パージ 1 日・検証 1 日）。**守る 7 日のほかに 6 日を薄められる**
DAYS: tuple[date, ...] = tuple(date(2026, 9, 7) + timedelta(days=offset) for offset in range(15))
ROWS_PER_DAY = 22


def _window(tmp_path: Path) -> Path:
    return write_samples(tmp_path, dict.fromkeys(DAYS, True))


def _argv(root: Path, *extra: str) -> list[str]:
    return ["--from", f"{DAYS[0]}", "--to", f"{DAYS[-1]}", "--local", str(root), *extra]


def _no_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    """**秘密に触れたら落ちる**ようにする（`--local` だけの回は読まないはず）。"""

    def refuse(*args: object) -> object:
        raise AssertionError("--local だけの回が Storage の設定を読みました")

    monkeypatch.setattr(fit, "read_storage_config", refuse)
    monkeypatch.setattr(fit, "open_storage", refuse)


def _no_forest(monkeypatch: pytest.MonkeyPatch) -> None:
    """森は小さな成果物の森で代える（見たいのは行の流れと書き出し）。"""
    same = fit.Grown(ARTIFACT.forests["bike"], fit.Checked(0, 0.0), ())
    monkeypatch.setattr(fit, "grow", lambda *args: same)
    monkeypatch.setattr(fit, "dataset_for", lambda *args: Unbinned())


# ── 秘密を読まない ────────────────────────────────────────────
def test_a_local_only_run_reads_no_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**`--local` だけなら Storage を開かない**（環境変数が無い Colab で走る）。"""
    root = _window(tmp_path)
    _no_storage(monkeypatch)
    monkeypatch.setattr(fit, "fit_and_score", lambda *args: _fitted(1.0, 1.0, 1.0))
    assert fit.run(_argv(root, "--report", str(tmp_path / "r.md"))) == 0


@pytest.mark.parametrize(
    ("extra", "needed"),
    [
        ((), False),
        (("--upload",), True),
        # 比べる森も写しから読む（Colab の置く回。E3）
        (("--compare-forests", "lgbm-v1-20261205"), False),
    ],
)
def test_storage_is_opened_only_when_needed(extra: tuple[str, ...], needed: bool) -> None:
    """**置く回は `--local` でも Storage を開く**（置き場所と登録簿は Storage にある）。"""
    request = fit.request_of(fit._arguments(_argv(Path("/tmp/x"), *extra)))
    assert request.needs_storage is needed
    remote = fit.request_of(fit._arguments(["--from", f"{DAYS[0]}", "--to", f"{DAYS[-1]}"]))
    assert remote.needs_storage is True


# ── 置く回では断る ────────────────────────────────────────────
@pytest.mark.parametrize("flag", [["--seed", "7"], ["--col-wise"], ["--thin", "u:100"]])
@pytest.mark.parametrize("placing", [["--upload"], ["--upload", "--register", "--card", "c.md"]])
def test_the_forest_changing_flags_are_refused_when_placing(
    flag: list[str], placing: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """**森の作りを変える旗は、測るだけの回に限る。** 置く回では当てはめる前に止める。"""
    assert fit.run(_argv(Path("/tmp/x"), *flag, *placing)) == 2
    assert "測るだけの回" in capsys.readouterr().err


@pytest.mark.parametrize(
    "flags",
    [["--thin-keep", "2026-09-08"], ["--thin", "x:5"], ["--thin", "u:5", "--thin-keep", "bad"]],
)
def test_a_wrong_thinning_is_refused_before_reading(flags: list[str]) -> None:
    """**`--thin-keep` だけでは何も薄めない**ので書き間違いとして止める。書き方の誤りも止める。"""
    assert fit.run(_argv(Path("/tmp/x"), *flags)) == 2


def test_no_flag_means_the_default_tuning() -> None:
    """**旗を付けなければ、何も変えない**（置く回・週次の当てはめと同じ）。"""
    request = fit.request_of(fit._arguments(_argv(Path("/tmp/x"))))
    assert request.tuning == fit.DEFAULT_TUNING
    assert request.tuning.is_default
    assert request.outputs.predictions is None


# ── パラメータ ────────────────────────────────────────────────
def test_the_default_parameters_are_unchanged() -> None:
    """**既定の作りは `PARAMS` のまま**（種も行ごとの作りも変えない）。"""
    for target in TARGETS:
        params = fit.params_for(CANDIDATE, target)
        assert {key: params[key] for key in fit.PARAMS} == dict(fit.PARAMS)
        assert "force_col_wise" not in params


def test_the_seed_and_the_column_wise_build_reach_lightgbm() -> None:
    """**種と列ごとの作りが、当てはめに渡るパラメータに入る。** 行ごとの作りは外す。"""
    tuning = fit.Tuning(seed=7, col_wise=True)
    params = fit.params_for(CANDIDATE, TARGETS[0], tuning)
    assert (params["seed"], params["force_col_wise"], params["force_row_wise"]) == (7, True, False)
    booster = fit.train_one(_dataset(), TARGETS[0], Candidate(3, 0.3), tuning)
    assert booster.params["seed"] == 7
    assert booster.params["force_col_wise"] is True


def test_the_artifact_records_the_parameters_that_were_used() -> None:
    """**成果物のパラメータは、当てはめに渡したもの**（測るだけの回の種が残る）。"""
    tuned = replace(_fitted(1.0, 1.0, 1.0), tuning=fit.Tuning(seed=11, col_wise=True))
    params = fit.choose(tuned, CANDIDATE, VERSION).artifact.params
    assert (params["seed"], params["force_col_wise"]) == (11, True)
    plain = fit.choose(_fitted(1.0, 1.0, 1.0), CANDIDATE, VERSION).artifact.params
    assert plain["seed"] == fit.PARAMS["seed"]
    assert "force_col_wise" not in plain


# ── 薄めた行 ──────────────────────────────────────────────────
def _prepared(tmp_path: Path) -> tuple[Window, Samples, DaySplit]:
    opened = read_local(_window(tmp_path), DAYS)
    samples, split = fit.prepare(opened, eval_days=1, purge_days=1, allow_mixed_weather=False)
    return opened, samples, split


def _spec(mode: str, budget: int, keep: tuple[date, ...] = ()) -> thinning.ThinSpec:
    return thinning.parse_spec(f"{mode}:{budget}", keep)


def test_without_thinning_the_rows_are_the_fit_days(tmp_path: Path) -> None:
    """**薄めなければ、学習の日の行ぜんぶ**（いまの作りと同じ真偽、重みも掛けない）。"""
    _, samples, split = _prepared(tmp_path)
    rows = fit.train_rows(*_prepared(tmp_path), None)
    assert np.array_equal(rows.mask, mask_of(samples, split.fit))
    assert (dict(rows.keep), rows.scale, rows.plan) == ({}, None, None)


def test_thinned_rows_reach_the_matrix_and_the_labels_in_the_same_order(tmp_path: Path) -> None:
    """**行列の行と、ラベル・重みの行が同じ並び**（ずれると別の行のラベルで学ぶ）。

    守る 7 日（22 行ずつ）のほかに 6 日あり、予算は守る日と 66 行。**6 日を半分ずつ残す。**
    行列の `h_min`・`minute_of_day`・`bikes` の列と、サンプルの同じ列を、残した行で突き合わせる。
    """
    opened, samples, split = _prepared(tmp_path)
    budget = 7 * ROWS_PER_DAY + 66
    rows = fit.train_rows(opened, samples, split, _spec("u", budget))
    assert rows.count == budget
    built = matrix_of(opened, split.fit, rows.keep)
    assert len(built) == rows.count
    for name, column in (
        ("h_min", samples.h_min),
        ("minute_of_day", samples.minute_of_day),
        ("bikes", samples.counts["bikes"]),
    ):
        values = built.values[:, matrix.MODEL_COLUMNS.index(name)]
        assert np.array_equal(values, column[rows.mask].astype(np.float32)), name


def test_uniform_thinning_scales_only_the_thinned_rows(tmp_path: Path) -> None:
    """**`u` は薄めた日の行だけ重みを n/k 倍にする**（守る日は 1 倍）。"""
    opened, samples, split = _prepared(tmp_path)
    rows = fit.train_rows(opened, samples, split, _spec("u", 7 * ROWS_PER_DAY + 66))
    assert rows.scale is not None
    assert len(rows.scale) == rows.count
    by_day = samples.day[rows.mask]
    recent = {day.toordinal() for day in split.fit[-7:]}
    protected = np.isin(by_day, list(recent))
    assert bool(np.all(rows.scale[protected] == 1.0))
    assert bool(np.all(rows.scale[~protected] == 2.0))
    dataset = fit.dataset_for(matrix_of(opened, split.fit, rows.keep), samples, rows, TARGETS[0])
    expected = samples.weight[rows.mask].astype(np.float64) * rows.scale
    assert np.array_equal(np.asarray(dataset.get_weight()), expected)


def test_recent_thinning_keeps_the_weights(tmp_path: Path) -> None:
    """**`e` は重みを変えない**（古い日ほど軽くなるのは、行が減るから）。"""
    opened, samples, split = _prepared(tmp_path)
    rows = fit.train_rows(opened, samples, split, _spec("e", 7 * ROWS_PER_DAY + 66))
    assert rows.scale is None
    dataset = fit.dataset_for(matrix_of(opened, split.fit, rows.keep), samples, rows, TARGETS[0])
    assert np.array_equal(
        np.asarray(dataset.get_weight()), samples.weight[rows.mask].astype(np.float64)
    )


def test_the_report_counts_the_rows_given_to_lightgbm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**薄めたら「学習」の行数は LightGBM に渡した行**（報告書・測る道具が読む数）。"""
    opened, samples, split = _prepared(tmp_path)
    _no_forest(monkeypatch)
    tuning = fit.Tuning(thin=_spec("u", 7 * ROWS_PER_DAY + 66))
    fitted = fit.fit_and_score(opened, samples, split, FromSamples(), (CANDIDATE,), None, tuning)
    assert fitted.outcome.n_fit == 7 * ROWS_PER_DAY + 66
    assert fitted.thin_plan is not None
    note = fit.report_note(fitted)
    assert "測るだけの回の作り" in note
    assert f"{fitted.thin_plan.kept:,} 行を LightGBM に渡した" in note


# ── 予測の表と段ごとの常駐（入り口から）──────────────────────
def test_a_local_run_writes_the_predictions_and_the_memory_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**入り口から**：秘密なしで走り、検証の行の予測と、段ごとの常駐を書く。"""
    root = _window(tmp_path / "data")
    _no_storage(monkeypatch)
    _no_forest(monkeypatch)
    trace = tmp_path / "memory.jsonl"
    monkeypatch.setenv(memory_trace.TRACE_ENV, str(trace))
    where = tmp_path / "out" / "predictions.parquet"
    argv = _argv(root, "--no-profile", "--seed", "5", "--predictions", str(where))
    assert fit.run([*argv, "--report", str(tmp_path / "out" / "report.md")]) == 0
    table = pq.read_table(where)
    facts = prediction_table.facts_of(table)
    assert table.num_rows == facts["n_eval"] == ROWS_PER_DAY
    assert facts["split"] == {
        "fit": [day.isoformat() for day in DAYS[:-2]],
        "purge": [DAYS[-2].isoformat()],
        "evaluate": [DAYS[-1].isoformat()],
    }
    # v4 には足した列が無い：単調制約は「無し」ではなく「付ける列が無い」（None）
    assert facts["tuning"] == {
        "seed": 5,
        "col_wise": False,
        "added_monotone": None,
        "added_monotone_explicit": False,
        "recency_half_life_days": None,
        "num_leaves": None,
        "thin": None,
    }
    _check_timing(facts, 2 * len(ARTIFACT.forests["bike"]))
    software = facts["software"]
    assert isinstance(software, dict)
    assert set(software) >= {"python", "lightgbm", "numpy", "pyarrow"}
    assert prediction_table.column_name("bike", CANDIDATE.name) in table.column_names
    phases = [one["phase"] for one in memory_trace.read_trace(trace)]
    assert phases[:4] == ["start", "window", "samples", "climate"]
    assert phases.index("fit_matrix") < phases.index("fitted") < phases.index("scored")
    assert phases[-1] == "done"


def _check_timing(facts: dict[str, object], trees: int) -> None:
    """**予測の時間の見積り**（段 G の G3）：系統ごとの検証の行 × 木 × 1 行 1 木の秒の和。"""
    found = facts["candidates"]
    assert isinstance(found, dict)
    timing = found[CANDIDATE.spec]["timing"]
    rows, seconds = timing["eval_rows"], timing["row_tree_seconds"]
    assert sum(rows.values()) == ROWS_PER_DAY
    assert set(seconds) == {name for name, count in rows.items() if count > 0}
    assert timing["trees"] == trees
    expected = sum(rows[name] * trees * value for name, value in seconds.items())
    assert timing["predict_seconds"] == pytest.approx(expected)
    assert timing["predict_seconds"] > 0


def test_without_validation_rows_there_is_no_predict_time() -> None:
    """**検証の行を持たない結果**（`--predictions` の無い回）では、時間を見積もらない。"""
    fitted = _fitted(1.0, 1.0, 1.0)
    assert fitted.validation is None
    assert fit.eval_rows_by_system(None) == {}
    timing = fit._timing_rows(fitted, CANDIDATE)
    assert timing["predict_seconds"] is None


# ── 段 G のつまみ（§17.2）────────────────────────────────────
@pytest.mark.parametrize("flag", [["--recency-half-life", "28"], ["--num-leaves", "255"]])
@pytest.mark.parametrize("placing", [["--upload"], ["--upload", "--register", "--card", "c.md"]])
def test_the_knobs_are_refused_when_placing(
    flag: list[str], placing: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """**つまみも森の作りを変える旗。** 置く回では当てはめる前に止める（§5.3 の決まり）。"""
    assert fit.run(_argv(Path("/tmp/x"), *flag, *placing)) == 2
    assert "測るだけの回" in capsys.readouterr().err


@pytest.mark.parametrize(
    "flags",
    [
        ["--recency-half-life", "0"],
        ["--recency-half-life", "-28"],
        ["--recency-half-life", "nan"],
        ["--num-leaves", "1"],
        ["--num-leaves", "0"],
    ],
)
def test_a_wrong_knob_is_refused_before_reading(
    flags: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """**重みが 0・無限大・NaN になる半減期と、LightGBM が受けない葉の数**は、読む前に止める。"""
    assert fit.run(_argv(Path("/tmp/x"), *flags)) == 2
    assert "指定が違います" in capsys.readouterr().err


def test_the_knobs_reach_the_request() -> None:
    request = fit.request_of(
        fit._arguments(_argv(Path("/tmp/x"), "--recency-half-life", "28", "--num-leaves", "255"))
    )
    tuning = request.tuning
    assert (tuning.recency_half_life_days, tuning.num_leaves) == (28.0, 255)
    assert not tuning.is_default
    assert tuning.describe() == "新しさの重み（半減期 28 日）・葉 255"


def test_the_leaves_reach_lightgbm_and_the_artifact() -> None:
    """**葉の数はパラメータ**（当てはめと成果物に入る）。新しさの重みは入らない（重みを変えるだけ）。"""
    tuning = fit.Tuning(num_leaves=255, recency_half_life_days=28.0)
    assert tuning.overrides() == {"num_leaves": 255}
    params = fit.params_for(CANDIDATE, TARGETS[0], tuning)
    assert params["num_leaves"] == 255
    booster = fit.train_one(_dataset(), TARGETS[0], Candidate(3, 0.3), tuning)
    assert booster.params["num_leaves"] == 255
    tuned = replace(_fitted(1.0, 1.0, 1.0), tuning=tuning)
    assert fit.choose(tuned, CANDIDATE, VERSION).artifact.params["num_leaves"] == 255
    assert "num_leaves" not in fit.Tuning().overrides()


def _ages(
    samples: Samples, rows: fit.TrainRows, split: DaySplit
) -> np.ndarray[tuple[int], np.dtype[np.int64]]:
    """学習の行ごとの、学習の最終日からの日数。"""
    last = max(split.fit).toordinal()
    return np.asarray(last - samples.day[rows.mask].astype(np.int64), dtype=np.int64)


def test_the_recency_weights_follow_the_age_of_the_day(tmp_path: Path) -> None:
    """**新しさの重み**：a 日前の行に min(1, 2^(−(a − 7) / h)) を掛ける。最後の 7 日は 1。

    **並びは学習の行**（重みの行と、行列・ラベルの行がずれない）。行は減らさない。
    """
    opened, samples, split = _prepared(tmp_path)
    rows = fit.train_rows(opened, samples, split, None, 2.0)
    assert np.array_equal(rows.mask, mask_of(samples, split.fit))
    assert rows.scale is not None and len(rows.scale) == rows.count
    ages = _ages(samples, rows, split)
    expected = np.minimum(1.0, np.exp2(-(ages - 7) / 2.0))
    assert np.array_equal(rows.scale, expected)
    assert bool(np.all(rows.scale[ages <= 7] == 1.0))
    assert rows.scale[ages == 12][0] == pytest.approx(2.0 ** (-2.5))
    dataset = fit.dataset_for(matrix_of(opened, split.fit), samples, rows, TARGETS[0])
    weight = samples.weight[rows.mask].astype(np.float64) * expected
    assert np.array_equal(np.asarray(dataset.get_weight()), weight)


def test_the_recency_weights_multiply_the_uniform_thinning(tmp_path: Path) -> None:
    """**薄めた後の行に掛ける**（`u` の n/k 倍と掛け合わせる）。"""
    opened, samples, split = _prepared(tmp_path)
    spec = _spec("u", 7 * ROWS_PER_DAY + 66)
    thinned = fit.train_rows(opened, samples, split, spec)
    both = fit.train_rows(opened, samples, split, spec, 2.0)
    assert np.array_equal(both.mask, thinned.mask)
    assert thinned.scale is not None and both.scale is not None
    ages = _ages(samples, both, split)
    expected = thinned.scale * np.minimum(1.0, np.exp2(-(ages - 7) / 2.0))
    assert np.array_equal(both.scale, expected)
