"""学習の窓の調べの入力を、**Storage を読むだけで**手元に写す（`docs/261219_PLAN_memory.md` §5.1）。

**Colab に秘密を置かない**（MEM-03）。Storage を読めるのは手元（`.env`）だけである。
Colab は、利用者の Google Drive に置いた写しを読む。ここには、写しを作る口（`export`）と、
写しが壊れていないことを確かめる口（`verify`）がある。

**並べ方は `--local` と同じ**（`jobs/climate.read_bytes`）。`gbfs-parquet` のパスを、
そのまま根の下に置く（`features/date=…/part.parquet`、`profiles/date=…/{daily,profile}.parquet`）。
森の成果物は、バケットの名前を頭に付けて置く（`models/lightgbm/….json.gz`）。

**書くのは手元のファイルだけ。** Storage にも DB にも書かない。読み出しは
`SupabaseIo.download`（GET）だけを通る。

**マニフェスト**（`manifest.json`）に、ファイルごとの大きさ・SHA-256・行数を書く。Colab は
写したあとで `verify` を通し、1 つでも違えば走らせない（§4.7）。

**途中で止まっても、やり直せる。** 1 ファイルずつ一時ファイルに書いてから名前を変えるので、
在るファイルは書き終わったものである。やり直すと、在るファイルは読み直して数えるだけにする。

使い方（環境変数は `.env` から読み込んでから）:

    set -a; . ./.env; set +a
    cd apps/ml
    ./.venv/bin/python -m bikechance_ml.analysis.mirror export \\
        --from 2026-09-07 --to 2026-12-18 \\
        --profiles 2026-11-19,2026-12-03,2026-12-05,2026-12-10 \\
        --forest lgbm-v1-20261205 --out .cache/study-261219
    ./.venv/bin/python -m bikechance_ml.analysis.mirror verify --root .cache/study-261219
"""

import argparse
import hashlib
import io
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final, Protocol

import pyarrow.parquet as pq

from bikechance_ml.config import read_storage_config
from bikechance_ml.features import profile
from bikechance_ml.features.grid import features_path, profile_path
from bikechance_ml.io.supabase import PARQUET_BUCKET, open_storage

# マニフェストの名前（**根の直下**に置き、写しといっしょに運ぶ）は、登録の道と同じ 1 つ
from bikechance_ml.jobs.provenance import MANIFEST_NAME
from bikechance_ml.jobs.window import days_between
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models.registry import MODEL_BUCKET, local_path

#: マニフェストの書式の版。欄を変えたら上げる。
MANIFEST_FORMAT: Final[int] = 1

#: 書きかけのファイルに付ける印。**名前を変えるまでは、在っても数えない。**
PARTIAL_SUFFIX: Final[str] = ".partial"

#: 大きさを人に見せる単位。
BYTES_PER_MB: Final[int] = 1_000_000


class Downloads(Protocol):
    """Storage を読む口だけ（`SupabaseIo.download`）。**書く口を持たない。**"""

    def download(self, bucket: str, path: str) -> bytes | None: ...


class MissingRequiredError(RuntimeError):
    """無くてはならないもの（プロファイルの版・森）が Storage に無い。**写しを使わせない。**"""


class NotAForestError(RuntimeError):
    """森として読めない、または版の名前が違う。**別の森と比べない。**"""


@dataclass(frozen=True)
class Wanted:
    """写すもの 1 つ。"""

    bucket: str
    #: バケットの中のパス
    path: str
    #: 無くてよいか。**学習サンプルと日次は、無い日を飛ばす**（収集の欠損を補わない）
    optional: bool

    @property
    def local(self) -> str:
        """根からのパス。**`gbfs-parquet` はそのまま**（`--local` の規約）、森は頭にバケット
        （`models/registry.local_path`。当てはめの `--compare-forests` が同じ並びで読む）。"""
        return self.path if self.bucket == PARQUET_BUCKET else local_path(self.path)


@dataclass(frozen=True)
class Entry:
    """写したもの 1 つ。**Colab はこれと突き合わせる。**"""

    path: str
    bucket: str
    source_path: str
    size_bytes: int
    sha256: str
    #: Parquet の行数（メタデータから）。Parquet でなければ `None`
    rows: int | None


@dataclass(frozen=True)
class Manifest:
    """写しの目録。**秘密も URL も入れない**（入るのはパスと数だけ）。"""

    format: int
    created_at: str
    request: dict[str, object]
    entries: tuple[Entry, ...]
    #: 無かった（無くてよい）もの。**黙って落とさず、ここに残す**
    missing: tuple[str, ...]


# ── 何を写すか ────────────────────────────────────────────────
def wanted_for(
    first: date, last: date, profiles: Sequence[date], forest: str | None
) -> tuple[Wanted, ...]:
    """学習サンプルと日次は `first`〜`last` の毎日、プロファイルの版は名指しの日、森は 1 つ。"""
    days = days_between(first, last)
    samples = [Wanted(PARQUET_BUCKET, features_path(day), optional=True) for day in days]
    dailies = [
        Wanted(PARQUET_BUCKET, profile_path(day, profile.DAILY_NAME), optional=True) for day in days
    ]
    versions = [
        Wanted(PARQUET_BUCKET, profile_path(day, profile.PROFILE_NAME), optional=False)
        for day in sorted(set(profiles))
    ]
    forests = [] if forest is None else [forest_wanted(forest)]
    return (*samples, *dailies, *versions, *forests)


def forest_wanted(version: str) -> Wanted:
    """森の成果物。**パスは版で決まる**（`models/artifact.artifact_path`）。"""
    return Wanted(MODEL_BUCKET, lightgbm_artifact.artifact_path(version), optional=False)


# ── 写す ──────────────────────────────────────────────────────
def export(source: Downloads, wanted: Sequence[Wanted], root: Path) -> Manifest:
    """1 つずつ写して目録を作る。**無くてはならないものが無ければ止める。**"""
    entries: list[Entry] = []
    missing: list[str] = []
    for one in wanted:
        found = fetch(source, one, root)
        if found is None:
            refuse_missing(one)
            missing.append(one.local)
            continue
        entries.append(found)
    return Manifest(MANIFEST_FORMAT, _now(), {}, tuple(entries), tuple(missing))


def fetch(source: Downloads, one: Wanted, root: Path) -> Entry | None:
    """在れば数えるだけ、無ければ取って書く。**Storage にも無ければ `None`。**"""
    target = root / one.local
    if target.exists():
        return entry_of(one, target.read_bytes())
    body = source.download(one.bucket, one.path)
    if body is None:
        return None
    write_atomically(target, body)
    found = entry_of(one, body)
    print(f"{one.local}  {found.size_bytes / BYTES_PER_MB:.1f} MB", file=sys.stderr, flush=True)
    return found


def refuse_missing(one: Wanted) -> None:
    """**無くてはならないものが無ければ止める。** 写しが欠けたまま Colab で走らせない。"""
    if not one.optional:
        raise MissingRequiredError(f"{one.bucket} に {one.path} がありません")


def entry_of(one: Wanted, body: bytes) -> Entry:
    """バイト列の素性。**森は読めること・版の名前まで確かめる。**"""
    if one.bucket == MODEL_BUCKET:
        refuse_not_forest(one, body)
    return Entry(
        path=one.local,
        bucket=one.bucket,
        source_path=one.path,
        size_bytes=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
        rows=parquet_rows(body) if one.path.endswith(".parquet") else None,
    )


def refuse_not_forest(one: Wanted, body: bytes) -> None:
    """**配る側と同じ読み方で読む**（`from_bytes` が書式と列を照合する）。版の名前も見る。"""
    read = lightgbm_artifact.from_bytes(body)
    if lightgbm_artifact.artifact_path(read.model_version) != one.path:
        raise NotAForestError(f"{one.path} の中身は {read.model_version} です")


def parquet_rows(body: bytes) -> int:
    """Parquet の行数。**メタデータだけ読む**（表は開かない）。"""
    return int(pq.ParquetFile(io.BytesIO(body)).metadata.num_rows)


def write_atomically(target: Path, body: bytes) -> None:
    """一時ファイルに書いてから名前を変える。**在るファイルは書き終わったもの。**"""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + PARTIAL_SUFFIX)
    partial.write_bytes(body)
    partial.replace(target)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ── 目録 ──────────────────────────────────────────────────────
def to_json(manifest: Manifest) -> str:
    return json.dumps(asdict(manifest), ensure_ascii=False, indent=1) + "\n"


def from_json(text: str) -> Manifest:
    """目録を読む。**書式の版が違えば止める**（欄の意味が変わっているかもしれない）。"""
    document = json.loads(text)
    if document["format"] != MANIFEST_FORMAT:
        raise ValueError(f"マニフェストの書式が違います: {document['format']}")
    return Manifest(
        format=document["format"],
        created_at=document["created_at"],
        request=document["request"],
        entries=tuple(Entry(**one) for one in document["entries"]),
        missing=tuple(document["missing"]),
    )


def summary(manifest: Manifest) -> str:
    """1 行の要約。"""
    total = sum(one.size_bytes for one in manifest.entries)
    return (
        f"{len(manifest.entries)} ファイル・{total / BYTES_PER_MB:,.1f} MB"
        f"（無かったもの {len(manifest.missing)}）"
    )


# ── 確かめる ──────────────────────────────────────────────────
def verify(root: Path) -> tuple[str, ...]:
    """目録と突き合わせる。**違うものを全部**返す（最初の 1 つで止めない）。"""
    manifest = from_json((root / MANIFEST_NAME).read_text(encoding="utf-8"))
    found = (problem_of(root, one) for one in manifest.entries)
    return tuple(one for one in found if one is not None)


def problem_of(root: Path, entry: Entry) -> str | None:
    """1 つのファイルの食い違い。**無ければ `None`。**"""
    target = root / entry.path
    if not target.exists():
        return f"{entry.path}：ありません"
    body = target.read_bytes()
    if len(body) != entry.size_bytes:
        return f"{entry.path}：大きさが違います（{len(body):,} / 目録 {entry.size_bytes:,}）"
    if hashlib.sha256(body).hexdigest() != entry.sha256:
        return f"{entry.path}：SHA-256 が違います"
    return None


# ── 実行 ──────────────────────────────────────────────────────
def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="学習の窓の調べの入力を手元に写す（読むだけ）")
    commands = parser.add_subparsers(dest="command", required=True)
    out = commands.add_parser("export", help="Storage から写す（Storage には書かない）")
    out.add_argument("--from", dest="start", required=True, help="最初の日（JST。含む）")
    out.add_argument("--to", dest="end", required=True, help="最後の日（JST。含む）")
    out.add_argument("--profiles", default="", help="プロファイルの版の日（カンマで並べる）")
    out.add_argument("--forest", default=None, help="森の版（lgbm-v1-…）。比べるために写す")
    out.add_argument("--out", required=True, help="写す先（根）")
    check = commands.add_parser("verify", help="写しを目録と突き合わせる")
    check.add_argument("--root", required=True, help="写しの根（manifest.json がある所）")
    return parser.parse_args(argv)


def _days(text: str) -> tuple[date, ...]:
    return tuple(date.fromisoformat(one.strip()) for one in text.split(",") if one.strip())


def run_export(options: argparse.Namespace) -> int:
    """写して目録を書く。**目録は最後に書く**（途中で止まったら目録は無い）。"""
    root = Path(options.out)
    first, last = date.fromisoformat(options.start), date.fromisoformat(options.end)
    wanted = wanted_for(first, last, _days(options.profiles), options.forest)
    with open_storage(read_storage_config()) as source:
        made = export(source, wanted, root)
    request = {key: getattr(options, key) for key in ("start", "end", "profiles", "forest")}
    manifest = Manifest(made.format, made.created_at, request, made.entries, made.missing)
    write_atomically(root / MANIFEST_NAME, to_json(manifest).encode())
    print(summary(manifest))
    return 0


def run_verify(options: argparse.Namespace) -> int:
    """突き合わせる。**1 つでも違えば 1 を返す**（Colab はそこで止まる）。"""
    problems = verify(Path(options.root))
    for one in problems:
        print(one, file=sys.stderr)
    print("写しは目録と一致しました" if not problems else f"食い違い {len(problems)} 件")
    return 0 if not problems else 1


def run(argv: Sequence[str] | None = None) -> int:
    options = _arguments(argv)
    return run_export(options) if options.command == "export" else run_verify(options)


if __name__ == "__main__":
    raise SystemExit(run())
