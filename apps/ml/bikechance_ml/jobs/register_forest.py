"""Colab で当てはめた入賞の森を、**手元の Mac が照らしてから**置いて登録する（E3・D-56）。

    # 照らすだけ（どこにも書かない。秘密も読まない）
    python -m bikechance_ml.jobs.register_forest --dir <Drive>/placing/P/G4- \\
        --manifest <Drive>/data/manifest.json
    # 照らして、森と門の表を置き、candidate で登録する（カードは docs/model_cards/ に写す）
    python -m bikechance_ml.jobs.register_forest ... --upload --register

**秘密を Colab に置かない**（計画 `docs/261219_PLAN_memory.md` の §5.1）ので、Colab は Drive に
書くだけで、Storage と登録簿に書くのはここである。**置く前に照らす**（全部を出し、1 つでも
違えば何も書かない）：

  1. **ファイル**：森・門の表・カードのバイト列が、封筒（`registration.json`）の SHA-256 と同じ
  2. **森**：版・特徴量の版・学習日・置き場所が本文と同じ。**作りが既定**（`PARAMS` と版の決まりの
     足した単調制約）で、**特徴量の版が置ける**（このコードで）
  3. **門の表**：その森の SHA-256 を持つ（`refuse_other_forest`）。本文の `metrics.gates` が表と森の
     SHA-256 を持つ
  4. **本文**：candidate の森で、カードの場所が `docs/model_cards/<版>.md`
  5. **コード**：当てはめたコードの SHA が **main の歴史に在り**、作業中の変更が無かった
  6. **データ**：読んだ写しの目録が手元の目録と同じバイト列で、本文の日ごとの学習サンプルの
     SHA-256・行数が目録と一致

**書く前に止まる所は、書く前に確かめる**（`refuse_before_writing`）：配信中の名前・**登録せずに
置き換える登録済みの版**・違う中身のカード。1 つ書いてから止まると、Storage の森と登録簿と
カードが食い違う（同じ日の当てはめ直しは同じ版の名前になり、バイト列だけが違う）。

**昇格はしない。** candidate で登録するだけで、shadow・active に上げるのは人が psql から
（CLAUDE.md §6、契約 39）。
"""

import argparse
import hashlib
import sys
import zlib
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final, Protocol

from bikechance_ml.analysis import mirror
from bikechance_ml.config import MissingConfigError, read_storage_config
from bikechance_ml.features import feature_sets
from bikechance_ml.features.grid import features_path
from bikechance_ml.io.supabase import SupabaseError, SupabaseIo, open_storage
from bikechance_ml.jobs import provenance
from bikechance_ml.jobs.cards import repo_root
from bikechance_ml.jobs.fit_lightgbm import ADDED_MONOTONE_PARAM, PARAMS
from bikechance_ml.json_shape import ShapeError, as_dict
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models import gates as gate_tables
from bikechance_ml.models import registration, registry
from bikechance_ml.models.registry import LIGHTGBM_KIND

#: 登録できる状態（**candidate だけ**。0038 の RPC も active を弾く）。
CANDIDATE_STATUS: Final[str] = "candidate"

#: main に無いときの添え書き。**照らすのは手元の `origin/main`**（取りに行かない）ので、古ければ
#: main に在るコードでも「無い」になる——そのときは取り直してから照らし直す。
NOT_ON_MAIN_HINT: Final[str] = "（手元の origin/main が古いなら git fetch origin の後に照らし直す）"

#: 登録できずに止まる例外（読めない・照らして違う・配信中の名前・Storage と登録簿の失敗・
#: 秘密の欠け）。**どれも文言に秘密を含まない**（`SupabaseError` は段と状態だけ）。
_STOPPED: Final = (
    OSError,
    MissingConfigError,
    SupabaseError,
    registry.ServingVersionError,
)

#: 森・門の表を読めないときに出うる例外（gzip・壊れた deflate・文字・JSON・欄の欠けと形の違い・
#: 特徴量の作り方の食い違い）。**Drive から来たバイト列なので、どれも「読めない」にする。**
_UNREADABLE: Final = (
    OSError,
    EOFError,
    zlib.error,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    lightgbm_artifact.ArtifactMismatchError,
)


class RegisterError(RuntimeError):
    """照らせない・置けない。**何も書かない。**"""


class PlacesModels(registry.PutsModels, Protocol):
    """置いて登録する口（`SupabaseIo` が持つ）。**昇格する口は持たない。**"""

    def register_model_version(self, row: Mapping[str, object]) -> str: ...


@dataclass(frozen=True)
class Placed:
    """置く回の書き出し（Drive から読んだバイト列そのもの）。"""

    envelope: registration.Envelope
    artifact: bytes
    gates: bytes
    card: bytes


# ── 照らす（純粋）────────────────────────────────────────────
def problems_of(placed: Placed, manifest: bytes, on_main: bool) -> tuple[str, ...]:
    """照らした食い違い。**全部を返す**（最初の 1 つで止めない）。空なら置ける。"""
    return (
        *file_problems(placed),
        *artifact_problems(placed),
        *gate_problems(placed),
        *body_problems(placed.envelope),
        *code_problems(placed.envelope, on_main),
        *data_problems(placed.envelope, manifest),
    )


def file_problems(placed: Placed) -> list[str]:
    """**読んだバイト列が、封筒に書いた SHA-256 と大きさに一致するか**（Drive の写しの確かめ）。"""
    actual = {"artifact": placed.artifact, "gates": placed.gates, "card": placed.card}
    return [
        f"{name} のバイト列が封筒と違います"
        for name, body in actual.items()
        if registration.facts_of(body) != placed.envelope.files[name]
    ]


def artifact_problems(placed: Placed) -> list[str]:
    """森の版・特徴量の版・学習日・置き場所が本文と同じで、**作りが既定**か。"""
    try:
        artifact = lightgbm_artifact.from_bytes(placed.artifact)
    except _UNREADABLE as error:
        return [f"森を読めません: {type(error).__name__}: {error}"]
    body = placed.envelope.body
    pairs = {
        "model_version": (artifact.model_version, placed.envelope.model_version),
        "feature_set": (artifact.feature_set, body.get("feature_set")),
        "train_days": (list(artifact.train_days), body.get("train_days")),
        "artifact_path": (
            lightgbm_artifact.artifact_path(artifact.model_version),
            body.get("artifact_path"),
        ),
    }
    wrong = [
        f"森の {key} が本文と違います" for key, (ours, theirs) in pairs.items() if ours != theirs
    ]
    return [*wrong, *build_problems(artifact)]


def build_problems(artifact: lightgbm_artifact.LightGbmArtifact) -> list[str]:
    """**既定の作りで、置ける版か**（置く回が通るのは既定の作りだけ。`refuse_tuning_when_placing`）。"""
    try:
        chosen = feature_sets.feature_set(artifact.feature_set)
    except feature_sets.UnknownFeatureSetError as error:
        return [str(error)]
    rule = {} if chosen.added_monotone is None else {ADDED_MONOTONE_PARAM: chosen.added_monotone}
    expected = {**PARAMS, **rule}
    wrong = sorted(key for key, value in expected.items() if artifact.params.get(key) != value)
    problems = [f"森の作りが既定と違います: {', '.join(wrong)}"] if wrong else []
    if not chosen.placeable:
        problems.append(f"特徴量の版 {chosen.name} は、このコードではまだ置けません")
    return problems


def gate_problems(placed: Placed) -> list[str]:
    """門の表が**その森と組**で、本文の `metrics.gates` が表と森の SHA-256 を持つか。"""
    try:
        table = gate_tables.from_bytes(placed.gates)
        gate_tables.refuse_other_forest(table, placed.artifact)
        recorded = _dig(placed.envelope.body, "metrics", "gates")
    except (*_UNREADABLE, ShapeError) as error:
        return [f"門の表を照らせません: {type(error).__name__}: {error}"]
    pairs = {
        "版": (table.model_version, placed.envelope.model_version),
        "SHA-256": (_sha256(placed.gates), recorded.get("sha256")),
        "森の SHA-256": (_sha256(placed.artifact), recorded.get("artifact_sha256")),
    }
    return [
        f"門の表の{key}が本文と違います" for key, (ours, theirs) in pairs.items() if ours != theirs
    ]


def body_problems(envelope: registration.Envelope) -> list[str]:
    """**candidate の森**で、カードの場所がリポジトリの中（`docs/model_cards/<版>.md`）か。"""
    version = envelope.model_version
    expected = {
        "model_version": version,
        "kind": LIGHTGBM_KIND,
        "status": CANDIDATE_STATUS,
        "card_path": registration.card_path_of(version),
    }
    return [
        f"本文の {key} が違います（{envelope.body.get(key)!r}）"
        for key, value in expected.items()
        if envelope.body.get(key) != value
    ]


def code_problems(envelope: registration.Envelope, on_main: bool) -> list[str]:
    """当てはめたコードが **main の歴史に在り、作業中の変更が無かった**か。"""
    if envelope.code_sha is None:
        return ["当てはめたコードの SHA がありません（素性の分からない森は登録しない）"]
    short = envelope.code_sha[: provenance.SHORT_SHA_CHARS]
    missing = f"当てはめたコード {short} が main にありません{NOT_ON_MAIN_HINT}"
    problems = [] if on_main else [missing]
    if envelope.code_dirty is not False:
        problems.append("当てはめたコードに作業中の変更がありました（または分かりません）")
    return problems


def data_problems(envelope: registration.Envelope, manifest: bytes) -> list[str]:
    """**読んだ写しが手元の目録と同じか**、日ごとの学習サンプルが目録と一致するか。"""
    if envelope.manifest_sha256 != _sha256(manifest):
        return ["読んだ写しの目録が、手元の目録と違います（別の写しから当てはめた）"]
    try:
        entries = {one.path: one for one in mirror.from_json(manifest.decode()).entries}
        by_day = _dig(envelope.body, "metrics", "data", "by_day")
    except (ValueError, KeyError, TypeError) as error:
        return [f"データを照らせません: {type(error).__name__}: {error}"]
    if not by_day:
        return ["本文に日ごとの学習サンプルがありません"]
    return [
        f"{day} の学習サンプルが目録と違います"
        for day, recorded in sorted(by_day.items())
        if not _same_sample(entries.get(features_path(date.fromisoformat(day))), recorded)
    ]


def _same_sample(entry: mirror.Entry | None, recorded: object) -> bool:
    if entry is None or not isinstance(recorded, Mapping):
        return False
    return entry.sha256 == recorded.get("sha256") and entry.rows == recorded.get("rows")


def _dig(body: Mapping[str, object], *keys: str) -> dict[str, object]:
    """入れ子の対応表を辿る。**形が違えば `ShapeError`**（呼ぶ側が食い違いにする）。"""
    found = dict(body)
    for key in keys:
        found = as_dict(found.get(key), key)
    return found


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


# ── 読む・置く（副作用）──────────────────────────────────────
def read_placed(root: Path) -> Placed:
    """置く回の書き出しを読む（`analysis/study_arms.RunPaths` と同じ名前）。"""
    text = (root / registration.REGISTRATION_FILE).read_text(encoding="utf-8")
    return Placed(
        envelope=registration.from_json(text),
        artifact=(root / registration.ARTIFACT_FILE).read_bytes(),
        gates=(root / registration.GATES_FILE).read_bytes(),
        card=(root / registration.CARD_FILE).read_bytes(),
    )


def card_target(envelope: registration.Envelope, start: Path) -> Path:
    """カードを写す先（**リポジトリの根**から `docs/model_cards/<版>.md`）。"""
    root = repo_root(start)
    if root is None:
        raise RegisterError("リポジトリの根が見つかりません（カードを写せない）")
    return root / registration.card_path_of(envelope.model_version)


def refuse_other_card(placed: Placed, target: Path) -> None:
    """**違う中身のカードが既に在れば止める**（黙って上書きしない）。同じ中身なら通す（やり直し）。"""
    if target.exists() and target.read_bytes() != placed.card:
        raise RegisterError(f"違う中身のカードが既にあります: {target.name}")


def write_card(placed: Placed, target: Path) -> None:
    """カードを写す（**違う中身のカードには上書きしない**）。"""
    refuse_other_card(placed, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(placed.card)
    print(f"モデルカードを写しました: {target}", file=sys.stderr)


def refuse_before_writing(storage: registry.FindsModels, placed: Placed, card: Path | None) -> None:
    """**書く前に止まる所を、書く前に確かめる**：配信中の名前（W6-19）・登録せずに置き換える
    登録済みの版（`--upload` だけの回）・違う中身のカード。"""
    version = placed.envelope.model_version
    registry.refuse_serving(storage, version)
    if card is None and storage.find_model(version) is not None:
        raise RegisterError(
            f"{version} は登録済みです。置き直すなら --register と一緒に（登録簿とカードも揃える）"
        )
    if card is not None:
        refuse_other_card(placed, card)


def place(storage: PlacesModels, placed: Placed, card: Path | None) -> None:
    """**確かめてから、森 → 門の表 → カード → 登録の順**。置く直前にも登録簿を引く。"""
    refuse_before_writing(storage, placed, card)
    version = placed.envelope.model_version
    for path, body, content_type in _pieces(placed):
        registry.upload_artifact(storage, version, path, body, content_type)
    print(f"{version} の森と門の表を置きました", file=sys.stderr)
    if card is None:
        return
    write_card(placed, card)
    storage.register_model_version(placed.envelope.body)
    print(f"{version} を candidate で登録しました（昇格はしていない）", file=sys.stderr)


def _pieces(placed: Placed) -> tuple[tuple[str, bytes, str], ...]:
    """置く 2 つ（場所・バイト列・種類）。**森が先**（門の表は森の SHA-256 を持つ）。"""
    version = placed.envelope.model_version
    return (
        (lightgbm_artifact.artifact_path(version), placed.artifact, lightgbm_artifact.CONTENT_TYPE),
        (gate_tables.gates_path(version), placed.gates, gate_tables.CONTENT_TYPE),
    )


# ── 実行 ──────────────────────────────────────────────────────
def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Colab で当てはめた森を照らして置く（E3・D-56）")
    parser.add_argument("--dir", required=True, help="置く回の書き出し（registration.json の場所）")
    parser.add_argument("--manifest", required=True, help="手元で書き出した写しの目録")
    parser.add_argument(
        "--main", default="origin/main", help="コードが在るべき歴史（既定 origin/main）"
    )
    parser.add_argument("--upload", action="store_true", help="森と門の表を Storage に置く")
    parser.add_argument(
        "--register",
        action="store_true",
        help="カードを docs/model_cards/ に写し、candidate で登録する（--upload が要る）",
    )
    options = parser.parse_args(argv)
    if options.register and not options.upload:
        parser.error("--register は --upload と一緒に使います（置いていない成果物を登録しない）")
    return options


def storage_for(options: argparse.Namespace) -> AbstractContextManager[SupabaseIo | None]:
    """**置くときだけ Storage を開く。** 照らすだけなら秘密を読まない。"""
    if not options.upload:
        return nullcontext(None)
    return open_storage(read_storage_config())


def checked(options: argparse.Namespace) -> Placed:
    """読んで照らす。**1 つでも違えば `RegisterError`**（食い違いは全部、標準エラーに出す）。"""
    placed = read_placed(Path(options.dir))
    manifest = Path(options.manifest).read_bytes()
    sha = placed.envelope.code_sha
    on_main = sha is not None and provenance.on_main(sha, main=options.main)
    problems = problems_of(placed, manifest, on_main)
    for one in problems:
        print(f"食い違い: {one}", file=sys.stderr)
    if problems:
        raise RegisterError(f"{len(problems)} 件の食い違いがあるので、何も書きません")
    return placed


def run(argv: Sequence[str] | None = None) -> int:
    options = _arguments(argv)
    try:
        placed = checked(options)
        card = card_target(placed.envelope, Path.cwd()) if options.register else None
        with storage_for(options) as storage:
            if storage is not None:
                place(storage, placed, card)
    except (*_STOPPED, registration.RegistrationError, RegisterError) as error:
        print(f"登録できません: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(f"{placed.envelope.model_version}：照らした（食い違いなし）。{_done(options)}")
    return 0


def _done(options: argparse.Namespace) -> str:
    if options.register:
        return "置いて candidate で登録した"
    return "置いた（登録はしていない）" if options.upload else "どこにも書いていない"


if __name__ == "__main__":
    raise SystemExit(run())
