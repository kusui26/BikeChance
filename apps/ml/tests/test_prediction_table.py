"""検証の行の予測の表（`eval/prediction_table.py`）を留める。

**腕どうしを同じ行の上で比べるための表**なので、**窓の長さが違う腕でも鍵が同じになること**を
いちばん重く見る（`Samples` の語彙は窓ぜんぶの和集合で、番号がずれる）。
"""

from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bikechance_ml.eval import prediction_table as table_module
from bikechance_ml.eval.dataset import Samples, merge, to_chunk
from bikechance_ml.eval.split import mask_of
from bikechance_ml.features.arrays import Float64
from tests import eval_fixture as eval_rows

DAY_OLD, DAY_FIT, DAY_EVAL = eval_rows.DAYS
CANDIDATE = "LGBM 70×0.15"
ROLES = {"B3": table_module.REFERENCE, CANDIDATE: table_module.CANDIDATE}


def _day_rows(day: date, stations: tuple[str, ...]) -> list[dict[str, object]]:
    return [
        eval_rows.row(day, system, station, h, bikes=index % 4, docks=3, y_bike=1, y_dock=index % 2)
        for index, (system, station, h) in enumerate(
            (system, station, h)
            for system in ("docomo-cycle", "hellocycling")
            for station in stations
            for h in (5, 30)
        )
    ]


def _samples(*days: tuple[date, tuple[str, ...]]) -> Samples:
    """日ごとに開いて合流させる（`jobs/window.samples_of` と同じ経路）。"""
    return merge([to_chunk(eval_rows.to_table(_day_rows(day, stations))) for day, stations in days])


def _probability(rows: int, shift: float = 0.0) -> dict[str, dict[str, Float64]]:
    base = np.linspace(0.05, 0.95, rows)
    return {
        target: {"B3": base.copy(), CANDIDATE: np.clip(base + shift, 0.0, 1.0)}
        for target in ("bike", "dock")
    }


def _table(samples: Samples, facts: dict[str, object] | None = None) -> pa.Table:
    evaluated = samples.take(mask_of(samples, (DAY_EVAL,)))
    precip = np.where(np.arange(len(evaluated)) % 3 == 0, np.nan, 1.5)
    return table_module.build(
        evaluated, precip, _probability(len(evaluated)), ROLES, facts or {"fold": "F1"}
    )


SHORT = _samples((DAY_FIT, ("a", "b")), (DAY_EVAL, ("b", "c")))
#: 窓が長く、検証の日に無いポート（`z`）を持つ腕
LONG = _samples((DAY_OLD, ("z",)), (DAY_FIT, ("a", "b")), (DAY_EVAL, ("b", "c")))


def test_arms_with_different_windows_get_the_same_keys() -> None:
    """**窓の長さが違っても、同じ検証の行は同じ鍵になる。**

    `Samples` の番号は窓ぜんぶの語彙で振られる（`LONG` は `z` のぶんずれる）。検証の行だけで
    辞書を作り直していなければ、ここで番号が食い違う。
    """
    assert SHORT.ports != LONG.ports
    short, long = _table(SHORT), _table(LONG)
    for name in table_module.KEY_COLUMNS:
        assert short.column(name).equals(long.column(name)), f"{name} が腕で違います"


def test_the_dictionary_holds_only_the_words_of_the_validation_rows() -> None:
    port = _table(LONG).column("port").combine_chunks()
    assert port.dictionary.to_pylist() == [
        "docomo-cycle/b",
        "docomo-cycle/c",
        "hellocycling/b",
        "hellocycling/c",
    ]


def test_the_columns_and_types() -> None:
    made = _table(SHORT)
    assert made.num_rows == 8
    assert made.schema.field("day").type == pa.date32()
    assert made.column("day").to_pylist() == [DAY_EVAL] * 8
    assert made.schema.field("weight").type == pa.float32()
    assert made.schema.field(table_module.column_name("bike", CANDIDATE)).type == pa.float32()
    assert set(made.column_names) >= {"y_bike", "y_dock", "bikes", "docks", "dow_type"}
    assert made.column(table_module.RAIN_COLUMN).null_count == 0, "雨の不明は NaN で持つ"


def test_the_column_names_are_plain() -> None:
    assert table_module.column_name("bike", CANDIDATE) == "p_bike__lgbm_70x0.15"
    assert table_module.column_name("dock", "B3") == "p_dock__b3"
    assert table_module.column_name("bike", "森 lgbm-v1-20261205") == (
        "p_bike__forest_lgbm-v1-20261205"
    )


def test_the_metadata_says_what_each_column_is(tmp_path: Path) -> None:
    """**読む側は名前を解かずに、役割で引く。** Parquet を通っても落ちない。"""
    where = tmp_path / "predictions.parquet"
    pq.write_table(_table(SHORT, {"fold": "F2", "n_fit": 12}), where)
    facts = table_module.facts_of(pq.read_table(where))
    assert facts["format"] == table_module.FORMAT
    assert (facts["fold"], facts["n_fit"]) == ("F2", 12)
    columns = facts["columns"]
    assert isinstance(columns, dict)
    assert columns["p_bike__b3"] == {"target": "bike", "model": "B3", "role": "reference"}


def test_a_short_column_is_refused() -> None:
    evaluated = SHORT.take(mask_of(SHORT, (DAY_EVAL,)))
    with pytest.raises(table_module.MisalignedPredictionsError):
        table_module.build(evaluated, np.zeros(3), _probability(len(evaluated)), ROLES, {})


def test_two_models_with_the_same_column_name_are_refused() -> None:
    evaluated = SHORT.take(mask_of(SHORT, (DAY_EVAL,)))
    probability = {
        target: {**by_model, "lgbm 70x0.15": by_model[CANDIDATE]}
        for target, by_model in _probability(len(evaluated)).items()
    }
    roles = {**ROLES, "lgbm 70x0.15": table_module.COMPARED}
    with pytest.raises(table_module.DuplicateColumnError):
        table_module.build(evaluated, np.zeros(len(evaluated)), probability, roles, {})


def test_a_table_without_metadata_is_refused() -> None:
    with pytest.raises(ValueError, match="メタデータ"):
        table_module.facts_of(pa.table({"x": [1]}))
