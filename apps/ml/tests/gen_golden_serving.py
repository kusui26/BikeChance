"""**v4 の成果物の予測**のゴールデンを作り直す（計画の §18.2 の E5、開発プランの D-54）。

    cd apps/ml && ./.venv/bin/python -m tests.gen_golden_serving
    cd ../.. && pnpm prettier --write apps/ml/tests/fixtures/serving_golden

推論に v5 の列を足しても、**いま配っている形（v4 の森の合成器）の予測は 1 つも変わらない**ことを
留めるための見本である。最初の版は、E5 の**前**のコードで作った。

  * `composite_v4.json`：凍らせた合成器（B3・森・門の表。`tests/composite_fixture.py` の部品）の
    gzip を解いたもの（部品は中で gzip のまま。`*.json.gz` は git が無視する）。
    当てはめ直すと機械や LightGBM の版で木が変わるので、**成果物をそのまま置く**。門の表は、
    B3 に残す 2 セルのほかは**全セルを森に回す**（森を通る行を増やし、違いを見逃さない）
  * `expected_v4.json`：その成果物を active にして回した周期の、配った確率・確度と、読んだ行群の数

**意図して予測を変えたとき以外は作り直さない。** 作り直したら差分をレビューする。
"""

import gzip
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Final

from bikechance_ml.eval.dataset import BUCKET_LABELS, TARGETS
from bikechance_ml.features.constants import HORIZONS_MIN
from bikechance_ml.features.grid import JST
from bikechance_ml.jobs.infer import run_inference
from bikechance_ml.models import composite, registry
from bikechance_ml.models.registry import Registered
from tests import composite_fixture, test_infer
from tests import infer_fixture as serving

DIRECTORY: Final[Path] = Path(__file__).parent / "fixtures" / "serving_golden"
ARTIFACT_V4: Final[Path] = DIRECTORY / "composite_v4.json"
EXPECTED_V4: Final[Path] = DIRECTORY / "expected_v4.json"

#: 回す時刻と祝日。**昼・日をまたぐ夜・全水平が翌日の 23:55・祝日の前夜。**
CYCLES: Final[tuple[tuple[datetime, tuple[date, ...]], ...]] = (
    (datetime(2026, 9, 9, 10, 0, tzinfo=JST), ()),
    (datetime(2026, 9, 11, 21, 30, tzinfo=JST), ()),
    (datetime(2026, 9, 11, 23, 55, tzinfo=JST), ()),
    (datetime(2026, 9, 22, 23, 0, tzinfo=JST), (date(2026, 9, 23),)),
)


def frozen_body() -> bytes:
    """置いてある合成器を、Storage に在る形（gzip）で返す。"""
    return gzip.compress(ARTIFACT_V4.read_bytes(), mtime=0)


def frozen_composite() -> bytes:
    """凍らせる合成器。**B3 に残すセルのほかは、全セルを森に回す。**"""
    kept = {key for key, _ in composite_fixture.B3_CELLS}
    cells = [
        (system, target.name, h_min, bucket)
        for system in sorted(serving.SYSTEMS)
        for target in TARGETS
        for h_min in HORIZONS_MIN
        for bucket in BUCKET_LABELS
    ]
    gates = composite_fixture.gates_body(lightgbm_cells=[one for one in cells if one not in kept])
    made = composite.assemble(
        composite_fixture.parts(gates=gates),
        model_version=composite_fixture.VERSION,
        created_at=composite_fixture.CREATED_AT,
    )
    return composite.to_bytes(made)


def port_for(body: bytes, at: datetime, holidays: tuple[date, ...]) -> test_infer.FakePort:
    """凍らせた合成器を active にした口（**前日の 28 日の表は在る**）。"""
    made = composite.from_bytes(body)
    path = composite.artifact_path(made.model_version)
    port = test_infer.FakePort(
        base=at - timedelta(minutes=2), model_bodies={path: body}, holidays=holidays
    )
    port.registered = Registered(
        model_version=made.model_version,
        kind=registry.COMPOSITE_KIND,
        feature_set=made.feature_set,
        artifact_path=path,
        status="active",
    )
    return test_infer.put_profile(port, at.astimezone(JST).date() - timedelta(days=1))


def cycle_record(
    body: bytes, system_id: str, at: datetime, holidays: tuple[date, ...]
) -> dict[str, object]:
    """1 周期を回し、配った行と読みの記録だけを取り出す。"""
    registry.forget()
    port = port_for(body, at.astimezone(UTC), holidays)
    summary = run_inference(port, system_id, at.astimezone(UTC))
    assert summary.status == "ok", summary.error
    return {
        "system_id": system_id,
        "at": at.isoformat(),
        "composite": dict(summary.composite or {}),
        "profile_requests": len(port.ranges),
        "rows": [_row(one) for one in port.written],
    }


def _row(written: Mapping[str, object]) -> dict[str, object]:
    kept = ("station_id", "p_bike_x1000", "p_dock_x1000", "confidence")
    return {name: written[name] for name in kept}


def records(body: bytes) -> list[dict[str, object]]:
    return [
        cycle_record(body, system_id, at, holidays)
        for at, holidays in CYCLES
        for system_id in serving.SYSTEMS
    ]


if __name__ == "__main__":
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    if not ARTIFACT_V4.exists():
        ARTIFACT_V4.write_bytes(gzip.decompress(frozen_composite()))
    made_records = records(frozen_body())
    text = json.dumps(made_records, ensure_ascii=False, indent=1) + "\n"
    EXPECTED_V4.write_text(text, encoding="utf-8")
    print(f"expected_v4.json: {len(made_records)} 周期（合成器 {ARTIFACT_V4.stat().st_size:,} B）")
