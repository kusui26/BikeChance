"""置いた森を当てはめずに測り直し、登録簿と照らす（`fit_lightgbm --score-only`。E3）。

**守りたいのは 1 つ**：Colab で当てはめて登録した森を、Actions が同じ検証の日で測り直すと、
**Brier と門の表が登録簿と同じになる**（計画 `docs/261219_PLAN_memory.md` §18.1）。そこで本物の
当てはめ（v5、本物の LightGBM）で森・門の表・登録の本文を書き、写しに置いた森を `--score-only`
で測り直して照らす。**測り直しが読むのは B3 の 7 日・パージ・検証日だけ**（学習の窓より短い）。
"""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import pytest

from bikechance_ml.jobs import fit_lightgbm as fit
from bikechance_ml.jobs import forest_scores
from bikechance_ml.json_shape import as_dict
from bikechance_ml.models import gates as gate_tables
from bikechance_ml.models import registration, registry
from tests.test_v5_paths import DAYS, _local_v5

#: 測り直しの窓（**学習は B3 の 7 日だけ**。置いたときは 13 日で当てはめた）。
SCORE_ARGV: Final[tuple[str, ...]] = (
    "--to",
    DAYS[-1].isoformat(),
    "--train-days",
    "7",
    "--eval-days",
    "1",
    "--purge-days",
    "1",
    "--no-profile",
    "--score-only",
)


@dataclass(frozen=True)
class Placed:
    """当てはめて写しに置いた森（Colab の置く回と、手元の Mac の登録の代わり）。"""

    root: Path
    version: str
    recorded: forest_scores.Recorded


@pytest.fixture(scope="module")
def placed(tmp_path_factory: pytest.TempPathFactory) -> Placed:
    """**v5 の森を 1 度だけ当てはめ**、書いた成果物を写しの森の場所に置く。"""
    tmp_path = tmp_path_factory.mktemp("placed")
    root = _local_v5(tmp_path / "data")
    out = tmp_path / "placing"
    names = ("--out", "--gates", "--card", "--registration")
    files = (
        registration.ARTIFACT_FILE,
        registration.GATES_FILE,
        registration.CARD_FILE,
        registration.REGISTRATION_FILE,
    )
    written = [
        item for flag, name in zip(names, files, strict=True) for item in (flag, str(out / name))
    ]
    window = ["--from", DAYS[0].isoformat(), "--to", DAYS[-1].isoformat(), "--local", str(root)]
    chosen = ["--no-profile", "--feature-set", "v5", "--candidates", "3:0.3"]
    assert fit.run([*window, *chosen, *written]) == 0
    envelope = registration.from_json((out / registration.REGISTRATION_FILE).read_text("utf-8"))
    target = root / registry.local_artifact(envelope.model_version)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((out / registration.ARTIFACT_FILE).read_bytes())
    metrics = as_dict(envelope.body["metrics"], "metrics")
    gates_body = (out / registration.GATES_FILE).read_bytes()
    return Placed(root, envelope.model_version, forest_scores.Recorded(metrics, gates_body))


def _scored(one: Placed, *extra: str) -> fit.Scored:
    argv = [*SCORE_ARGV, "--local", str(one.root), "--compare-forests", one.version, *extra]
    return fit.make_scored(None, fit.request_of(fit._arguments(argv)))


def _checks(
    one: Placed, recorded: forest_scores.Recorded
) -> tuple[tuple[forest_scores.Check, ...], tuple[str, ...]]:
    scored = _scored(one)
    return fit.score_checks(fit.compared_tables(scored), {one.version: recorded}, scored.outcome)


def test_a_placed_forest_scores_the_same_as_when_it_was_fit(placed: Placed) -> None:
    """**読む日が短くても同じ数字**：行の数・B3 の日・Brier（6 桁）・門の表（中身と配る形）。"""
    checks, skipped = _checks(placed, placed.recorded)
    assert skipped == ()
    assert {one.item for one in checks} >= {
        "検証の行の数",
        "B3 を当てはめた日",
        "門の表の SHA-256",
        "LightGBM に回すセル",
        "門の表の中身（8 桁）",
    }
    assert any(one.item.endswith(" の 森") for one in checks), "森の Brier を照らす"
    assert [one for one in checks if not one.matches] == []


def test_a_changed_brier_is_a_mismatch(placed: Placed) -> None:
    """**登録簿の数字が 1 つでも違えば、その行が違う**（6 桁で照らす）。"""
    rows = as_dict(placed.recorded.metrics["brier_weighted"], "brier_weighted")
    key = sorted(rows)[0]
    row = as_dict(rows[key], key)
    changed = {**rows, key: {**row, "lgbm": float(str(row["lgbm"])) + 2e-6}}
    metrics = {**placed.recorded.metrics, "brier_weighted": changed}
    checks, _ = _checks(placed, replace(placed.recorded, metrics=metrics))
    assert [one.item for one in checks if not one.matches] == [f"{key} の 森"]


def test_another_gate_table_is_a_mismatch(placed: Placed) -> None:
    """**置いた表が登録簿の SHA-256 と違えば違う**（別の表を置いた・書き換えた）。"""
    table = gate_tables.from_bytes(placed.recorded.gates_body or b"")
    cells = tuple(replace(one, n=one.n + 1) for one in table.cells)
    other = gate_tables.to_bytes(replace(table, cells=cells))
    checks, _ = _checks(placed, replace(placed.recorded, gates_body=other))
    wrong = {one.item for one in checks if not one.matches}
    assert wrong == {"門の表の SHA-256", "門の表の中身（8 桁）"}, "配る形は同じ（数だけ変えた）"


def test_a_forest_measured_on_other_days_is_only_compared(placed: Placed) -> None:
    """**検証日が登録簿の表と違う森は照らさない**（いまの森を同じ行で測るだけ。D-51）。"""
    table = gate_tables.from_bytes(placed.recorded.gates_body or b"")
    moved = gate_tables.to_bytes(replace(table, evaluate_days=("2026-12-05",)))
    checks, skipped = _checks(placed, replace(placed.recorded, gates_body=moved))
    assert (checks, skipped) == ((), (placed.version,))


def test_a_local_run_measures_and_writes_the_report(
    placed: Placed, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """**手元の回は登録簿を読まない**（秘密なし）。測った表と雨の切り口を書き、0 で終わる。"""
    report = tmp_path / "score.md"
    argv = [*SCORE_ARGV, "--local", str(placed.root), "--compare-forests", placed.version]
    assert fit.run([*argv, "--report", str(report)]) == 0
    text = report.read_text(encoding="utf-8")
    assert "**当てはめていない。**" in text and f"森 {placed.version}" in text
    assert "照らした森は無い" in text and "## 13. 雨と到着の時間帯" in text
    assert "照らした 0 件・食い違い 0 件" in capsys.readouterr().out


def test_the_report_names_each_mismatch() -> None:
    """**1 つでも違えば、数と行を出す**（人が報告書だけで決められるように）。"""
    checks = (
        forest_scores.Check("v", "a", "1", "1"),
        forest_scores.Check("v", "b", "1", "2"),
    )
    lines = forest_scores._check_lines(checks, ("lgbm-v1-old",))
    assert "**1 件の食い違い**" in lines
    assert "| v | b | 1 | 2 | **違う** |" in lines
    assert any("lgbm-v1-old" in one for one in lines)


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param([], id="比べる森が無い"),
        pytest.param(["--compare-forests", "lgbm-v1-x", "--out", "a.json.gz"], id="森を書く"),
        pytest.param(["--compare-forests", "lgbm-v1-x", "--registration", "r"], id="封筒"),
        pytest.param(["--compare-forests", "lgbm-v1-x", "--upload"], id="置く"),
        pytest.param(["--compare-forests", "lgbm-v1-x", "--seed", "7"], id="作りを変える"),
        pytest.param(["--compare-forests", "lgbm-v1-x", "--predictions", "p"], id="予測を書く"),
    ],
)
def test_score_only_refuses_anything_but_measuring(
    extra: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """**測るだけ**：比べる森が要り、森を書く・置く・作りを変える指定は当てはめる前に断る。"""
    assert fit.run([*SCORE_ARGV, "--local", "/tmp/x", *extra]) == 2
    assert "指定が違います" in capsys.readouterr().err
