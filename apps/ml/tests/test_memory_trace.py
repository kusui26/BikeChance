"""段ごとの常駐の記録（`jobs/memory_trace.py`）を留める。

**計器の読み違いは、値の間違いより気づきにくい**（W5 プラン §12 の 168）。ここでは
**入れなければ何もしないこと**（置く回を変えない）と、**欄を取り違えないこと**を見る。
"""

import json
from pathlib import Path

import pytest

from bikechance_ml.jobs import memory_trace

#: `/proc/self/status` の抜粋（実物と同じ字間）
STATUS = "Name:\tpython3\nVmHWM:\t 2097152 kB\nVmRSS:\t 1048576 kB\n"


def test_nothing_happens_without_the_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**入れなければ何もしない。** 置く回・週次の当てはめは、ファイルも 1 行も足さない。"""
    monkeypatch.delenv(memory_trace.TRACE_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    memory_trace.mark("window")
    assert list(tmp_path.iterdir()) == []
    assert capsys.readouterr().err == ""


def test_each_phase_adds_one_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**1 段 1 行を足していく**（落ちても、そこまでの行は残る）。"""
    where = tmp_path / "memory.jsonl"
    monkeypatch.setenv(memory_trace.TRACE_ENV, str(where))
    monkeypatch.setattr(memory_trace, "read_status", lambda: STATUS)
    memory_trace.mark("window")
    memory_trace.mark("samples")
    lines = memory_trace.read_trace(where)
    assert [one["phase"] for one in lines] == ["window", "samples"]
    assert lines[0]["rss_kib"] == 1_048_576
    assert lines[0]["hwm_kib"] == 2_097_152
    assert lines[0]["source"] == "proc"
    assert float(str(lines[1]["at_s"])) >= float(str(lines[0]["at_s"]))


def test_the_fields_are_not_confused() -> None:
    """**`VmRSS` と `VmHWM` を取り違えない。** 前方一致でも拾わない。"""
    assert memory_trace.field_kib(STATUS, "VmRSS") == 1_048_576
    assert memory_trace.field_kib(STATUS, "VmHWM") == 2_097_152
    assert memory_trace.field_kib("VmRSSHuge:\t 9 kB\n", "VmRSS") is None


def test_without_proc_the_peak_comes_from_rusage(monkeypatch: pytest.MonkeyPatch) -> None:
    """**macOS には `/proc` が無い。** いまの常駐は `None`、最大は `ru_maxrss` で代える。"""
    monkeypatch.setattr(memory_trace, "own_peak_kib", lambda: 4_096)
    line = memory_trace.record("window", None, 1.0)
    assert (line["rss_kib"], line["hwm_kib"], line["source"]) == (None, 4_096, "ru_maxrss")


def test_a_missing_trace_reads_as_empty(tmp_path: Path) -> None:
    assert memory_trace.read_trace(tmp_path / "none.jsonl") == []


def test_the_lines_are_plain_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    where = tmp_path / "memory.jsonl"
    monkeypatch.setenv(memory_trace.TRACE_ENV, str(where))
    memory_trace.mark("fit_matrix")
    assert json.loads(where.read_text(encoding="utf-8").splitlines()[0])["phase"] == "fit_matrix"
