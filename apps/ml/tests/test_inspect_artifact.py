"""点検の道具（`scripts/inspect-artifact.py`）の、配れる特徴量の版の判定（E5、開発プランの D-54）。

**月曜の当てはめ直しは、この点検が不合格なら止まる**（`jobs/weekly_refit.py` の `inspect`）。
合成器の点検は候補の登録の後に走るので、配れる版を不合格にすると、登録だけが残って試し打ちに
進まない。
登録簿が配る版（`models/registry.py`）と、同じ決まりで合否が出ることを見る。

道具は `apps/ml` の外に在り、`weekly_refit` は別のプロセスで動かす。ここでも同じ形で動かす。
"""

import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Final

import pytest

from bikechance_ml.jobs.weekly_refit import INSPECT_SCRIPT
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models import composite, matrix
from tests import composite_fixture
from tests.test_model_artifact import ARTIFACT as FOREST_V4
from tests.test_v5_paths import FOREST_V5

ML_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
SCRIPT: Final[Path] = ML_ROOT.parents[1] / INSPECT_SCRIPT

#: 手元のファイルを開くだけなので、**どこにもつながない**（設定の欄が在ることだけを求められる）。
#: 読むコードは、この試験と同じ作業場所のもの（仮想環境がほかの作業場所のものでも）。
SETTINGS: Final[dict[str, str]] = {
    "SUPABASE_URL": "https://storage.invalid",
    "SUPABASE_SECRET_KEY": "unused",
    "PYTHONPATH": str(ML_ROOT),
}


def _measuring(name: str) -> lightgbm_artifact.LightGbmArtifact:
    """測るだけの版（列の並びは版のとおり）の森。"""
    return replace(FOREST_V5, feature_set=name, columns=matrix.columns_for(name))


#: 森と、点検に合格するか。
FORESTS: Final[tuple[tuple[lightgbm_artifact.LightGbmArtifact, bool], ...]] = (
    (FOREST_V4, True),
    (FOREST_V5, True),
    (_measuring("v5-fl"), False),
    (_measuring("v5-lg"), False),
)
NAMES: Final[tuple[str, ...]] = tuple(forest.feature_set for forest, _ in FORESTS)


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *arguments],
        cwd=ML_ROOT,
        env=SETTINGS,
        capture_output=True,
        text=True,
        check=False,
    )


def _gates_of(forest: lightgbm_artifact.LightGbmArtifact) -> bytes:
    return composite_fixture.gates_body(lightgbm_artifact.to_bytes(forest), forest.model_version)


@pytest.mark.parametrize(("forest", "passes"), FORESTS, ids=NAMES)
def test_a_composite_passes_when_its_forest_can_be_served(
    forest: lightgbm_artifact.LightGbmArtifact, passes: bool, tmp_path: Path
) -> None:
    """**v4 と v5 の森の合成器は合格**、測るだけの版は不合格（合否は終了コードで伝わる）。"""
    parts = composite_fixture.parts(
        lightgbm=lightgbm_artifact.to_bytes(forest), gates=_gates_of(forest)
    )
    made = composite.assemble(
        parts, model_version="composite-v1-inspected", created_at=composite_fixture.CREATED_AT
    )
    file = tmp_path / "composite.json.gz"
    file.write_bytes(composite.to_bytes(made))
    _expect(_run("--file", str(file)), forest.feature_set, passes)


@pytest.mark.parametrize(("forest", "passes"), FORESTS, ids=NAMES)
def test_a_forest_passes_when_it_can_be_served(
    forest: lightgbm_artifact.LightGbmArtifact, passes: bool, tmp_path: Path
) -> None:
    """森だけの点検（置いた後に手で見る）も同じ決まり。"""
    file, gates = tmp_path / "forest.json.gz", tmp_path / "gates.json.gz"
    file.write_bytes(lightgbm_artifact.to_bytes(forest))
    gates.write_bytes(_gates_of(forest))
    _expect(_run("--file", str(file), "--gates", str(gates)), forest.feature_set, passes)


def _expect(done: subprocess.CompletedProcess[str], feature_set: str, passes: bool) -> None:
    assert done.returncode == (0 if passes else 1), done.stdout + done.stderr
    verdict = done.stdout.strip().splitlines()[-1]
    assert verdict.startswith("**合格**" if passes else "**不合格**")
    assert feature_set in verdict
