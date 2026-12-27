"""学習の窓の調べの走らせ方と比べ（`analysis/window_study.py`）。

**重く見るのは、止まっても続きから走れること**（Colab は途中で切れうる）。`done.json` は
写し終えた後にだけ書き、落ちた回は記録を残して飛ばし、入力が欠けた回は当てはめない。
当てはめそのものは代役にして、道具の振る舞いだけを見る（当てはめは `test_fit_lightgbm_study.py`）。
"""

import errno
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

import pyarrow.parquet as pq
import pytest

from bikechance_ml.analysis import study_arms, study_notebook
from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.analysis import window_study as study
from bikechance_ml.analysis.study_arms import (
    PLACING_ARM,
    PLACING_FOLD,
    PRODUCTION_FOREST,
    REQUIRED_OUTPUTS,
    Run,
    paths_of,
    required_paths,
    run_of,
)
from bikechance_ml.eval import prediction_table
from bikechance_ml.jobs import measure_fit, memory_trace
from bikechance_ml.models.artifact import to_bytes
from tests.test_model_artifact import ARTIFACT
from tests.test_study_compare import (
    CANDIDATE,
    ROLES,
    SHORT,
    _constant,
    _evaluated,
    _rain,
    _toward_answers,
)

RUN: Run = run_of("F1/A0")
MACHINE = study.Machine(4, 64 * 1024 * 1024, "3.12.0", "Linux x86_64", {"lightgbm": "4.6.0"})


def _inputs(local: Path, run: Run = RUN) -> None:
    """入力の写しの代わり（**中身は読まない**。在るかだけを見る）。"""
    for path in required_paths(run):
        (local / path).parent.mkdir(parents=True, exist_ok=True)
        (local / path).write_bytes(b"")


def _settings(tmp_path: Path, retry: bool = False) -> study.Settings:
    return study.Settings(
        local=tmp_path / "data",
        out=tmp_path / "runs",
        scratch=tmp_path / "scratch",
        threads=4,
        retry_failed=retry,
        interval_s=0.01,
    )


@dataclass
class FakeFit:
    """当てはめの代役。**本物と同じ場所に**、書くはずの物と段ごとの常駐を書く。"""

    exit_code: int = 0
    outputs: Sequence[str] = REQUIRED_OUTPUTS
    seen: list[Mapping[str, str]] = field(default_factory=list)

    def __call__(
        self,
        argv: Sequence[str],
        interval_s: float,
        *,
        env: Mapping[str, str] | None = None,
        output: IO[bytes] | None = None,
    ) -> measure_fit.Watched:
        assert env is not None and output is not None
        self.seen.append(env)
        root = Path(argv[list(argv).index("--report") + 1]).parent
        for name in self.outputs:
            (root / name).write_bytes(name.encode())
        trace = {"phase": "fitted", "at_s": 1.0, "rss_kib": 10, "hwm_kib": 20, "source": "x"}
        Path(env[memory_trace.TRACE_ENV]).write_text(json.dumps(trace) + "\n", encoding="utf-8")
        output.write(b"child says hello\n")
        return measure_fit.Watched(2 * 1024 * 1024, 0, 90.0, self.exit_code, ())


def _refuse_fit(*args: object, **kwargs: object) -> measure_fit.Watched:
    raise AssertionError("当てはめを起こしてはいけない回です")


# ── 1 回を走らせる ────────────────────────────────────────────
def test_a_finished_run_is_copied_and_marked_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**写し終えてから `done.json`。** 中に写した物の SHA-256 と大きさがある。"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit())
    outcome = study.run_one(RUN, settings, MACHINE)
    assert outcome.startswith("済み（1.5 分")
    final = paths_of(settings.out, RUN)
    done = json.loads(final.done.read_text(encoding="utf-8"))
    files = done["files"]
    assert set(files) >= {*REQUIRED_OUTPUTS, "stderr.log", "memory.jsonl", "measure.json"}
    assert (final.root / "report.md").read_bytes() == b"report.md"
    assert final.log.read_bytes() == b"child says hello\n"
    measured = json.loads(final.measure.read_text(encoding="utf-8"))
    assert (measured["exit_code"], measured["threads"]) == (0, 4)


def test_the_child_gets_the_threads_and_the_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**スレッドは 4（Actions と同じ）**、段ごとの常駐は作業場の `memory.jsonl` へ。"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    fake = FakeFit()
    monkeypatch.setattr(measure_fit, "spawn_and_watch", fake)
    study.run_one(RUN, settings, MACHINE)
    (env,) = fake.seen
    assert env["OMP_NUM_THREADS"] == "4"
    assert env[memory_trace.TRACE_ENV].startswith(str(settings.scratch))


def test_a_done_run_is_not_run_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**再開**：`done.json` のある回は起こさない（Colab で「すべて実行」をもう一度押す）。"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit())
    study.run_one(RUN, settings, MACHINE)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", _refuse_fit)
    assert study.run_one(RUN, settings, MACHINE) == "済み（前に）"


def test_a_killed_run_keeps_its_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**落ちた回は記録を残す**（標準エラー・常駐・測った値）。`done.json` は書かない。"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit(exit_code=-9, outputs=()))
    assert study.run_one(RUN, settings, MACHINE) == "落ちた（終了コード -9）"
    final = paths_of(settings.out, RUN)
    assert not final.done.exists()
    failed = json.loads(final.failed.read_text(encoding="utf-8"))
    assert "OOM" in failed["reason"]
    assert final.log.exists() and final.memory.exists() and final.measure.exists()


def test_a_run_without_its_outputs_is_not_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**終了コードが 0 でも、書くはずの物が無ければ済みにしない。**"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit(outputs=("report.md",)))
    assert study.run_one(RUN, settings, MACHINE).startswith("落ちた")
    final = paths_of(settings.out, RUN)
    assert not final.done.exists()
    failed = json.loads(final.failed.read_text(encoding="utf-8"))
    assert "成果物が欠けています: ['predictions.parquet', 'artifact.json.gz']" in failed["reason"]


def test_a_failed_run_waits_for_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**落ちた回は `--retry-failed` まで飛ばす。** 走らせ直すとき、前の記録は脇へ置く。"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit(exit_code=1, outputs=()))
    study.run_one(RUN, settings, MACHINE)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", _refuse_fit)
    assert study.run_one(RUN, settings, MACHINE).startswith("落ちた（前に")
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit())
    assert study.run_one(RUN, _settings(tmp_path, retry=True), MACHINE).startswith("済み")
    final = paths_of(settings.out, RUN)
    assert not final.failed.exists()
    assert len(list(final.root.glob("failed-*.json"))) == 1


def test_an_io_error_while_copying_does_not_stop_the_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**Drive の瞬断で段を止めない。** その回だけ落とし、`failed.json` は書かない（また走る）。"""
    settings = _settings(tmp_path)
    for label in ("F1/A0", "F1/A0s"):
        _inputs(settings.local, run_of(label))
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit())
    broken, real_copy = paths_of(settings.out, RUN).root, study._copy

    def flaky(source: Path, target: Path) -> dict[str, object]:
        if target.parent == broken:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected", str(target))
        return real_copy(source, target)

    monkeypatch.setattr(study, "_copy", flaky)
    paths = ["--local", str(settings.local), "--out", str(settings.out)]
    argv = ["run", "--only", "F1/A0,F1/A0s", *paths, "--scratch", str(settings.scratch)]
    assert study.run([*argv, "--interval-s", "0.01"]) == 1
    printed = capsys.readouterr().out
    assert f"F1/A0\t落ちた（{study.PHASE_KEEP}で入出力の例外" in printed
    assert "F1/A0s\t済み（" in printed
    final = paths_of(settings.out, RUN)
    assert not final.done.exists() and not final.failed.exists()
    (record,) = final.root.glob("failed-*.json")
    found = json.loads(record.read_text(encoding="utf-8"))
    assert found["phase"] == study.PHASE_KEEP and "Transport endpoint" in found["reason"]
    monkeypatch.setattr(study, "_copy", real_copy)
    assert study.run_one(RUN, settings, MACHINE).startswith("済み（")


def test_an_unusable_drive_fails_before_fitting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**書き出し先が使えなければ、当てはめる前に落とす**（当てはめを捨てない）。記録は書けない。"""
    settings = _settings(tmp_path)
    _inputs(settings.local)
    settings.out.write_bytes(b"")
    monkeypatch.setattr(measure_fit, "spawn_and_watch", _refuse_fit)
    outcome = study.run_one(RUN, settings, MACHINE)
    assert outcome == f"落ちた（{study.PHASE_CHECK}で入出力の例外。次に走らせると、また走らせる）"
    assert list(settings.scratch.glob("*")) == []


def test_missing_inputs_fail_without_fitting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**入力が欠けたら当てはめない**（欠けた日は黙って飛ばされ、分割がずれる）。"""
    settings = _settings(tmp_path)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", _refuse_fit)
    assert study.run_one(RUN, settings, MACHINE).startswith("落ちた（入力が")
    failed = json.loads(paths_of(settings.out, RUN).failed.read_text(encoding="utf-8"))
    assert "profiles/date=2026-12-10/profile.parquet" in failed["reason"]


@pytest.mark.parametrize(
    ("status_output", "expected"),
    [
        ("", "abc123"),
        (" M apps/ml/x.py", "abc123（作業中の変更あり）"),
        (None, "abc123（変更の有無は不明）"),
    ],
)
def test_the_code_version_says_when_the_tree_has_changes(
    monkeypatch: pytest.MonkeyPatch, status_output: str | None, expected: str
) -> None:
    """**SHA だけでは中身が言えない**ので、作業中の変更があればそう書く（手元で走らせたとき）。"""
    answers = {"rev-parse": "abc123", "status": status_output}
    monkeypatch.setattr(study, "_git", lambda *argv: answers[argv[0]])
    assert study.code_version() == expected


def test_the_code_version_is_unknown_without_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(study, "_git", lambda *argv: None)
    assert study.code_version() == "不明"


def test_scratch_and_out_must_differ(tmp_path: Path) -> None:
    options = study._arguments(
        ["run", "--stage", "1", "--local", "d", "--out", str(tmp_path), "--scratch", str(tmp_path)]
    )
    with pytest.raises(ValueError, match="別の場所"):
        study.settings_of(options)


# ── env・plan・ノート ─────────────────────────────────────────
def test_env_stops_below_the_ram_floor(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**RAM が 45 GiB に届かなければ 1**（Colab のセルがそこで止まる）。"""
    monkeypatch.setattr(study, "mem_total_kib", lambda: 44 * 1024 * 1024)
    assert study.run(["env"]) == 1
    assert "届きません" in capsys.readouterr().err
    monkeypatch.setattr(study, "mem_total_kib", lambda: 51 * 1024 * 1024)
    assert study.run(["env"]) == 0


def test_the_plan_lists_the_runs_and_the_missing_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _inputs(tmp_path)
    assert study.run(["plan", "--only", "F1/A0", "--local", str(tmp_path)]) == 0
    assert study.run(["plan", "--only", "F1/A0,F1/A5", "--local", str(tmp_path)]) == 1
    shown = capsys.readouterr()
    assert "F1/A5" in shown.out
    assert "欠け：features/date=2026-10-16/part.parquet" in shown.err


def test_the_notebook_is_pinned_and_holds_no_secret(tmp_path: Path) -> None:
    """**SHA は 40 桁で固定**し、ノートに秘密の名前が出ない。"""
    target = tmp_path / "study.ipynb"
    sha = "0123456789abcdef0123456789abcdef01234567"
    argv = ["notebook", "--sha", sha, "--repo", "https://example.invalid/repo.git"]
    assert study.run([*argv, "--drive-dir", "study/261219", "--write", str(target)]) == 0
    document = json.loads(target.read_text(encoding="utf-8"))
    text = "".join("".join(cell["source"]) for cell in document["cells"])
    assert len(document["cells"]) == 6
    assert sha in text and "--stage 1" in text and "/content/drive/MyDrive/study/261219" in text
    for secret in ("SUPABASE", "SERVICE_ROLE", "ODPT", "TOKEN", "SECRET"):
        assert secret not in text.upper()
    with pytest.raises(study_notebook.NotebookError):
        study_notebook.notebook("abc123", "https://example.invalid/repo.git", "x", "1")


def test_the_notebook_keeps_the_locked_versions_and_reuses_a_good_copy() -> None:
    """**uv.lock を書き換えない**（`--frozen`）。**手元の写しが目録と合えば、写し直さない。**"""
    text = study_notebook.to_text(
        study_notebook.notebook("e" * 40, "https://example.invalid/r.git", "x", "1")
    )
    assert text.count("uv run --frozen python -m") == 5
    assert "uv run python" not in text
    install = study_notebook._install_cell()
    assert install.rstrip().endswith("{ git status --short; exit 1; }"), "手を入れた clone で止める"
    assert 'test -z "$(git status --porcelain)"' in install
    data = study_notebook._data_cell()
    assert data.index("manifest.json ] &&") < data.index("cp -r") < data.rindex("mirror verify")


def test_the_notebook_can_run_chosen_runs() -> None:
    sha = "f" * 40
    document = study_notebook.notebook(sha, "https://example.invalid/r.git", "x", "F3/A0,F3/A0s")
    text = study_notebook.to_text(document)
    assert "--only F3/A0,F3/A0s" in text


# ── 比べ（入り口から）────────────────────────────────────────
def _facts(passes: bool = True) -> dict[str, object]:
    rows = len(_evaluated(SHORT))
    summary = {
        "ece": {"passes": passes, "horizon_max": 0.012, "dow_type_max": 0.008},
        "served": {"whole": {"horizon": {"improvement": 0.1, "forest_share": 0.5}}},
        "horizons": {"passed": 7, "judgeable": 10, "total": 10},
        "cells": {"passed": 30, "judgeable": 50, "total": 60},
    }
    return {
        "n_fit": 1000,
        "n_eval": rows,
        "candidates": {"70:0.15": summary},
        "thinning": None,
        "software": {"python": "3.12.0"},
    }


def _write_run(runs: Path, label: str, share: float) -> None:
    """予測の表と記録を、本物と同じ場所に置く（`done.json` は最後）。"""
    evaluated = _evaluated(SHORT)
    candidate, b3 = _toward_answers(SHORT, share), _constant(SHORT, 0.5)
    probability = {t: {"B3": b3[t], CANDIDATE: candidate[t]} for t in ("bike", "dock")}
    table = prediction_table.build(evaluated, _rain(len(evaluated)), probability, ROLES, _facts())
    paths = paths_of(runs, run_of(label))
    paths.root.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, paths.predictions, compression="zstd")
    paths.measure.write_text(json.dumps({"seconds": 60.0, "peak_kib": 1048576}), encoding="utf-8")
    paths.done.write_text("{}", encoding="utf-8")


def test_compare_from_the_entry(tmp_path: Path) -> None:
    """**入り口から**：A1 はどの折りでもはっきり良く、A5 は A0 と同じ。A0s は少しだけ違う。

    段 1 だけなので、**形は「未定」**（薄める腕を待つ）。
    """
    runs = tmp_path / "runs"
    for fold in ("F1", "F2"):
        _write_run(runs, f"{fold}/A0", 0.2)
        _write_run(runs, f"{fold}/A0s", 0.2001)
        _write_run(runs, f"{fold}/A5", 0.2)
        _write_run(runs, f"{fold}/A1", 0.4)
    out = tmp_path / "summary"
    assert study.run(["compare", "--runs", str(runs), "--out", str(out)]) == 0
    found = json.loads((out / study.SUMMARY_JSON).read_text(encoding="utf-8"))
    assert found["verdicts"]["A1"]["outcome"] == compare.PASS
    assert found["verdicts"]["A5"]["outcome"] == compare.FAIL
    assert found["form"]["form"] == compare.FORM_PENDING
    text = (out / study.SUMMARY_MARKDOWN).read_text(encoding="utf-8")
    assert (
        "**形**：**未定**（—）。段 2 の判定を待つ（T19u まだ・T19e まだ・T38u まだ・T38e まだ）"
        in text
    )
    assert "日を増やすと良くなる（満たす腕：A1）" in text
    assert "## 9. 折りごとの切り口" in text


def test_compare_refuses_misaligned_arms(tmp_path: Path) -> None:
    """**検証の行が違う腕があれば、比べずに止める。**"""
    runs = tmp_path / "runs"
    _write_run(runs, "F1/A0", 0.2)
    _write_run(runs, "F1/A5", 0.2)
    other = paths_of(runs, run_of("F1/A5")).predictions
    table = pq.read_table(other)
    pq.write_table(table.slice(1), other)
    with pytest.raises(compare.MisalignedArmsError):
        study.run(["compare", "--runs", str(runs), "--out", str(tmp_path / "s")])


# ── 段 F・G（§5.6）─────────────────────────────────────────────
def test_stage_fg_can_be_split_into_two_sessions(capsys: pytest.CaptureFixture[str]) -> None:
    """**`--stage FG --fold F1`** は F1 の 10 回だけ（確かめの A0e を含む）。"""
    options = study._arguments(["plan", "--stage", "FG", "--fold", "F1", "--local", "d"])
    chosen = study.selected(options)
    assert [one.label for one in chosen][:2] == ["F1/A0e", "F1/FL"]
    assert {one.fold.name for one in chosen} == {"F1"} and len(chosen) == 10
    whole = study.selected(study._arguments(["plan", "--stage", "FG", "--local", "d"]))
    assert len(whole) == 19


def test_a_fold_needs_a_stage(capsys: pytest.CaptureFixture[str]) -> None:
    """**`--fold` は `--stage` と一緒に**（`--only` は回をじかに並べる）。"""
    with pytest.raises(SystemExit):
        study._arguments(["plan", "--only", "F1/A0", "--fold", "F1", "--local", "d"])
    assert "--fold は --stage と一緒に" in capsys.readouterr().err


def test_the_labels_keep_their_order_once() -> None:
    assert study.labels_of(" P/G1, P/FLG ,,P/G1") == ("P/G1", "P/FLG")


def _write_artifact(runs: Path, label: str, artifact: bytes) -> None:
    paths_of(runs, run_of(label)).artifact.write_bytes(artifact)


def test_the_rerun_is_checked_from_the_entry(tmp_path: Path) -> None:
    """**A0e と段 1 の A0 の森と確率を突き合わせ**、比べの頭に出す（§5.6）。"""
    runs = tmp_path / "runs"
    same = to_bytes(ARTIFACT)
    for label in ("F1/A0", "F1/A0s", "F1/A0e"):
        _write_run(runs, label, 0.2 if label != "F1/A0s" else 0.2001)
        _write_artifact(runs, label, same)
    check = study.load_rerun(runs)
    assert check is not None and check.identical
    out = tmp_path / "summary"
    assert study.run(["compare", "--runs", str(runs), "--out", str(out)]) == 0
    found = json.loads((out / study.SUMMARY_JSON).read_text(encoding="utf-8"))
    assert found["rerun"]["identical"] is True
    _write_run(runs, "F1/A0e", 0.21)
    moved = study.load_rerun(runs)
    assert moved is not None and moved.probability_gap > 0 and not moved.identical


def test_no_rerun_without_both_runs(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _write_run(runs, "F1/A0", 0.2)
    assert study.load_rerun(runs) is None


# ── 写した成果物の確かめ ──────────────────────────────────────
PLACED: Run = run_of(f"{PLACING_FOLD}/{PLACING_ARM}")
#: 置く回が書くファイル（森・予測・報告書に、門の表・カード・登録の本文。E3）
PLACED_OUTPUTS: tuple[str, ...] = (
    *REQUIRED_OUTPUTS,
    "gates.json.gz",
    "card.md",
    "registration.json",
)


def test_verify_reads_the_copies_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**Drive に写したファイルを読み直し、`done.json` の SHA-256 と照らす。** 置く回は門の表・
    カード・登録の本文も要る（無ければ落ちた回）。
    """
    settings = _settings(tmp_path)
    _inputs(settings.local, PLACED)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit(outputs=PLACED_OUTPUTS))
    assert study.run_one(PLACED, settings, MACHINE).startswith("済み")
    argv = ["verify", "--runs", str(settings.out), "--only", PLACED.label]
    assert study.run(argv) == 0
    shown = capsys.readouterr().out
    assert f"{PLACED.label}\tgates.json.gz\t" in shown and "\t一致" in shown
    assert f"{PLACED.label}\tregistration.json\t" in shown
    (paths_of(settings.out, PLACED).root / "registration.json").write_bytes(b"changed")
    assert study.run(argv) == 1
    assert "registration.json" in capsys.readouterr().out.split("**違う**")[0].splitlines()[-1]


def test_verify_fails_without_the_gates_or_a_finished_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    _inputs(settings.local, PLACED)
    monkeypatch.setattr(measure_fit, "spawn_and_watch", FakeFit())
    assert study.run_one(PLACED, settings, MACHINE).startswith("落ちた（終了コード 0")
    failed = json.loads(paths_of(settings.out, PLACED).failed.read_text(encoding="utf-8"))
    assert "gates.json.gz" in failed["reason"] and "registration.json" in failed["reason"]
    assert study.run(["verify", "--runs", str(settings.out), "--only", PLACED.label]) == 1


def test_a_placing_run_needs_the_forest_in_service_in_the_copy(tmp_path: Path) -> None:
    """**写しに、いまの森の成果物が無ければ走らせない**（同じ検証の行で測れない。D-51）。"""
    settings = _settings(tmp_path)
    _inputs(settings.local, PLACED)
    (settings.local / f"models/lightgbm/{PRODUCTION_FOREST}.json.gz").unlink()
    assert "models/lightgbm" in "".join(study_arms.missing_inputs(PLACED, settings.local))


# ── ノート（段 F・G と置く回）───────────────────────────────
SHA = "a" * 40
REPO = "https://example.invalid/r.git"


def test_a_stage_notebook_can_be_for_one_fold() -> None:
    text = study_notebook.to_text(study_notebook.notebook(SHA, REPO, "x", "FG", "F2"))
    assert "--stage FG --fold F2" in text
    assert "window-study-stage-FG-F2" in text
    with pytest.raises(study_notebook.NotebookError, match="段の名前"):
        study_notebook.notebook(SHA, REPO, "x", "F1/A0", "F1")


def test_the_placing_notebook_fits_the_placing_runs_and_hashes_the_copies(tmp_path: Path) -> None:
    """**4 のセルで置く回を当てはめ、5 のセルで書いたファイルの SHA-256 を出す**（付録 B）。"""
    target = tmp_path / "placing.ipynb"
    argv = ["placing-notebook", "--sha", SHA, "--repo", REPO, "--drive-dir", "study/261219"]
    assert study.run([*argv, "--only", "P/G4-,P/FLG-", "--write", str(target)]) == 0
    document = json.loads(target.read_text(encoding="utf-8"))
    cells = ["".join(cell["source"]) for cell in document["cells"]]
    assert len(cells) == 6
    assert "--only P/G4-,P/FLG-" in cells[4] and '--out "$DRIVE/placing"' in cells[4]
    assert 'verify --runs "$DRIVE/placing" --only P/G4-,P/FLG-' in cells[5]
    assert "placing/P/G4-/report.md" in cells[5]
    assert "置く森：**P/G4-**" in cells[0] and "P/FLG-" in cells[0]
    assert PRODUCTION_FOREST in cells[0] and "登録の本文" in cells[0]
    text = "".join(cells).upper()
    for secret in ("SUPABASE", "SERVICE_ROLE", "ODPT", "TOKEN", "SECRET", "--UPLOAD", "--REGISTER"):
        assert secret not in text


@pytest.mark.parametrize(
    "labels", [(), ("F1/G1",), ("P/G4-", "F1/G1"), ("P/G1",), ("P/FLG-", "P/G4-")]
)
def test_the_placing_notebook_takes_only_placing_runs(labels: tuple[str, ...]) -> None:
    """**置く窓の回だけ、最初は置く森**（登録の本文を書くのはそれだけ）。"""
    runs = tuple(run_of(label) for label in labels)
    with pytest.raises(study_notebook.NotebookError):
        study_notebook.placing_notebook(SHA, REPO, "x", runs)


# ── 機械 ──────────────────────────────────────────────────────
def test_the_cpu_model_is_read_from_cpuinfo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**G3 の時間は同じ CPU の回どうしで比べる**ので、CPU の名前を残す（Linux は cpuinfo）。"""
    info = tmp_path / "cpuinfo"
    info.write_text(
        "processor\t: 0\nmodel name\t: Intel(R) Xeon(R) CPU @ 2.20GHz\n", encoding="utf-8"
    )
    monkeypatch.setattr(study, "CPUINFO", info)
    assert study.cpu_model() == "Intel(R) Xeon(R) CPU @ 2.20GHz"
    assert study.machine_of().cpu_model == "Intel(R) Xeon(R) CPU @ 2.20GHz"
    monkeypatch.setattr(study, "CPUINFO", tmp_path / "missing")
    assert isinstance(study.cpu_model(), str)
