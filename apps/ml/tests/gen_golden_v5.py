"""v5 の列（FL・LG）のゴールデンを作り直す（開発プランの D-54。計画の §16.4）。

    cd apps/ml && ./.venv/bin/python -m tests.gen_golden_v5

学習サンプルのゴールデン（`tests/features_fixture.py` の `expected.csv` の行）に、作り物の
日次の表（`tests/daily_fixture.py`。基準の日の前の 84 日）から v5 の列を付け、行の鍵と一緒に
`expected_v5.csv` に書く。**列の作り方を変えたら必ず走らせ、差分をレビューする。**
"""

import csv
import io
from datetime import date
from typing import Final

import pyarrow as pa
import pyarrow.parquet as pq

from bikechance_ml.features import build
from bikechance_ml.features.added_columns import KEY_COLUMNS, attach
from bikechance_ml.features.feature_sets import FAMILIES, columns_of
from bikechance_ml.jobs import profile_days
from tests import features_fixture as fixture
from tests.daily_fixture import daily_for

#: 書き出し先。
EXPECTED_V5: Final = fixture.DIRECTORY / "expected_v5.csv"

#: 付ける族（v5 のすべて）。
FAMILIES_V5: Final[tuple[str, ...]] = tuple(FAMILIES)

#: 書く列：行の鍵と、v5 の列。
WRITTEN: Final[tuple[str, ...]] = (*KEY_COLUMNS, *columns_of(FAMILIES_V5))


def golden_rows() -> pa.Table:
    """学習サンプルのゴールデンの行に、v5 の列を付けた表（**学習の道**：日次の窓の和）。"""
    table = build.build_day(fixture.build_inputs()).table
    profiles = next(profile_days.day_profiles(read_fixture_daily, (fixture.DAY,), FAMILIES_V5))
    return attach(table, FAMILIES_V5, profiles)


def read_fixture_daily(day: date) -> bytes | None:
    """作り物の日次を Parquet のバイト列で渡す（`profile_days.ReadDaily`）。"""
    buffer = io.BytesIO()
    pq.write_table(daily_for(day), buffer)
    return buffer.getvalue()


def to_csv(table: pa.Table) -> str:
    """鍵と v5 の列を CSV にする。**NaN は空欄**、浮動小数は 6 桁で丸める（`gen_golden` と同じ）"""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(WRITTEN)
    for row in table.select(list(WRITTEN)).to_pylist():
        writer.writerow([_cell(row[name]) for name in WRITTEN])
    return buffer.getvalue()


def _cell(value: object) -> str:
    if value is None or (isinstance(value, float) and value != value):
        return ""
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


if __name__ == "__main__":
    text = to_csv(golden_rows())
    EXPECTED_V5.write_text(text, encoding="utf-8")
    print(f"expected_v5.csv: {text.count(chr(10)) - 1} 行")
