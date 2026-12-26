"""**いま配っている形（v4 の森の合成器）の予測は、1 つも変わらない**（計画の §18.2 の E5）。

凍らせた成果物（`tests/gen_golden_serving.py`）を active にして 1 周期を回し、配った確率・確度・
森を歩いた行の数・プロファイルを取りに行った回数が、E5 の**前**のコードで作った見本と同じことを
見る。本番の入力では、丸める前の確率もビット単位で同じことを手元で確かめた（E5 の PR）。
"""

import json
from datetime import date, datetime

import pytest

from bikechance_ml.models import composite, registry
from tests import gen_golden_serving as golden
from tests import infer_fixture as serving

EXPECTED: list[dict[str, object]] = json.loads(golden.EXPECTED_V4.read_text(encoding="utf-8"))


@pytest.mark.parametrize("system_id", serving.SYSTEMS)
@pytest.mark.parametrize(("at", "holidays"), golden.CYCLES)
def test_the_v4_artifact_serves_what_it_served_before(
    at: datetime, holidays: tuple[date, ...], system_id: str
) -> None:
    made = golden.cycle_record(golden.frozen_body(), system_id, at, holidays)
    registry.forget()
    expected = [
        one for one in EXPECTED if (one["system_id"], one["at"]) == (system_id, at.isoformat())
    ]
    assert expected == [json.loads(json.dumps(made))]


def test_the_golden_walks_the_forest_almost_everywhere() -> None:
    """**空振りしていない**：ほとんどの行が森を通り、確率が 1 通りでない。"""
    artifact = composite.from_bytes(golden.frozen_body())
    assert artifact.feature_set == "v4"
    assert len(artifact.lightgbm_cells()) > 200
    assert len(EXPECTED) == len(golden.CYCLES) * len(serving.SYSTEMS)
    rows = [row for one in EXPECTED for row in _rows(one)]
    assert len({value for row in rows for value in row}) > 10


def _rows(record: dict[str, object]) -> list[list[int]]:
    rows = record["rows"]
    assert isinstance(rows, list)
    return [row["p_bike_x1000"] for row in rows]
