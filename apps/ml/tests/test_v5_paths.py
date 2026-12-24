"""v5 の列が通る道（開発プランの D-54。計画の §16.4・§18.2 の E2）。

**森が行の上を歩くすべての所**で、v5 の森には v5 の列が付き、v4 の森は今までどおりに歩く。
  * 版と列の並び（`features/feature_sets.py`・`models/matrix.py`）
  * 成果物（列の並びは版で決まる。v5 の森に v5 の列の無い表を渡したら止まる）
  * 合成器（森の列の並びで行列を作る）・境目の測り（`build_composite.with_added`）
  * 週次の試し（森が v5 なら日次の表も写す。`weekly_refit.trial_parts`）
  * 当てはめ（`--feature-set`。置く回では断る。比べる森の版が混ざっても同じ行で測る）
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Final

import lightgbm as lgb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bikechance_ml.baselines.climatology import FromSamples
from bikechance_ml.eval import prediction_table
from bikechance_ml.eval.candidates import Candidate
from bikechance_ml.eval.dataset import TARGETS
from bikechance_ml.features import feature_sets, profile
from bikechance_ml.features.added_columns import attach
from bikechance_ml.features.constants import HORIZONS_MIN
from bikechance_ml.features.grid import profile_path
from bikechance_ml.features.schema import SCHEMA
from bikechance_ml.io.supabase import PARQUET_BUCKET
from bikechance_ml.jobs import build_composite, profile_days, refit_record
from bikechance_ml.jobs import fit_lightgbm as fit
from bikechance_ml.jobs import weekly_refit as job
from bikechance_ml.jobs.window import Added, matrix_of
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models import composite, forest, matrix
from tests import composite_fixture as fixture
from tests import features_fixture
from tests.daily_fixture import write_dailies
from tests.gen_golden_v5 import golden_rows, read_fixture_daily
from tests.test_fit_lightgbm import CANDIDATE
from tests.test_model_artifact import TOLERANCE
from tests.test_weekly_refit import ACTIVE, DAY, _env, _port
from tests.test_window import GOLDEN, read_local, write_samples

V5: Final[feature_sets.FeatureSet] = feature_sets.FEATURE_SETS["v5"]
V5_COLUMNS: Final[tuple[str, ...]] = matrix.columns_for("v5")

#: v5 の列を付けた学習サンプルのゴールデンの行（`tests/gen_golden_v5.py`）。
ATTACHED: Final[pa.Table] = golden_rows()


# ── 版と列の並び ──────────────────────────────────────────────
def test_v4_and_v5_can_be_placed() -> None:
    """**置いて配れるのは v4 と v5**（推論が列を作れる版）。測るだけの版は置かない・配らない。"""
    placeable = {name for name, one in feature_sets.FEATURE_SETS.items() if one.placeable}
    assert placeable == {"v4", "v5"}
    assert feature_sets.placeable_names() == ("v4", "v5")


def test_the_v5_columns_follow_the_v4_columns() -> None:
    """**v4 の列は変えず、後ろに足す**（v4 の森には前の 69 列だけを渡せる）。"""
    assert matrix.columns_for("v4") == matrix.MODEL_COLUMNS
    assert V5_COLUMNS[: len(matrix.MODEL_COLUMNS)] == matrix.MODEL_COLUMNS
    assert len(V5_COLUMNS) == len(matrix.MODEL_COLUMNS) + 14
    fl = matrix.columns_for("v5-fl")
    assert fl == (*matrix.MODEL_COLUMNS, *feature_sets.FLOW_COLUMNS)
    assert matrix.columns_for("v5-lg") == (*matrix.MODEL_COLUMNS, *feature_sets.LONG_COLUMNS)


def test_the_added_names_are_not_sample_columns() -> None:
    """**学習サンプルの列と名前がかぶらない**（かぶると、どちらを読むかが決まらない）。"""
    added = set(feature_sets.FLOW_COLUMNS) | set(feature_sets.LONG_COLUMNS)
    assert added.isdisjoint(SCHEMA.names)


def test_an_unknown_feature_set_is_refused() -> None:
    with pytest.raises(feature_sets.UnknownFeatureSetError):
        matrix.columns_for("v6")
    assert feature_sets.families_for("v6") == (), "知らない版の森は v4 の並び（足さない）"
    assert feature_sets.families_for("v5") == ("fl", "lg")


# ── 行列 ──────────────────────────────────────────────────────
def test_the_v4_part_of_a_v5_matrix_is_the_v4_matrix() -> None:
    """**v5 の行列の前の 69 列は、v4 の行列とビット単位で同じ。**"""
    v4 = matrix.build(GOLDEN)
    v5 = matrix.build(ATTACHED, columns=V5_COLUMNS)
    np.testing.assert_array_equal(v5.values[:, : len(matrix.MODEL_COLUMNS)], v4.values)
    np.testing.assert_array_equal(matrix.build(ATTACHED).values, v4.values)


def test_a_v5_matrix_needs_the_v5_columns() -> None:
    """**v5 の列の無い表では作らない**（黙って欠けとして歩かない）。"""
    with pytest.raises(matrix.MissingColumnsError, match="fl_mean_bikes_now"):
        matrix.build(GOLDEN, columns=V5_COLUMNS)


def test_selecting_the_v4_columns_shares_the_memory() -> None:
    """**前から続く列は写さない**（v5 の行列から v4 の森の 69 列）。続かない選び方は写す。"""
    built = matrix.build(ATTACHED, columns=V5_COLUMNS)
    v4 = matrix.select(built, matrix.MODEL_COLUMNS)
    assert np.shares_memory(v4.values, built.values)
    long = matrix.select(built, matrix.columns_for("v5-lg"))
    assert not np.shares_memory(long.values, built.values)
    np.testing.assert_array_equal(
        long.values[:, -6:], built.values[:, -6:], err_msg="LG の列が同じ値で届く"
    )
    with pytest.raises(matrix.MissingColumnsError):
        matrix.select(matrix.build(GOLDEN), V5_COLUMNS)


@pytest.mark.parametrize(
    ("target", "added", "constrained"),
    [
        ("bike", True, {"bikes", "fl_exp_bikes"}),
        ("dock", True, {"docks", "fl_exp_docks"}),
        ("bike", False, {"bikes"}),
        ("dock", False, {"docks"}),
    ],
)
def test_the_added_monotone_constraints(target: str, added: bool, constrained: set[str]) -> None:
    """**到着の見込みも当てる側に +1**（FLG− は外す）。v4 の並びでは今までどおり 1 列だけ。"""
    signs = matrix.monotone_constraints(target, V5_COLUMNS, added=added)
    assert {name for name, sign in zip(V5_COLUMNS, signs, strict=True) if sign} == constrained
    v4 = matrix.monotone_constraints(target)
    assert sum(v4) == 1 and v4[matrix.MODEL_COLUMNS.index(matrix.MONOTONE_COLUMNS[target])] == 1


# ── 成果物 ────────────────────────────────────────────────────
def _v5_forest(rounds: int = 6) -> lightgbm_artifact.LightGbmArtifact:
    """v5 の列で当てはめた小さな森（列の位置を確かめるため、v5 の列が効くラベルにする）。"""
    values = matrix.build(pa.concat_tables([ATTACHED] * 40), columns=V5_COLUMNS).values.copy()
    rng = np.random.default_rng(20261221)
    values[:, len(matrix.MODEL_COLUMNS) :] += rng.normal(size=(values.shape[0], 14)).astype(
        np.float32
    )
    made: dict[str, forest.Forest] = {}
    for name in ("bike", "dock"):
        column = V5_COLUMNS.index("fl_exp_bikes" if name == "bike" else "lg_p_dock")
        label = (np.nan_to_num(values[:, column]) > np.nanmedian(values[:, column])).astype(float)
        booster = lgb.train(
            {"objective": "binary", "num_leaves": 7, "min_data_in_leaf": 5, "verbose": -1},
            lgb.Dataset(values, label=label, feature_name=list(V5_COLUMNS), free_raw_data=False),
            num_boost_round=rounds,
        )
        made[name] = forest.flatten(booster.dump_model())
    return lightgbm_artifact.build(
        forests=made,
        model_version="lgbm-v1-v5test",
        feature_set="v5",
        created_at="2026-12-21T00:00:00+00:00",
        train_days=["2026-09-08"],
        horizons_min=HORIZONS_MIN,
        params={"objective": "binary"},
    )


FOREST_V5: Final[lightgbm_artifact.LightGbmArtifact] = _v5_forest()


def test_a_v5_artifact_burns_in_the_v5_columns() -> None:
    """**列の並びは版で決まる**（v5 は 83 列）。書いて読んでも同じ。"""
    assert FOREST_V5.columns == V5_COLUMNS
    for name, one in FOREST_V5.forests.items():
        assert int(one.feature.max()) >= len(matrix.MODEL_COLUMNS), f"{name} が v5 の列で分かれる"
    body = lightgbm_artifact.to_bytes(FOREST_V5)
    assert lightgbm_artifact.from_bytes(body).columns == V5_COLUMNS


def test_a_v5_label_on_v4_columns_is_refused() -> None:
    """**版と列の並びが食い違えば読まない**（木が別の特徴量で分岐する）。"""
    lying = replace(FOREST_V5, columns=matrix.MODEL_COLUMNS)
    with pytest.raises(lightgbm_artifact.ArtifactMismatchError):
        lightgbm_artifact.from_bytes(lightgbm_artifact.to_bytes(lying))


def test_an_unknown_label_still_needs_the_v4_columns() -> None:
    """**知らない版は、いまと同じく v4 の並び**を求める（配るかどうかは登録簿が版で決める）。"""
    assert lightgbm_artifact.expected_columns("v1") == matrix.MODEL_COLUMNS
    assert lightgbm_artifact.expected_columns("v5") == V5_COLUMNS


def test_the_v5_predictor_reads_the_v5_columns() -> None:
    """**v5 の森は v5 の列で歩く。** 列の無い表（v4 のまま）では止まる。"""
    predictor = lightgbm_artifact.to_predictor(FOREST_V5)
    at = datetime(2026, 9, 7, 9, 0, tzinfo=UTC)
    made = predictor.predict("hellocycling", at, ATTACHED)
    built = matrix.build(ATTACHED, columns=V5_COLUMNS)
    assert set(made.probability) == {"bike", "dock"}
    for name, values in made.probability.items():
        expected = forest.probability(FOREST_V5.forests[name], built.values)
        assert float(np.abs(values - expected).max()) < TOLERANCE
    with pytest.raises(matrix.MissingColumnsError):
        predictor.predict("hellocycling", at, GOLDEN)


def test_the_composite_walks_a_v5_forest_on_v5_columns() -> None:
    """**合成器も森の列の並びで行列を作る**（`_walk_forest`）。列が無ければ止まる。"""
    walks = {target.name: np.ones(ATTACHED.num_rows, dtype=np.bool_) for target in TARGETS}
    walked = composite._walk_forest(FOREST_V5, walks, ATTACHED)
    built = matrix.build(ATTACHED, columns=V5_COLUMNS)
    assert set(walked) == {"bike", "dock"}
    for name, values in walked.items():
        np.testing.assert_array_equal(
            values, forest.probability(FOREST_V5.forests[name], built.values)
        )
    with pytest.raises(matrix.MissingColumnsError):
        composite._walk_forest(FOREST_V5, walks, GOLDEN)


# ── 境目の測りと週次の試し ────────────────────────────────────
def test_the_border_rows_get_the_columns_of_the_forest() -> None:
    """**v5 の森なら、その日の前日の版から列を付ける。** v4 ならそのまま。"""
    day = features_fixture.DAY
    same = build_composite.with_added(GOLDEN, "v4", day, read_fixture_daily)
    assert same is GOLDEN
    made = build_composite.with_added(GOLDEN, "v5", day, read_fixture_daily)
    assert made.equals(ATTACHED)


def test_the_trial_copies_the_dailies_of_a_v5_forest(tmp_path: Path) -> None:
    """**森が v5 なら、境目が読む日次の表も写す**（無い日は写さない。測る側が飛ばす）。"""
    port = _port()
    present = profile_days.needed_days((DAY,), ("fl", "lg"))[::2]
    for day in present:
        port.objects[(PARQUET_BUCKET, profile_path(day, profile.DAILY_NAME))] = b"daily"
    env = _env(tmp_path, port, trial=True)
    b3 = tmp_path / "b3.json.gz"
    b3.write_bytes(fixture.b3_body())
    fitted = refit_record.Fitted(artifact=fixture.b3(), body=b"", path=b3)
    v5 = replace(fixture.build(), lightgbm=replace(fixture.FOREST, feature_set="v5"))
    serving = refit_record.Serving(active=ACTIVE, shadow=None, composite=v5)
    parts = job.trial_parts(env, fitted, serving)
    copied = sorted(path.parent.name for path in parts.glob("profiles/*/daily.parquet"))
    assert copied == [f"date={day:%Y-%m-%d}" for day in present]
    assert job.daily_paths("v4", DAY) == ()
    assert len(job.daily_paths("v5", DAY)) == 84
    assert len(job.daily_paths("v5-fl", DAY)) == profile.PROFILE_DAYS


# ── 当てはめ ──────────────────────────────────────────────────
#: 15 日の窓（学習 13 日・パージ 1 日・検証 1 日）と、その前の 84 日の日次。
DAYS: Final[tuple[date, ...]] = tuple(
    date(2026, 9, 7) + timedelta(days=offset) for offset in range(15)
)


def _argv(root: Path, *extra: str) -> list[str]:
    return ["--from", f"{DAYS[0]}", "--to", f"{DAYS[-1]}", "--local", str(root), *extra]


@pytest.mark.parametrize("placing", [["--upload"], ["--upload", "--register", "--card", "c.md"]])
@pytest.mark.parametrize("name", ["v5-fl", "v5-lg"])
def test_a_measuring_set_is_refused_when_placing(
    name: str, placing: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """**測るだけの版の森は置かない**（当てはめる前に止める）。"""
    assert fit.run(_argv(Path("/tmp/x"), "--feature-set", name, *placing)) == 2
    assert f"特徴量の版 {name} は置けません" in capsys.readouterr().err


def test_v5_can_be_placed_with_its_own_constraints() -> None:
    """**v5 の森は置く回に進める**（推論が列を作れる）。作りは版の決まり（足した列は制約なし）。"""
    argv = _argv(Path("/tmp/x"), "--feature-set", "v5", "--upload", "--register", "--card", "c.md")
    request = fit.request_of(
        fit._arguments([one for one in argv if one not in ("--local", "/tmp/x")])
    )
    assert request.feature_set == V5
    assert request.tuning.resolved(request.feature_set).added_monotone is False


@pytest.mark.parametrize(
    ("flags", "refused", "explicit"),
    [
        (["--no-added-monotone"], True, None),
        (["--added-monotone"], True, None),
        (["--no-added-monotone", "--feature-set", "v5-lg"], True, None),
        (["--no-added-monotone", "--feature-set", "v5"], False, False),
        (["--added-monotone", "--feature-set", "v5"], False, True),
        (["--no-added-monotone", "--feature-set", "v5-fl"], False, False),
    ],
)
def test_the_added_constraints_are_stated_only_with_the_flow_family(
    flags: list[str], refused: bool, explicit: bool | None
) -> None:
    """**FL の族の無い版では何も変わらない**ので、書き間違いとして止める。明示は測るだけの作り。"""
    options = fit._arguments(_argv(Path("/tmp/x"), *flags))
    if refused:
        with pytest.raises(fit.OptionError):
            fit.request_of(options)
    else:
        request = fit.request_of(options)
        assert request.tuning.added_monotone is explicit and not request.tuning.is_default


def test_both_constraint_flags_are_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """**付ける・外すを両方書いたら止める**（どちらが効くかを黙って決めない）。"""
    with pytest.raises(SystemExit):
        fit._arguments(_argv(Path("/tmp/x"), "--added-monotone", "--no-added-monotone"))
    assert "not allowed with" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("name", "expected"),
    [("v4", None), ("v5", False), ("v5-fl", True), ("v5-lg", None)],
)
def test_each_feature_set_decides_the_added_constraints(name: str, expected: bool | None) -> None:
    """**版の決まり**（段 F の判定、D-54 の追記）：v5 は外し、v5-fl は付ける。"""
    chosen = feature_sets.feature_set(name)
    assert chosen.added_monotone is expected
    assert fit.DEFAULT_TUNING.resolved(chosen).added_monotone is expected
    stated = fit.Tuning(added_monotone=True)
    assert stated.resolved(chosen) == stated, "明示した作りは版の決まりで上書きしない"


def test_the_default_is_v4() -> None:
    request = fit.request_of(fit._arguments(_argv(Path("/tmp/x"))))
    assert request.feature_set == feature_sets.V4


def test_the_parameters_carry_the_added_constraints() -> None:
    """**単調制約の長さは行列の列の数**（83 列なら 83）。v5 の決まり（FLG−）は足した列だけ外す。"""
    decided = fit.DEFAULT_TUNING.resolved(V5)
    for target in TARGETS:
        params = fit.params_for(CANDIDATE, target, fit.Tuning(added_monotone=True), V5_COLUMNS)
        signs = params["monotone_constraints"]
        assert isinstance(signs, list) and len(signs) == len(V5_COLUMNS) and sum(signs) == 2
        dropped = fit.params_for(CANDIDATE, target, decided, V5_COLUMNS)
        kept = dropped["monotone_constraints"]
        assert isinstance(kept, list) and len(kept) == len(V5_COLUMNS) and sum(kept) == 1


def test_unresolved_constraints_are_refused_on_added_columns() -> None:
    """**版の決まりを解かずに足した列の行列へ来たら止める**（黙ってどちらかに倒さない）。"""
    with pytest.raises(fit.UnresolvedMonotoneError):
        fit.params_for(CANDIDATE, TARGETS[0], fit.DEFAULT_TUNING, V5_COLUMNS)
    v4 = fit.params_for(CANDIDATE, TARGETS[0], fit.DEFAULT_TUNING, matrix.MODEL_COLUMNS)
    signs = v4["monotone_constraints"]
    assert isinstance(signs, list) and sum(signs) == 1, "足した列の無い行列は決まりが要らない"


def _local_v5(tmp_path: Path) -> Path:
    root = write_samples(tmp_path, dict.fromkeys(DAYS, True))
    return write_dailies(root, profile_days.needed_days(DAYS, ("fl", "lg")))


def test_the_matrix_gets_the_v5_columns_day_by_day(tmp_path: Path) -> None:
    """**前の 69 列は v4 の行列と同じ**で、後ろの 14 列はその日の前日の版から付く。"""
    root = _local_v5(tmp_path)
    opened = read_local(root, DAYS)
    read = profile_days.daily_reader(None, root)
    days = DAYS[-3:]
    v5 = matrix_of(opened, days, added=Added(("fl", "lg"), read))
    v4 = matrix_of(opened, days)
    np.testing.assert_array_equal(v5.values[:, : len(matrix.MODEL_COLUMNS)], v4.values)
    profiles = profile_days.day_profiles(read, days, ("fl", "lg"))
    tables = [
        attach(
            pq.read_table(root / f"features/date={day:%Y-%m-%d}/part.parquet"), ("fl", "lg"), one
        )
        for day, one in zip(days, profiles, strict=True)
    ]
    expected = matrix.build(pa.concat_tables(tables), columns=V5_COLUMNS)
    np.testing.assert_array_equal(v5.values, expected.values)


def test_a_v5_run_writes_a_v5_artifact(tmp_path: Path) -> None:
    """**`--feature-set v5` の回は、成果物・予測の表・報告書が v5 と言う**（本物の LightGBM）。"""
    root = _local_v5(tmp_path)
    out, report, where = tmp_path / "f.json.gz", tmp_path / "r.md", tmp_path / "p.parquet"
    argv = _argv(root, "--no-profile", "--feature-set", "v5", "--candidates", "3:0.3")
    extra = ["--out", str(out), "--report", str(report), "--predictions", str(where)]
    assert fit.run([*argv, *extra]) == 0
    made = lightgbm_artifact.from_bytes(out.read_bytes())
    assert (made.feature_set, made.columns) == ("v5", V5_COLUMNS)
    assert made.params[fit.ADDED_MONOTONE_PARAM] is False, "作りを成果物に残す（E3）"
    facts = prediction_table.facts_of(pq.read_table(where))
    assert facts["feature_set"] == "v5"
    tuning = facts["tuning"]
    assert isinstance(tuning, dict)
    assert (tuning["added_monotone"], tuning["added_monotone_explicit"]) == (False, False)
    assert "feature_set = v5" in report.read_text(encoding="utf-8")


def test_a_v5_forest_is_compared_on_the_same_rows(tmp_path: Path) -> None:
    """**v4 の候補と v5 の比べる森を、同じ検証の行で測る**（行列は 1 つ、森ごとに列を選ぶ）。"""
    root = _local_v5(tmp_path)
    opened = read_local(root, DAYS)
    samples, split = fit.prepare(opened, eval_days=1, purge_days=1, allow_mixed_weather=False)
    read = profile_days.daily_reader(None, root)
    compared = {"森 v5": fit.ComparedForest(FOREST_V5.forests, V5)}
    fitted = fit.fit_and_score(
        opened,
        samples,
        split,
        FromSamples(),
        (Candidate(2, 0.3),),
        compared,
        fit.DEFAULT_TUNING,
        fit.Profiles(feature_sets.V4, read),
    )
    assert fitted.feature_set == feature_sets.V4
    expected = fit.predict_on(
        FOREST_V5.forests, matrix_of(opened, split.evaluate, added=Added(("fl", "lg"), read))
    )
    assert {one.target.name for one in fitted.outcome.fits} == {"bike", "dock"}
    for one in fitted.outcome.fits:
        np.testing.assert_array_equal(one.probability["森 v5"], expected[one.target.name])


def test_a_v5_forest_cannot_be_compared_without_the_dailies(tmp_path: Path) -> None:
    """**日次の表を取る口が無ければ、v5 の森は比べられない**（列の無い行で測らない）。"""
    opened = read_local(write_samples(tmp_path, dict.fromkeys(DAYS, True)), DAYS)
    samples, split = fit.prepare(opened, eval_days=1, purge_days=1, allow_mixed_weather=False)
    compared = {"森 v5": fit.ComparedForest(FOREST_V5.forests, V5)}
    with pytest.raises(fit.CompareForestError):
        fit.fit_and_score(opened, samples, split, FromSamples(), (CANDIDATE,), compared)
