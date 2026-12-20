"""学習の窓の調べを走らせ、比べる（`docs/261219_PLAN_memory.md` §5）。

**書くのは手元と Drive だけ。**

Colab で使う（付録 B）。**Storage にも登録簿にも触れない。** 当てはめは `--local` の写しを読み、
`--upload`・`--register` を持たない（`study_arms.fit_argv`。`measure_fit.spawn_and_watch` も断る）。

    window_study env --min-ram-gib 45
    window_study plan --stage 1 --local /content/data
    window_study run --stage 1 --local /content/data --out <Drive>/runs --scratch /content/scratch
    window_study run --stage FG --fold F1 ...（段 F・G を折りごとに 2 つのセッションで並べる）
    window_study compare --runs <Drive>/runs --out <Drive>/summary --local /content/data
    window_study verify --runs <Drive>/placing --only P/G1,P/FLG（写した成果物の SHA-256）
    window_study notebook --sha <40 桁> --repo <URL> --drive-dir <マイドライブの下> --write <.ipynb>
    window_study placing-notebook --sha <40 桁> --repo <URL> --drive-dir <…> --only P/G1,P/FLG ...

**1 回ごとに、手元の作業場（`--scratch`）に書いてから写す。** 写し終えたら最後に `done.json` を
書く。だから `done.json` のある回だけが「済み」で、途中で止まった回は次に走らせ直す（再開）。
落ちた回（終了コードが 0 でない・成果物が欠けた・入力が欠けた）は `failed.json` を書き、
`--retry-failed` を付けるまで飛ばす。**入出力の例外（Drive の瞬断など）は、その回だけを落として
次の回へ進む。** そのときは `failed.json` を書かずに記録を `failed-<時刻>.json` に残すので、
次に走らせると、その回をまた走らせる。
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import pyarrow as pa
import pyarrow.parquet as pq

from bikechance_ml.analysis import study_compare as compare
from bikechance_ml.analysis import study_notebook, study_report
from bikechance_ml.analysis.study_arms import (
    ARMS,
    FOLDS,
    PRODUCTION_FOREST,
    REFERENCE_ARM,
    RERUN_ARM,
    RERUN_FOLD,
    STAGES,
    Run,
    RunPaths,
    fit_argv,
    fit_days,
    missing_inputs,
    paths_of,
    required_outputs,
    run_of,
    runs_of,
)
from bikechance_ml.eval import prediction_table
from bikechance_ml.jobs import measure_fit, memory_trace
from bikechance_ml.models.artifact import artifact_path, from_bytes
from bikechance_ml.models.registry import MODEL_BUCKET

KIB_PER_GIB: Final[int] = 1024 * 1024
#: 既定のスレッド数（Actions の標準のランナーと同じ 4。§4.7）。
DEFAULT_THREADS: Final[int] = 4
#: 常駐を測る間隔（秒）。**山の段は `memory.jsonl` が持つ**ので、曲線は粗くてよい。
SAMPLE_INTERVAL_S: Final[float] = 1.0
#: 走らせてよい RAM の下限（GiB。§5.2：A1 の 38 GiB に 2 割の余白）。
DEFAULT_MIN_RAM_GIB: Final[float] = 45.0
#: 比べの書き出し（`compare` の `--out` の下）。
SUMMARY_MARKDOWN: Final[str] = "compare.md"
SUMMARY_JSON: Final[str] = "compare.json"
GIT_TIMEOUT_S: Final[float] = 10.0
COPY_CHUNK_BYTES: Final[int] = 1 << 20
#: 1 回の中の段（入出力の例外の記録に添える）。
PHASE_CHECK: Final[str] = "走らせる前の確かめ"
PHASE_FIT: Final[str] = "当てはめ"
PHASE_KEEP: Final[str] = "Drive への写し"


# ── 機械 ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class Machine:
    """走らせた機械。**Colab と Actions で森が違ったときに、まず見るところ**（§4.7）。"""

    cpus: int
    mem_total_kib: int
    python: str
    system: str
    packages: dict[str, str]
    #: CPU の名前。**G3 の予測の時間は、同じ CPU で測った回どうしだけで比べる**（§17.2）
    cpu_model: str = ""


def machine_of() -> Machine:
    return Machine(
        cpus=os.cpu_count() or 0,
        mem_total_kib=mem_total_kib(),
        python=platform.python_version(),
        system=f"{platform.system()} {platform.machine()}",
        packages={name: _version(name) for name in ("lightgbm", "numpy", "pyarrow")},
        cpu_model=cpu_model(),
    )


#: Linux の CPU の名前の在りか。
CPUINFO: Final[Path] = Path("/proc/cpuinfo")


def cpu_model() -> str:
    """CPU の名前。**Linux は `/proc/cpuinfo` の `model name`**、ほか（手元の Mac）は
    `platform.processor()`。読めなければ空。
    """
    try:
        lines = CPUINFO.read_text(encoding="utf-8").splitlines()
    except OSError:
        return platform.processor()
    names = (line.partition(":")[2].strip() for line in lines if line.startswith("model name"))
    return next(names, platform.processor())


def mem_total_kib() -> int:
    """機械の RAM。**Linux は `MemTotal`、ほか（手元の Mac）は `sysconf`。**"""
    found = measure_fit.meminfo_kib("MemTotal")
    if found > 0:
        return found
    return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) // 1024


def _version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "無し"


def code_version() -> str:
    """このコードの git の SHA。**作業中の変更があれば、そう書く**（SHA だけでは中身が言えない）。

    Colab は固定した SHA のきれいな clone なので、SHA だけになる。取れなければ「不明」。
    """
    sha = _git("rev-parse", "HEAD")
    if sha is None:
        return "不明"
    changes = _git("status", "--porcelain")
    if changes is None:
        return f"{sha}（変更の有無は不明）"
    return sha if not changes else f"{sha}（作業中の変更あり）"


def _git(*argv: str) -> str | None:
    """このコードの置き場で git を 1 回。**失敗したら `None`**（git が無い・リポジトリでない）。"""
    try:
        done = subprocess.run(
            ["git", *argv],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def run_env(options: argparse.Namespace) -> int:
    """機械を出す。**RAM が下限に届かなければ 1**（Colab のセルがそこで止まる。§5.2）。"""
    machine = machine_of()
    print(json.dumps(asdict(machine), ensure_ascii=False, indent=1))
    need_kib = int(options.min_ram_gib * KIB_PER_GIB)
    if machine.mem_total_kib < need_kib:
        print(
            f"RAM が {machine.mem_total_kib / KIB_PER_GIB:.1f} GiB で、{options.min_ram_gib} GiB"
            " に届きません。高 RAM の実行環境に替えてください（計画 §5.2）",
            file=sys.stderr,
        )
        return 1
    return 0


# ── 回を選ぶ ──────────────────────────────────────────────────
def selected(options: argparse.Namespace) -> tuple[Run, ...]:
    """`--stage`（`--fold` で折りを絞れる）か `--only`（`F1/A0,F2/A0` のように並べる）。
    **同じ回を 2 度走らせない。**
    """
    if options.only:
        return tuple(run_of(label) for label in labels_of(options.only))
    return runs_of(options.stage, options.fold)


def labels_of(text: str) -> tuple[str, ...]:
    """`F1/A0,F2/A0` を回の札に。**空を除き、同じ札は 1 度だけ**（並びは書いた順）。"""
    return tuple(dict.fromkeys(one.strip() for one in text.split(",") if one.strip()))


def state_of(paths: RunPaths) -> str:
    if paths.done.exists():
        return "済み"
    return "落ちた" if paths.failed.exists() else "まだ"


def run_plan(options: argparse.Namespace) -> int:
    """走らせる前の一覧。**欠けた入力があれば 1。**"""
    local = Path(options.local)
    lacking = 0
    for one in selected(options):
        missing = missing_inputs(one, local)
        lacking += len(missing)
        state = state_of(paths_of(Path(options.out), one)) if options.out else "—"
        days = fit_days(one)
        print(
            f"{one.label}\t{state}\t学習 {len(days)} 日（{days[0]}〜{days[-1]}）"
            f"\t欠け {len(missing)}"
        )
        print("    " + " ".join(fit_argv(one, local, paths_of(Path("<out>"), one))[1:]))
        for path in missing:
            print(f"    欠け：{path}", file=sys.stderr)
    return 0 if lacking == 0 else 1


# ── 走らせる ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Settings:
    local: Path
    out: Path
    scratch: Path
    threads: int
    retry_failed: bool
    interval_s: float


def settings_of(options: argparse.Namespace) -> Settings:
    settings = Settings(
        local=Path(options.local),
        out=Path(options.out),
        scratch=Path(options.scratch),
        threads=options.threads,
        retry_failed=options.retry_failed,
        interval_s=options.interval_s,
    )
    if settings.scratch.resolve() == settings.out.resolve():
        raise ValueError("--scratch と --out は別の場所にします（作業場から写すため）")
    return settings


def run_runs(options: argparse.Namespace) -> int:
    """選んだ回を順に走らせる。**落ちた回があれば 1**（ほかの回は続ける）。"""
    settings = settings_of(options)
    machine = machine_of()
    outcomes = [(one.label, run_one(one, settings, machine)) for one in selected(options)]
    print("\n".join(f"{label}\t{outcome}" for label, outcome in outcomes))
    return 0 if all(outcome.startswith("済み") for _, outcome in outcomes) else 1


class RunIOError(Exception):
    """1 回の中の入出力の例外（Drive の瞬断など）。**どの段で起きたか**を添える。"""

    def __init__(self, phase: str, error: OSError) -> None:
        super().__init__(f"{phase}で {type(error).__name__}: {error}")
        self.phase = phase


@contextmanager
def _phase(name: str) -> Iterator[None]:
    """段の中の `OSError` に段の名前を添えて上げ直す（ほかの例外はそのまま上げる）。"""
    try:
        yield
    except OSError as error:
        raise RunIOError(name, error) from error


def run_one(run: Run, settings: Settings, machine: Machine) -> str:
    """1 回。**入出力の例外では、ほかの回を止めない**（記録を残して次の回へ進む）。"""
    final = paths_of(settings.out, run)
    try:
        return _attempt(run, settings, machine, final)
    except RunIOError as error:
        return _io_failure(run, final, error)


def _attempt(run: Run, settings: Settings, machine: Machine, final: RunPaths) -> str:
    """**当てはめる前に、Drive の書き出し先を作る**（使えない Drive に当てはめを捨てない）。"""
    with _phase(PHASE_CHECK):
        if final.done.exists():
            return "済み（前に）"
        if final.failed.exists() and not settings.retry_failed:
            return "落ちた（前に。--retry-failed で走らせ直す）"
        final.root.mkdir(parents=True, exist_ok=True)
        missing = missing_inputs(run, settings.local)
        if missing:
            _set_aside_failure(final)
            _write_json(final.failed, _failure(run, None, f"入力が欠けています: {list(missing)}"))
            return f"落ちた（入力が {len(missing)} 個欠けている）"
    return _fit_and_keep(run, settings, machine, final)


def _fit_and_keep(run: Run, settings: Settings, machine: Machine, final: RunPaths) -> str:
    with _phase(PHASE_FIT):
        work, watched = _fit(run, settings, machine)
    with _phase(PHASE_KEEP):
        return _keep(run, final, work, watched, machine)


def _fit(run: Run, settings: Settings, machine: Machine) -> tuple[RunPaths, measure_fit.Watched]:
    """手元の作業場で当てはめ、測った値を書く（Drive には触れない）。"""
    work = paths_of(settings.scratch / _attempt_name(), run)
    work.root.mkdir(parents=True, exist_ok=True)
    print(f"[{_now()}] {run.label} を当てはめます（作業場 {work.root}）", file=sys.stderr)
    watched = _spawn(run, settings, work)
    _write_json(work.measure, measured_json(run, watched, settings, machine))
    return work, watched


def _keep(
    run: Run, final: RunPaths, work: RunPaths, watched: measure_fit.Watched, machine: Machine
) -> str:
    """作業場から写す。**済めば `done.json`、落ちたら `failed.json`**（どちらも最後に書く）。"""
    lacking = [name for name in required_outputs(run) if not (work.root / name).exists()]
    _set_aside_failure(final)
    if watched.exit_code == 0 and not lacking:
        _publish(work, final, done_json(run, watched, machine))
        return f"済み（{watched.seconds / 60:.1f} 分、山 {watched.peak_kib / KIB_PER_GIB:.2f} GiB）"
    _publish(work, final, None)
    _write_json(final.failed, _failure(run, watched.exit_code, _why(watched.exit_code, lacking)))
    return f"落ちた（終了コード {watched.exit_code}）"


def _spawn(run: Run, settings: Settings, work: RunPaths) -> measure_fit.Watched:
    env = {
        **os.environ,
        "OMP_NUM_THREADS": str(settings.threads),
        memory_trace.TRACE_ENV: str(work.memory),
    }
    with work.log.open("wb") as log:
        return measure_fit.spawn_and_watch(
            fit_argv(run, settings.local, work), settings.interval_s, env=env, output=log
        )


def _why(exit_code: int, lacking: Sequence[str]) -> str:
    """**-9 は OOM キラーのことが多い**（RAM が足りない）。0 で落ちたなら、欠けた成果物の名前。"""
    if exit_code == -9:
        return "SIGKILL（OOM キラーの見込み。RAM が足りない）"
    if exit_code == 0:
        return f"終了コード 0 なのに成果物が欠けています: {list(lacking)}（stderr.log を見る）"
    return f"終了コード {exit_code}（stderr.log を見る）"


def _io_failure(run: Run, final: RunPaths, error: RunIOError) -> str:
    """入出力の例外を記録する。**`failed.json` は書かない**（次に走らせると、また走らせる）。

    記録は `failed-<時刻>.json`（脇へ置いた前の記録と同じ名前の形）。Drive に書けなければ、
    標準エラーにだけ残る。
    """
    print(f"[{_now()}] {run.label}：{error}", file=sys.stderr, flush=True)
    record = {**_failure(run, None, str(error)), "phase": error.phase}
    with suppress(OSError):
        _write_json(final.root / f"failed-{_attempt_name()}.json", record)
    return f"落ちた（{error.phase}で入出力の例外。次に走らせると、また走らせる）"


def _attempt_name() -> str:
    """作業場は**試すたびに新しく**作る（前の試みの残りを消さずに済む）。"""
    return datetime.now(UTC).strftime("attempt-%Y%m%dT%H%M%S%fZ")


def _set_aside_failure(final: RunPaths) -> None:
    """前に落ちた記録は消さずに脇へ（`failed-<時刻>.json`）。"""
    if final.failed.exists():
        final.failed.replace(final.root / f"failed-{_attempt_name()}.json")


def _publish(work: RunPaths, final: RunPaths, done: dict[str, object] | None) -> None:
    """作業場から写す。**`done.json` は最後に書く**（写し終えた印）。"""
    final.root.mkdir(parents=True, exist_ok=True)
    files = {
        source.name: _copy(source, final.root / source.name)
        for source in sorted(work.root.iterdir())
        if source.is_file()
    }
    if done is not None:
        _write_json(final.done, {**done, "files": files})


def _copy(source: Path, target: Path) -> dict[str, object]:
    """写して、**写す前の SHA-256 と、写した後の大きさ**を返す（Drive は読み戻さない。
    読み戻して確かめるのは `verify`）。
    """
    digest = _sha256(source)
    shutil.copyfile(source, target)
    size = target.stat().st_size
    if size != source.stat().st_size:
        raise OSError(f"写した大きさが違います: {target}")
    return {"bytes": size, "sha256": digest}


def measured_json(
    run: Run, watched: measure_fit.Watched, settings: Settings, machine: Machine
) -> dict[str, object]:
    return {
        "label": run.label,
        "exit_code": watched.exit_code,
        "seconds": round(watched.seconds, 1),
        "peak_kib": watched.peak_kib,
        "swap_peak_kib": watched.swap_peak_kib,
        "threads": settings.threads,
        "machine": asdict(machine),
        "curve": [[round(one.at_s, 1), one.rss_kib] for one in measure_fit.curve(watched.samples)],
    }


def done_json(run: Run, watched: measure_fit.Watched, machine: Machine) -> dict[str, object]:
    return {
        "label": run.label,
        "finished_at": _now(),
        "code": code_version(),
        "seconds": round(watched.seconds, 1),
        "peak_kib": watched.peak_kib,
        "machine": asdict(machine),
    }


def _failure(run: Run, exit_code: int | None, reason: str) -> dict[str, object]:
    return {"label": run.label, "at": _now(), "exit_code": exit_code, "reason": reason}


# ── 比べる ────────────────────────────────────────────────────
def run_compare(options: argparse.Namespace) -> int:
    runs = Path(options.runs)
    results = load_results(runs)
    if not results:
        print("比べる回がありません（A0 の済んだ折りが無い）", file=sys.stderr)
        return 1
    local = Path(options.local) if options.local else None
    study = study_report.study_of(results, load_r0(runs, local), load_rerun(runs))
    header = header_of(results)
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / SUMMARY_MARKDOWN).write_text(study_report.to_markdown(study, header), encoding="utf-8")
    _write_json(out / SUMMARY_JSON, study_report.to_json(study, header))
    print(f"比べを書きました: {out / SUMMARY_MARKDOWN}")
    return 0


def load_results(runs: Path) -> dict[str, dict[str, study_report.ArmResult]]:
    """済んだ回を折りごとに読む。**基準の腕（A0）の済んでいない折りは読まない。**"""
    return {
        fold: load_fold(runs, fold)
        for fold in FOLDS
        if paths_of(runs, run_of(f"{fold}/{REFERENCE_ARM}")).done.exists()
    }


def load_fold(runs: Path, fold: str) -> dict[str, study_report.ArmResult]:
    """1 つの折り。**基準の表は折りの間だけ持ち、ほかの腕の表は比べたら捨てる。**"""
    reference = pq.read_table(paths_of(runs, run_of(f"{fold}/{REFERENCE_ARM}")).predictions)
    frame = compare.frame_of(reference)
    base = compare.probabilities_of(reference)
    done = [arm for arm in ARMS if paths_of(runs, run_of(f"{fold}/{arm}")).done.exists()]
    return {
        arm: load_result(
            paths_of(runs, run_of(f"{fold}/{arm}")), fold, arm, (reference, frame, base)
        )
        for arm in done
    }


def load_result(
    paths: RunPaths,
    fold: str,
    arm: str,
    base: tuple[pa.Table, compare.Frame, compare.Probabilities],
) -> study_report.ArmResult:
    frame = base[1]
    table = pq.read_table(paths.predictions)
    facts = prediction_table.facts_of(table)
    probabilities, gap = _aligned(table, facts, base, f"{fold}/{arm}")
    return study_report.ArmResult(
        fold=fold,
        arm=arm,
        scores=compare.scores_of(frame, probabilities.candidate),
        reliability=compare.reliability_of(frame, probabilities.candidate),
        reference_gap=gap,
        facts=study_report.facts_from(
            facts, _read_json(paths.measure), memory_trace.read_trace(paths.memory)
        ),
    )


def _aligned(
    table: pa.Table,
    facts: Mapping[str, object],
    base: tuple[pa.Table, compare.Frame, compare.Probabilities],
    label: str,
) -> tuple[compare.Probabilities, float]:
    """**比べる前の揃い**：検証の行・B3 を当てはめた日・B3 の確率（§4.5）。違えば止める。"""
    reference, _, reference_probabilities = base
    compare.refuse_misaligned(reference, table, label)
    compare.refuse_other_baseline_days(prediction_table.facts_of(reference), facts, label)
    probabilities = compare.probabilities_of(table)
    gap = compare.reference_gap(probabilities, reference_probabilities)
    compare.refuse_reference_drift(gap, label)
    return probabilities, gap


def load_r0(runs: Path, local: Path | None) -> compare.ArtifactGap | None:
    """R0 の森といまの森（`--local` の写し）を突き合わせる（§4.7）。**片方でも無ければ `None`。**"""
    ours = paths_of(runs, run_of(f"R/{REFERENCE_ARM}"))
    if local is None or not ours.done.exists():
        return None
    theirs = local / MODEL_BUCKET / artifact_path(PRODUCTION_FOREST)
    if not theirs.exists():
        return None
    return compare.artifact_gap(
        from_bytes(ours.artifact.read_bytes()), from_bytes(theirs.read_bytes())
    )


def load_rerun(runs: Path) -> compare.RerunCheck | None:
    """F1 の A0e（いまのコード）と段 1 の A0 を突き合わせる（§5.6）。**片方でも無ければ `None`。**

    森は木の構造と値で、確率は検証の行の上で、どちらもビット単位で比べる。
    """
    ours = paths_of(runs, run_of(f"{RERUN_FOLD}/{RERUN_ARM}"))
    theirs = paths_of(runs, run_of(f"{RERUN_FOLD}/{REFERENCE_ARM}"))
    if not (ours.done.exists() and theirs.done.exists()):
        return None
    gap = compare.artifact_gap(
        from_bytes(ours.artifact.read_bytes()), from_bytes(theirs.artifact.read_bytes())
    )
    probabilities = [
        compare.probabilities_of(pq.read_table(one.predictions)) for one in (ours, theirs)
    ]
    return compare.RerunCheck(gap, compare.candidate_gap(*probabilities))


def header_of(results: Mapping[str, Mapping[str, study_report.ArmResult]]) -> dict[str, str]:
    finished = {fold: "・".join(by_arm) for fold, by_arm in results.items()}
    return {
        "書いた時刻（UTC）": _now(),
        "比べたコード": code_version(),
        "済んだ回": " / ".join(f"{fold}：{arms}" for fold, arms in finished.items()),
    }


# ── ノート ────────────────────────────────────────────────────
def run_notebook(options: argparse.Namespace) -> int:
    """Colab のノートを書く。**リポジトリには置かない**（Drive にだけ）。"""
    document = study_notebook.notebook(
        options.sha, options.repo, options.drive_dir, options.stage, options.fold
    )
    return _write_notebook(Path(options.write), document)


def run_placing_notebook(options: argparse.Namespace) -> int:
    """置く回のノートを書く（付録 B・§18.1）。**回は置く回の窓（P）に限る。**"""
    runs = tuple(run_of(label) for label in labels_of(options.only))
    document = study_notebook.placing_notebook(options.sha, options.repo, options.drive_dir, runs)
    return _write_notebook(Path(options.write), document)


def _write_notebook(target: Path, document: dict[str, object]) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(study_notebook.to_text(document), encoding="utf-8")
    print(f"ノートを書きました: {target}")
    return 0


# ── 写した成果物の確かめ ──────────────────────────────────────
@dataclass(frozen=True)
class Hashed:
    """1 つのファイルの、`done.json` に記録した SHA-256 と、いま読み直した SHA-256。"""

    label: str
    name: str
    recorded: str | None
    actual: str | None

    @property
    def matches(self) -> bool:
        return self.recorded is not None and self.recorded == self.actual


def run_verify(options: argparse.Namespace) -> int:
    """済んだ回の書き出しを読み直し、SHA-256 を出す。**記録と違う・無い・済んでいなければ 1。**"""
    runs = Path(options.runs)
    found = [
        hashed_files(paths_of(runs, run_of(label)), label) for label in labels_of(options.only)
    ]
    rows = [one for group in found for one in group]
    for one in rows:
        mark = "一致" if one.matches else "**違う**"
        print(f"{one.label}\t{one.name}\t{one.actual or '無い'}\t{mark}")
    return 0 if rows and all(group for group in found) and all(one.matches for one in rows) else 1


def hashed_files(paths: RunPaths, label: str) -> tuple[Hashed, ...]:
    """`done.json` の `files` のそれぞれ。**済んでいなければ空**（呼ぶ側が 1 にする）。"""
    done = _read_json(paths.done)
    files = done.get("files") if done is not None else None
    if not isinstance(files, dict):
        print(f"{label}\t済んでいない（done.json が無い）", file=sys.stderr)
        return ()
    return tuple(
        Hashed(label, name, _recorded(entry), _sha256(paths.root / name))
        for name, entry in sorted(files.items())
    )


def _recorded(entry: object) -> str | None:
    value = entry.get("sha256") if isinstance(entry, dict) else None
    return value if isinstance(value, str) else None


def _sha256(path: Path) -> str | None:
    """ファイルの SHA-256。**無ければ `None`。**"""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(COPY_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


# ── 小さな道具 ────────────────────────────────────────────────
def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write_json(path: Path, value: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    partial.replace(path)


def _read_json(path: Path) -> dict[str, object] | None:
    if not path.exists():
        return None
    found = json.loads(path.read_text(encoding="utf-8"))
    return found if isinstance(found, dict) else None


# ── 入り口 ────────────────────────────────────────────────────
def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="学習の窓の調べ（測るだけ。Storage に触れない）")
    commands = parser.add_subparsers(dest="command", required=True)
    env = commands.add_parser("env", help="機械を出し、RAM が足りるか確かめる")
    env.add_argument("--min-ram-gib", type=float, default=DEFAULT_MIN_RAM_GIB)
    _add_runs(commands.add_parser("plan", help="走らせる回と、欠けた入力を出す"), needs_out=False)
    run = commands.add_parser("run", help="当てはめる（済んだ回は飛ばす）")
    _add_runs(run, needs_out=True)
    run.add_argument("--scratch", required=True, help="作業場（手元の速い場所）")
    run.add_argument("--threads", type=int, default=DEFAULT_THREADS)
    run.add_argument("--retry-failed", action="store_true", help="落ちた回も走らせ直す")
    run.add_argument("--interval-s", type=float, default=SAMPLE_INTERVAL_S)
    _add_compare(commands.add_parser("compare", help="済んだ回を比べ、判定を書く"))
    verify = commands.add_parser("verify", help="済んだ回の書き出しの SHA-256 を確かめる")
    verify.add_argument("--runs", required=True, help="run の --out")
    verify.add_argument("--only", required=True, help="回を並べる（P/G1,P/FLG のように）")
    _add_notebook(commands.add_parser("notebook", help="Colab のノートを書く"))
    _add_placing_notebook(commands.add_parser("placing-notebook", help="置く回のノートを書く"))
    options = parser.parse_args(argv)
    if getattr(options, "fold", None) and not getattr(options, "stage", None):
        parser.error("--fold は --stage と一緒に使います（--only は回をじかに並べる）")
    return options


def _add_runs(parser: argparse.ArgumentParser, *, needs_out: bool) -> None:
    chosen = parser.add_mutually_exclusive_group(required=True)
    chosen.add_argument("--stage", choices=list(STAGES))
    chosen.add_argument("--only", help="回を並べる（F1/A0,F2/A0 のように）")
    parser.add_argument("--fold", choices=list(FOLDS), help="段の回を、この折りだけに絞る")
    parser.add_argument("--local", required=True, help="入力の写しの根（mirror の書き出し）")
    parser.add_argument("--out", required=needs_out, help="回ごとの書き出し先（runs）")


def _add_compare(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--runs", required=True, help="run の --out")
    parser.add_argument("--out", required=True, help="比べの書き出し先（summary）")
    parser.add_argument("--local", default=None, help="入力の写し（R0 でいまの森を読む）")


def _add_notebook(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sha", required=True, help="固定するコードの SHA（40 桁）")
    parser.add_argument("--repo", required=True, help="clone する公開リポジトリの URL")
    parser.add_argument("--drive-dir", required=True, help="マイドライブの下の調べの場所")
    parser.add_argument("--stage", default="1", help="段の名前か、--only に渡す回の並び")
    parser.add_argument("--fold", choices=list(FOLDS), help="段の回を、この折りだけに絞る")
    parser.add_argument("--write", required=True, help="ノートを書く場所（.ipynb）")


def _add_placing_notebook(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sha", required=True, help="固定するコードの SHA（40 桁）")
    parser.add_argument("--repo", required=True, help="clone する公開リポジトリの URL")
    parser.add_argument("--drive-dir", required=True, help="マイドライブの下の調べの場所")
    parser.add_argument("--only", required=True, help="置く回の並び（P/G1,P/FLG のように）")
    parser.add_argument("--write", required=True, help="ノートを書く場所（.ipynb）")


COMMANDS: Final = {
    "env": run_env,
    "plan": run_plan,
    "run": run_runs,
    "compare": run_compare,
    "verify": run_verify,
    "notebook": run_notebook,
    "placing-notebook": run_placing_notebook,
}


def run(argv: Sequence[str] | None = None) -> int:
    options = _arguments(argv)
    return COMMANDS[options.command](options)


if __name__ == "__main__":
    raise SystemExit(run())
