"""置いた森を当てはめずに測り直し、登録簿と照らす（`fit_lightgbm --score-only`。E3）。

**守りたいのは 2 つ**：

  * Colab で当てはめて登録した森を、Actions が同じ検証の日で測り直すと、**Brier と門の表が
    登録簿と同じになる**（計画 `docs/261219_PLAN_memory.md` §18.1）。そこで本物の当てはめ（v5、
    本物の LightGBM）で森・門の表・登録の本文を書き、写しに置いた森を `--score-only` で測り直して
    照らす。**測り直しが読むのは B3 の 7 日・パージ・検証日だけ**（学習の窓より短い）
  * **照らさずに通らない**：照らさなかった森には訳を付け、照らすはずの森（`--verify`）を
    照らせなければ終了コード 1。検証日を取り違えると、どの森も照らさずに終わる——それを
    「照らした 0 件・食い違い 0 件」の緑にしない
"""

import gzip
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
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

#: 読めない門の表（gzip でない・壊れた deflate・途中で切れた・JSON が対応表でない・欄の型が違う）。
UNREADABLE_TABLES: Final[dict[str, bytes]] = {
    "gzip でない": b"not gzip",
    "壊れた deflate": b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff\xff\xff\xff\xff",
    "途中で切れた": gzip.compress(b'{"kind": "x"}')[:15],
    "対応表でない": gzip.compress(b"[]"),
    "欄の型が違う": gzip.compress(
        json.dumps({"kind": gate_tables.KIND, "format_version": None}).encode()
    ),
}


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


def _argv(one: Placed) -> list[str]:
    return [*SCORE_ARGV, "--local", str(one.root), "--compare-forests", one.version]


@pytest.fixture(scope="module")
def scored(placed: Placed) -> fit.Scored:
    """**1 度だけ測り直す**（照らし方を変える試験は、同じ測り直しを使い回す）。"""
    return fit.make_scored(None, fit.request_of(fit._arguments(_argv(placed))))


def _examined(
    scored: fit.Scored,
    version: str,
    recorded: forest_scores.Recorded | None,
    verify: str | None = None,
) -> forest_scores.Examined:
    tables = fit.compared_tables(scored)
    return forest_scores.examine_all(tables, {version: recorded}, scored.outcome, verify)


def _moved(one: Placed) -> forest_scores.Recorded:
    """**検証日だけ違う**門の表を置いた登録（いまの森を後の日で測るときと同じ形）。"""
    table = gate_tables.from_bytes(one.recorded.gates_body or b"")
    moved = gate_tables.to_bytes(replace(table, evaluate_days=("2026-12-05",)))
    return replace(one.recorded, gates_body=moved)


def test_a_placed_forest_scores_the_same_as_when_it_was_fit(
    placed: Placed, scored: fit.Scored
) -> None:
    """**読む日が短くても同じ数字**：行の数・B3 の日・Brier（6 桁）・門の表（中身と配る形）。"""
    examined = _examined(scored, placed.version, placed.recorded, placed.version)
    assert examined.skipped == ()
    assert {one.item for one in examined.checks} >= {
        "検証の行の数",
        "B3 を当てはめた日",
        "門の表の SHA-256",
        "LightGBM に回すセル",
        "門の表の中身（8 桁）",
    }
    assert any(one.item.endswith(" の 森") for one in examined.checks), "森の Brier を照らす"
    assert examined.wrong == ()
    assert not examined.failed


def test_a_changed_brier_is_a_mismatch(placed: Placed, scored: fit.Scored) -> None:
    """**登録簿の数字が 1 つでも違えば、その行が違う**（6 桁で照らす）。"""
    rows = as_dict(placed.recorded.metrics["brier_weighted"], "brier_weighted")
    key = sorted(rows)[0]
    row = as_dict(rows[key], key)
    changed = {**rows, key: {**row, "lgbm": float(str(row["lgbm"])) + 2e-6}}
    metrics = {**placed.recorded.metrics, "brier_weighted": changed}
    examined = _examined(scored, placed.version, replace(placed.recorded, metrics=metrics))
    assert [one.item for one in examined.wrong] == [f"{key} の 森"]
    assert examined.failed


def test_another_gate_table_is_a_mismatch(placed: Placed, scored: fit.Scored) -> None:
    """**置いた表が登録簿の SHA-256 と違えば違う**（別の表を置いた・書き換えた）。"""
    table = gate_tables.from_bytes(placed.recorded.gates_body or b"")
    cells = tuple(replace(one, n=one.n + 1) for one in table.cells)
    other = gate_tables.to_bytes(replace(table, cells=cells))
    examined = _examined(scored, placed.version, replace(placed.recorded, gates_body=other))
    wrong = {one.item for one in examined.wrong}
    assert wrong == {"門の表の SHA-256", "門の表の中身（8 桁）"}, "配る形は同じ（数だけ変えた）"


def test_a_forest_measured_on_other_days_is_only_compared(
    placed: Placed, scored: fit.Scored
) -> None:
    """**検証日が登録簿の表と違う森は照らさない**（いまの森を同じ行で測るだけ。D-51）。"""
    examined = _examined(scored, placed.version, _moved(placed))
    assert examined.checks == ()
    assert examined.skipped == (forest_scores.Skipped(placed.version, forest_scores.OTHER_DAYS),)
    assert not examined.failed, "照らすはずの森が無い回は、比べるだけで通る（森どうしの比べ）"


@pytest.mark.parametrize(
    ("recorded", "reason"),
    [
        pytest.param(None, forest_scores.NOT_REGISTERED, id="登録簿に無い"),
        pytest.param(forest_scores.Recorded({}, None), forest_scores.NO_TABLE, id="門の表が無い"),
        pytest.param(
            forest_scores.Recorded({}, UNREADABLE_TABLES["壊れた deflate"]),
            forest_scores.NO_TABLE,
            id="門の表が読めない",
        ),
    ],
)
def test_each_skipped_forest_says_why(
    placed: Placed, scored: fit.Scored, recorded: forest_scores.Recorded | None, reason: str
) -> None:
    """**照らさなかった森には訳を付ける**（「検証日が違う」と書いて別の訳を隠さない）。"""
    examined = _examined(scored, placed.version, recorded)
    assert examined.skipped == (forest_scores.Skipped(placed.version, reason),)


@pytest.mark.parametrize("body", list(UNREADABLE_TABLES.values()), ids=list(UNREADABLE_TABLES))
def test_an_unreadable_gate_table_is_a_reason_not_a_traceback(body: bytes) -> None:
    """**読めない表は「無い・読めない」**（zlib の失敗・形の違いでも、例外で落ちない）。"""
    assert forest_scores.read_table(body) is None


def test_a_verified_forest_that_is_not_checked_fails(placed: Placed, scored: fit.Scored) -> None:
    """**照らすはずの森を照らせなければ失敗**（検証日の取り違え。照らした 0 件を一致としない）。"""
    examined = _examined(scored, placed.version, _moved(placed), verify=placed.version)
    assert examined.missed and examined.failed
    lines = forest_scores._check_lines(examined)
    assert f"**照らすはずの森 {placed.version} を照らせなかった**（`--verify`）" in lines
    assert f"- 照らさない：{placed.version}（{forest_scores.OTHER_DAYS}）" in lines


@dataclass
class FakeRecords:
    """登録簿の代役（版ごとの `metrics` と置いた門の表）。**引いた版を残す。**"""

    recorded: Mapping[str, forest_scores.Recorded]
    asked: list[str] = field(default_factory=list)

    def model_metrics(self, model_version: str) -> dict[str, object] | None:
        self.asked.append(model_version)
        found = self.recorded.get(model_version)
        return None if found is None else dict(found.metrics)

    def download(self, bucket: str, path: str) -> bytes | None:
        assert bucket == registry.MODEL_BUCKET
        bodies = [
            one.gates_body
            for version, one in self.recorded.items()
            if gate_tables.gates_path(version) == path
        ]
        return bodies[0] if bodies else None


@pytest.mark.parametrize(
    ("moved", "code"),
    [pytest.param(False, 0, id="照らせた"), pytest.param(True, 1, id="検証日の取り違え")],
)
def test_the_exit_code_follows_the_verified_forest(
    placed: Placed,
    scored: fit.Scored,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    moved: bool,
    code: int,
) -> None:
    """**登録簿を読む回の終了コードは、照らすはずの森で決まる**（Actions の確かめ。E3）。"""
    recorded = _moved(placed) if moved else placed.recorded
    request = fit.request_of(fit._arguments([*_argv(placed), "--report", str(tmp_path / "r.md")]))
    records = FakeRecords({placed.version: recorded})
    assert fit.report_scores(records, replace(request, verify=placed.version), scored) == code
    assert records.asked == [placed.version]
    assert ("照らすはずの森" in capsys.readouterr().out) == moved


def test_a_local_run_measures_and_writes_the_report(
    placed: Placed, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """**手元の回は登録簿を読まない**（秘密なし）。測った表と雨の切り口を書き、0 で終わる。"""
    report = tmp_path / "score.md"
    assert fit.run([*_argv(placed), "--report", str(report)]) == 0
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
    skipped = (forest_scores.Skipped("lgbm-v1-old", forest_scores.OTHER_DAYS),)
    lines = forest_scores._check_lines(forest_scores.Examined(checks, skipped))
    assert "**1 件の食い違い**" in lines
    assert "| v | b | 1 | 2 | **違う** |" in lines
    assert f"- 照らさない：lgbm-v1-old（{forest_scores.OTHER_DAYS}）" in lines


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


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        pytest.param(
            [*SCORE_ARGV[:-1], "--verify", "lgbm-v1-x"],
            "--score-only と一緒に使います",
            id="測り直す回でない",
        ),
        pytest.param(
            [*SCORE_ARGV, "--compare-forests", "lgbm-v1-x", "--verify", "lgbm-v1-y"],
            "--compare-forests の中から",
            id="比べる森でない",
        ),
        pytest.param(
            [*SCORE_ARGV, "--compare-forests", "lgbm-v1-x", "--verify", "lgbm-v1-x"],
            "--local の回は登録簿を読まない",
            id="手元の回",
        ),
    ],
)
def test_verify_is_refused_where_it_cannot_check(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """**照らせない所では `--verify` を断る**（測り直す回で、比べる森の 1 つを、登録簿と）。"""
    assert fit.run([*argv, "--local", "/tmp/x"]) == 2
    error = capsys.readouterr().err
    assert "指定が違います" in error and message in error
