"""成果物の素性（**どのコードで、どの写しから作ったか**）を取る。**副作用の置き場所**（git）。

Colab で当てはめた森を手元の Mac が登録するとき（計画 `docs/261219_PLAN_memory.md` の E3、
開発プランの D-56）、登録の前に**コードの SHA（main にあること）**と**データの目録**を照らす。
その材料を、当てはめた側がここで取って登録の本文の封筒に書く（`models/registration.py`）。

**取れなければ `None`**（git が無い・リポジトリでない）。登録する口は `None` を通さない——
素性の分からない森は登録しない。
"""

import hashlib
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

#: git を待つ上限（秒）。手元の clone なら一瞬で終わる。
GIT_TIMEOUT_S: Final[float] = 10.0

#: 写しの目録の名前。**ここが 1 か所**（書く `analysis/mirror.py` も、読むここも同じ名前を使う）。
MANIFEST_NAME: Final[str] = "manifest.json"

#: ファイルを読む塊（大きな写しでも一度に抱えない）。
CHUNK_BYTES: Final[int] = 1 << 20

#: コードの SHA を人に見せる桁（報告と食い違いの文。git の既定の短い SHA より長く取る）。
SHORT_SHA_CHARS: Final[int] = 12


@dataclass(frozen=True)
class CodeState:
    """このコードの git の SHA と、**作業中の変更があったか**（どちらも取れなければ `None`）。"""

    sha: str | None
    dirty: bool | None


def git(*argv: str, cwd: Path | None = None) -> str | None:
    """git を 1 回。**失敗したら `None`**（git が無い・リポジトリでない・その SHA を知らない）。"""
    try:
        done = subprocess.run(
            ["git", *argv],
            cwd=cwd or Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def code_state(cwd: Path | None = None) -> CodeState:
    """いまのコードの SHA と変更の有無。**変更の有無が分からなければ `dirty` は `None`。**"""
    sha = git("rev-parse", "HEAD", cwd=cwd)
    changes = git("status", "--porcelain", cwd=cwd) if sha is not None else None
    return CodeState(sha=sha, dirty=None if changes is None else bool(changes))


def on_main(sha: str, cwd: Path | None = None, main: str = "origin/main") -> bool:
    """**その SHA が main の歴史に在るか**（`git merge-base --is-ancestor`）。知らない SHA は偽。"""
    return git("merge-base", "--is-ancestor", sha, main, cwd=cwd) is not None


def manifest_sha256(local: Path | None) -> str | None:
    """`--local` の写しの目録（`manifest.json`）の SHA-256。**写しでない・目録が無ければ None。**"""
    if local is None:
        return None
    return file_sha256(local / MANIFEST_NAME)


def file_sha256(path: Path) -> str | None:
    """ファイルの SHA-256。**頭から全部読む**（Drive の写しは飛び飛びに読むと壊れて見える）。"""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()
