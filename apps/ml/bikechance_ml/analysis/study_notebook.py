"""学習の窓の調べの Colab のノートを作る（`docs/261219_PLAN_memory.md` 付録 B）。**計算だけ。**

**ノートは生成物で、リポジトリに置かない**（Drive にだけ書く）。リポジトリの URL・固定した
SHA・Drive の場所は、作るときに引数で渡す。**計算はすべてモジュールにあり**（CLAUDE.md §3）、
ノートは呼ぶだけ。**秘密は置かない**——読むのは Drive の写しと公開リポジトリだけである（MEM-03）。
"""

import json
import re
import shlex
from collections.abc import Sequence
from typing import Final

from bikechance_ml.analysis.study_arms import (
    PLACING_ARM,
    PLACING_FOLD,
    PRODUCTION_FOREST,
    STAGES,
    Run,
    placing,
)

#: nbformat の版。
NBFORMAT: Final[int] = 4
NBFORMAT_MINOR: Final[int] = 5
#: 固定した SHA の形（40 桁）。**短い SHA や枝の名前では固定にならない。**
SHA_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{40}$")
#: Colab の置き場所。
CLONE_DIR: Final[str] = "/content/BikeChance"
DATA_DIR: Final[str] = "/content/data"
SCRATCH_DIR: Final[str] = "/content/scratch"
DRIVE_ROOT: Final[str] = "/content/drive/MyDrive"
#: Actions と同じスレッド数（§4.7）と、走らせてよい RAM の下限（§5.2）。
THREADS: Final[int] = 4
MIN_RAM_GIB: Final[int] = 45
#: モジュールを走らせる口。**`--frozen`**：uv.lock を読むだけで、解き直さず書き換えない
#: （Colab の uv は最新なので、Actions と同じ依存の版を保つ）。
MODULE: Final[str] = "uv run --frozen python -m bikechance_ml.analysis"


class NotebookError(ValueError):
    """ノートを作れない指定。"""


#: 置く回の書き出し先（Drive の調べの場所の下）。段の回（`runs`）とは分ける。
PLACING_DIR: Final[str] = "placing"


def notebook(
    sha: str, repo: str, drive_dir: str, stage: str, fold: str | None = None
) -> dict[str, object]:
    """5 つのセルのノート（付録 B）。**`stage` は段の名前か、`--only` に渡す回の並び。**

    `fold` は段の回を 1 つの折りに絞る（段 F・G を 2 つのセッションに分ける。§5.6）。
    """
    refuse_unpinned(sha)
    if fold is not None and stage not in STAGES:
        raise NotebookError(f"折りで絞れるのは段の名前だけです: {stage!r}")
    cells = [
        _markdown(_intro(sha, stage, fold)),
        *_setup_cells(repo, drive_dir, sha),
        _code(_run_cell(_chosen_argv(stage, fold), "runs")),
        _code(_compare_cell()),
    ]
    suffix = "" if fold is None else f"-{fold}"
    return _document(f"window-study-stage-{stage}{suffix}", cells)


def placing_notebook(sha: str, repo: str, drive_dir: str, runs: Sequence[Run]) -> dict[str, object]:
    """置く回のノート（付録 B・§18.1）。**4 のセルで置く回を当てはめ、5 のセルは書いたファイルを
    読み直して SHA-256 を出す。** 回は書いた順に走らせる（最初が置く森、ほかは同じ検証の行で
    測る比べで、置かない。層 2・§21.7）。

    置く森は**登録の本文（`registration.json`）**も書き、どの回も**いまの森を同じ検証の行で
    測る**（写しの成果物から。D-51）。手元の Mac が照らしてから置く（E3・D-56）。
    """
    refuse_unpinned(sha)
    refuse_unplaceable(runs)
    labels = ",".join(one.label for one in runs)
    cells = [
        _markdown(_placing_intro(sha, runs)),
        *_setup_cells(repo, drive_dir, sha),
        _code(_run_cell(f"--only {shlex.quote(labels)}", PLACING_DIR)),
        _code(_verify_cell(labels, runs[0])),
    ]
    return _document(f"window-study-placing-{runs[0].arm.name}", cells)


def refuse_unplaceable(runs: Sequence[Run]) -> None:
    """**置く回の窓（P）の回だけ**、1 つ以上。**最初は置く腕**（登録の本文を書くのはそれだけ）。"""
    placed = f"{PLACING_FOLD}/{PLACING_ARM}"
    if not runs:
        raise NotebookError(f"置く回を 1 つ以上並べます（最初は {placed}）")
    others = [one.label for one in runs if one.fold.name != PLACING_FOLD]
    if others:
        raise NotebookError(f"置く回のノートに、置く回の窓（{PLACING_FOLD}）でない回: {others}")
    if not placing(runs[0]):
        raise NotebookError(f"最初は置く森の回（{placed}）です: {runs[0].label}")


def _setup_cells(repo: str, drive_dir: str, sha: str) -> list[dict[str, object]]:
    """1〜3 のセル（設定と Drive・固定した SHA の clone・RAM と入力の写し）。"""
    settings = {"SHA": sha, "REPO": repo, "DRIVE": f"{DRIVE_ROOT}/{drive_dir.strip('/')}"}
    return [_code(_settings_cell(settings)), _code(_install_cell()), _code(_data_cell())]


def _document(name: str, cells: Sequence[dict[str, object]]) -> dict[str, object]:
    return {
        "nbformat": NBFORMAT,
        "nbformat_minor": NBFORMAT_MINOR,
        "metadata": {"colab": {"name": name}},
        "cells": list(cells),
    }


def refuse_unpinned(sha: str) -> None:
    if not SHA_PATTERN.fullmatch(sha):
        raise NotebookError(f"SHA は 40 桁で固定します（枝の名前や短い SHA は動く）: {sha!r}")


def to_text(document: dict[str, object]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=1) + "\n"


def _intro(sha: str, stage: str, fold: str | None) -> str:
    chosen = stage if fold is None else f"{stage}（{fold} だけ）"
    return "\n".join(
        [
            "# 学習の窓の調べ（`docs/261219_PLAN_memory.md`）",
            "",
            f"- コードは **{sha[:12]}** に固定してある。計算はリポジトリのモジュールにある",
            f"- 走らせる回：**{chosen}**。済んだ回は飛ばす（`done.json`）ので、止まっても"
            "「すべて実行」をもう一度押せば続きから走る",
            "- **秘密は置かない。** 読むのは Drive の写しと公開リポジトリだけ",
            f"- 実行環境は **高 RAM**（{MIN_RAM_GIB} GiB 以上）。足りなければ 3 つ目のセルで止まる",
        ]
    )


def _placing_intro(sha: str, runs: Sequence[Run]) -> str:
    first, *others = runs
    compared = "・".join(one.label for one in others) or "無し"
    return "\n".join(
        [
            "# 入賞の森を置く回（`docs/261219_PLAN_memory.md` §18.1）",
            "",
            f"- コードは **{sha[:12]}** に固定してある。計算はリポジトリのモジュールにある",
            f"- 置く森：**{first.label}**（{first.arm.description}）。"
            f"同じ検証の行で測る比べ（置かない）：{compared}",
            f"- どの回も、いまの森 **{PRODUCTION_FOREST}** を同じ検証の行で測る（写しの成果物から。"
            "D-51 の判定に使う）",
            f"- 書き出し：`$DRIVE/{PLACING_DIR}/`（成果物・門の表・モデルカード・**登録の本文**・"
            "報告書・検証の行の予測）。済んだ回は飛ばす（`done.json`）",
            "- **秘密は置かない。** Storage にも登録簿にも書かない。置いて登録するのは手元の Mac",
            "- 最後のセルは、Drive に写したファイルを読み直して SHA-256 を出す（手元で照らす）",
            f"- 実行環境は **高 RAM**（{MIN_RAM_GIB} GiB 以上）。足りなければ 3 つ目のセルで止まる",
        ]
    )


def _settings_cell(settings: dict[str, str]) -> str:
    lines = ["import os", ""]
    lines += [f"os.environ[{key!r}] = {value!r}" for key, value in settings.items()]
    lines += [
        "",
        "from google.colab import drive",
        "",
        'drive.mount("/content/drive")',
        "!nproc && free -g && python3 --version",
    ]
    return "\n".join(lines)


def _install_cell() -> str:
    """固定した SHA の clone と依存。**最後に clone が手つかずか確かめる**（E3）：置く回の森は、
    当てはめたコードに作業中の変更があると手元の登録の口が断る（`jobs/register_forest.py`）ので、
    Colab の側で先に止める（`.venv` などは `.gitignore` が外す）。"""
    return "\n".join(
        [
            "%%bash",
            "set -euo pipefail",
            f'if [ ! -d {CLONE_DIR} ]; then git clone --filter=blob:none "$REPO" {CLONE_DIR}; fi',
            f"cd {CLONE_DIR}",
            'git fetch --quiet origin "$SHA"',
            'git checkout --quiet --detach "$SHA"',
            'test "$(git rev-parse HEAD)" = "$SHA"',
            "pip install --quiet uv",
            "cd apps/ml && uv sync --frozen --extra dev --python 3.12",
            'test -z "$(git status --porcelain)" || { git status --short; exit 1; }',
        ]
    )


def _data_cell() -> str:
    """RAM を確かめ、入力を写す。**手元の写しが目録と合えば写し直さない**（毎回 2 GB 写さない）。"""
    verify = f"{MODULE}.mirror verify --root {DATA_DIR}"
    return "\n".join(
        [
            "%%bash",
            "set -euo pipefail",
            f"cd {CLONE_DIR}/apps/ml",
            f"{MODULE}.window_study env --min-ram-gib {MIN_RAM_GIB}",
            f"if [ -f {DATA_DIR}/manifest.json ] && {verify}; then",
            '  echo "手元の写しは目録と一致しているので、写し直さない"',
            "else",
            f"  rm -rf {DATA_DIR} && mkdir -p {DATA_DIR}",
            f'  cp -r "$DRIVE/data/." {DATA_DIR}/',
            f"  {verify}",
            "fi",
        ]
    )


def _chosen_argv(stage: str, fold: str | None) -> str:
    """段の名前なら `--stage`（と `--fold`）、ほかは `--only` に渡す回の並び。"""
    if stage not in STAGES:
        return f"--only {shlex.quote(stage)}"
    return f"--stage {shlex.quote(stage)}" + ("" if fold is None else f" --fold {fold}")


def _run_cell(chosen: str, out_dir: str) -> str:
    return "\n".join(
        [
            "%%bash",
            "set -euo pipefail",
            f"cd {CLONE_DIR}/apps/ml",
            f"{MODULE}.window_study run {chosen} \\",
            f'  --local {DATA_DIR} --out "$DRIVE/{out_dir}" --scratch {SCRATCH_DIR} '
            f"--threads {THREADS}",
        ]
    )


def _verify_cell(labels: str, first: Run) -> str:
    report = f'"$DRIVE/{PLACING_DIR}/{first.fold.name}/{first.arm.name}/report.md"'
    return "\n".join(
        [
            "%%bash",
            "set -euo pipefail",
            f"cd {CLONE_DIR}/apps/ml",
            f'{MODULE}.window_study verify --runs "$DRIVE/{PLACING_DIR}" '
            f"--only {shlex.quote(labels)}",
            f"head -n 60 {report}",
        ]
    )


def _compare_cell() -> str:
    return "\n".join(
        [
            "%%bash",
            "set -euo pipefail",
            f"cd {CLONE_DIR}/apps/ml",
            f"{MODULE}.window_study compare \\",
            f'  --runs "$DRIVE/runs" --out "$DRIVE/summary" --local {DATA_DIR}',
            'head -n 60 "$DRIVE/summary/compare.md"',
        ]
    )


def _markdown(text: str) -> dict[str, object]:
    return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}


def _code(text: str) -> dict[str, object]:
    return {
        "cell_type": "code",
        "metadata": {},
        "execution_count": None,
        "outputs": [],
        "source": text.splitlines(keepends=True),
    }
