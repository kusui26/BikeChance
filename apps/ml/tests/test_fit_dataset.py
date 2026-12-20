"""学習の `Dataset` を 2 つのターゲットで使い回す（L1。`docs/261219_PLAN_memory.md` §6.1・§6.2）。

**主題は「使い回しても、別々に作ったときと同じ森が出ること」。** 同じでなければ入れない（§6.2）。
比べるのはモデルの文字列（`model_to_string`）で、木の形・閾値・葉の値・パラメータがすべて入る。

**単調制約はターゲットで違う。** 制約は当てはめのパラメータで、ビン分けには入らない——はずだが、
ビン分けのときの値が残れば、2 つ目のターゲットが 1 つ目の制約で育つ。そうなっても例外は出ない
ので、**制約を取り違えた森とは違う森になる**データで比べる（`test_the_data_can_tell_...`）。
"""

from collections.abc import Callable, Sequence
from typing import Final

import lightgbm as lgb
import numpy as np
import pytest

from bikechance_ml.eval.candidates import Candidate
from bikechance_ml.eval.dataset import TARGETS, Samples, Target
from bikechance_ml.features.arrays import Float32
from bikechance_ml.jobs import fit_lightgbm as fit
from bikechance_ml.models import forest, matrix
from tests.test_model_artifact import _features

#: 行数。**`min_data_in_leaf`（1000）でも木が何段か伸びる**大きさにする。
ROWS: Final[int] = 30_000

#: 候補 2 つ（使い回しは候補の間でもする）。
PAIR: Final[tuple[Candidate, ...]] = (Candidate(4, 0.15), Candidate(6, 0.3))


def _values() -> Float32:
    """本番と同じ列・カテゴリの位置。**当てる側の台数は 0〜20 の整数**にする。"""
    values = _features(ROWS, 20261221)
    rng = np.random.default_rng(20261221)
    for target in TARGETS:
        column = matrix.MODEL_COLUMNS.index(target.counts)
        values[:, column] = rng.integers(0, 21, size=ROWS)
    return values


def _samples(values: Float32) -> Samples:
    """答えは**台数に対して山なり**（中ほどで高い）。単調制約が効くと、効かないときと森が変わる。"""
    rng = np.random.default_rng(7)
    labels = {
        target.label: np.asarray(
            np.abs(values[:, matrix.MODEL_COLUMNS.index(target.counts)] - 10.0)
            + rng.normal(scale=3.0, size=ROWS)
            < 5.0,
            dtype=np.int8,
        )
        for target in TARGETS
    }
    zeros = np.zeros(ROWS, dtype=np.int16)
    return Samples(
        systems=("docomo-cycle", "hellocycling"),
        ports=("hellocycling/1",),
        system=np.ones(ROWS, dtype=np.int8),
        port=np.zeros(ROWS, dtype=np.int32),
        day=np.zeros(ROWS, dtype=np.int32),
        h_min=zeros,
        minute_of_day=zeros,
        dow_type=np.zeros(ROWS, dtype=np.int8),
        weight=np.asarray(rng.uniform(0.5, 3.0, size=ROWS), dtype=np.float32),
        labels=labels,
        counts={target.counts: zeros for target in TARGETS},
    )


VALUES: Final[Float32] = _values()
SAMPLES: Final[Samples] = _samples(VALUES)
ROWS_USED: Final[fit.TrainRows] = fit.TrainRows(np.ones(ROWS, dtype=np.bool_))


def _built() -> matrix.Matrix:
    """**呼ぶたびに新しい行列**（使い回す側は行列を手放すので、写しを渡す）。"""
    return matrix.Matrix(values=VALUES.copy(), columns=matrix.MODEL_COLUMNS)


def _separate(target: Target) -> lgb.Dataset:
    """**前の作り**：ターゲットごとに `Dataset` を作り、行列を持ち続ける。"""
    return lgb.Dataset(
        VALUES,
        label=fit.labels_for(SAMPLES, ROWS_USED, target),
        weight=SAMPLES.weight.astype(np.float64),
        feature_name=list(matrix.MODEL_COLUMNS),
        categorical_feature=list(matrix.categorical_indices()),
        free_raw_data=False,
    )


def _strings(train: Callable[[Target, Candidate], lgb.Booster]) -> dict[str, list[str]]:
    return {
        target.name: [train(target, one).model_to_string() for one in PAIR] for target in TARGETS
    }


def _separately() -> dict[str, list[str]]:
    datasets = {target.name: _separate(target) for target in TARGETS}
    return _strings(lambda target, one: fit.train_one(datasets[target.name], target, one))


def _shared(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """**いまの作り**：`fit_candidates` と同じく、1 つの `Dataset` を `_grow_target` に通す。"""
    made: dict[str, list[str]] = {}

    def growing(
        dataset: lgb.Dataset,
        target: Target,
        one: Candidate,
        blocks: Sequence[object],
        tuning: fit.Tuning = fit.DEFAULT_TUNING,
        columns: Sequence[str] = matrix.MODEL_COLUMNS,
    ) -> fit.Grown:
        booster = fit.train_one(dataset, target, one, tuning, columns)
        made.setdefault(target.name, []).append(booster.model_to_string())
        return fit.Grown(forest.flatten(booster.dump_model()), fit.Checked(0, 0.0), ())

    monkeypatch.setattr(fit, "grow", growing)
    dataset = fit.dataset_for(_built(), SAMPLES, ROWS_USED, TARGETS[0])
    for target in TARGETS:
        fit._grow_target(dataset, SAMPLES, ROWS_USED, target, PAIR, (), fit.DEFAULT_TUNING)
    return made


def test_sharing_the_dataset_grows_the_same_forests(monkeypatch: pytest.MonkeyPatch) -> None:
    """**2 ターゲット × 候補 2 つで、モデルの文字列が完全に一致する**（§6.2）。"""
    assert _shared(monkeypatch) == _separately()


def test_the_data_can_tell_a_swapped_constraint() -> None:
    """**このデータでは、単調制約を取り違えると森が変わる。** 上の一致は、制約がターゲットごとに
    効いていることの確かめにもなる（取り違えても同じ森が出るデータでは、何も確かめていない）。
    """
    dock, bike = TARGETS[1], TARGETS[0]
    one = PAIR[0]
    right = fit.train_one(_separate(dock), dock, one).model_to_string()
    swapped = lgb.train(fit.params_for(one, bike), _separate(dock), num_boost_round=one.trees)
    assert _trees(swapped.model_to_string()) != _trees(right)


def test_the_matrix_is_let_go_after_binning() -> None:
    """**ビン分けが済んだら、`Dataset` は行列を手放す**（`free_raw_data=True`）。

    呼ぶ側が行列を持ち続けなければ、学習の行列は当てはめの最中に残らない（1 行 274 B。§13.2）。
    """
    dataset = fit.dataset_for(_built(), SAMPLES, ROWS_USED, TARGETS[0])
    assert dataset.data is not None
    fit.train_one(dataset, TARGETS[0], PAIR[0])
    assert dataset.data is None, "ビン分けの後も行列を持っています"


def test_the_labels_are_the_target_answers_on_the_training_rows() -> None:
    """**行はターゲットで変わらない**（`rows.mask` は 1 つ）。答えだけが違う。"""
    keep = np.zeros(ROWS, dtype=np.bool_)
    keep[::3] = True
    rows = fit.TrainRows(keep)
    for target in TARGETS:
        labels = fit.labels_for(SAMPLES, rows, target)
        assert labels.dtype == np.float64
        assert np.array_equal(labels, SAMPLES.y(target)[keep].astype(np.float64))


def _trees(model: str) -> str:
    """モデルの文字列の木の部分（パラメータの行を除く）。"""
    return model.split("end of trees", 1)[0]
