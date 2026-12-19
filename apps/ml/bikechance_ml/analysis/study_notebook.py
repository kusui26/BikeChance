"""学習の窓の調べの Colab のノートを作る（`docs/261219_PLAN_memory.md` 付録 B）。**計算だけ。**

**ノートは生成物で、リポジトリに置かない**（Drive にだけ書く）。リポジトリの URL・固定した
SHA・Drive の場所は、作るときに引数で渡す。**計算はすべてモジュールにあり**（CLAUDE.md §3）、
ノートは呼ぶだけ。**秘密は置かない**——読むのは Drive の写しと公開リポジトリだけである（MEM-03）。
"""

import json
import re
import shlex
from typing import Final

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


def notebook(sha: str, repo: str, drive_dir: str, stage: str) -> dict[str, object]:
    """5 つのセルのノート（付録 B）。**`stage` は段の番号か、`--only` に渡す回の並び。**"""
    refuse_unpinned(sha)
    settings = {"SHA": sha, "REPO": repo, "DRIVE": f"{DRIVE_ROOT}/{drive_dir.strip('/')}"}
    cells = [
        _markdown(_intro(sha, stage)),
        _code(_settings_cell(settings)),
        _code(_install_cell()),
        _code(_data_cell()),
        _code(_run_cell(stage)),
        _code(_compare_cell()),
    ]
    return {
        "nbformat": NBFORMAT,
        "nbformat_minor": NBFORMAT_MINOR,
        "metadata": {"colab": {"name": f"window-study-stage-{stage}"}},
        "cells": cells,
    }


def refuse_unpinned(sha: str) -> None:
    if not SHA_PATTERN.fullmatch(sha):
        raise NotebookError(f"SHA は 40 桁で固定します（枝の名前や短い SHA は動く）: {sha!r}")


def to_text(document: dict[str, object]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=1) + "\n"


def _intro(sha: str, stage: str) -> str:
    return "\n".join(
        [
            "# 学習の窓の調べ（`docs/261219_PLAN_memory.md`）",
            "",
            f"- コードは **{sha[:12]}** に固定してある。計算はリポジトリのモジュールにある",
            f"- 走らせる回：**{stage}**。済んだ回は飛ばす（`done.json`）ので、止まっても"
            "「すべて実行」をもう一度押せば続きから走る",
            "- **秘密は置かない。** 読むのは Drive の写しと公開リポジトリだけ",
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


def _run_cell(stage: str) -> str:
    chosen = f"--stage {shlex.quote(stage)}" if stage.isdigit() else f"--only {shlex.quote(stage)}"
    return "\n".join(
        [
            "%%bash",
            "set -euo pipefail",
            f"cd {CLONE_DIR}/apps/ml",
            f"{MODULE}.window_study run {chosen} \\",
            f'  --local {DATA_DIR} --out "$DRIVE/runs" --scratch {SCRATCH_DIR} --threads {THREADS}',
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
