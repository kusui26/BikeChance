"""Colab で当てはめた森の**登録の本文の封筒**（計画の E3、開発プランの D-56）。

**秘密を Colab に置かない**（計画の §5.1）。Colab は森・門の表・モデルカードと、この封筒を Drive に
書くだけで、Storage と登録簿に書くのは手元の Mac である。封筒は、Mac が**登録の前に照らす**材料を
1 つにまとめる：

  * `body`：`register_model_version` に渡す本文（`fit_lightgbm.to_registration`。candidate だけ）
  * `files`：森・門の表・カードのバイト列の SHA-256 と大きさ（Drive から写したものと突き合わせる）
  * `code`：当てはめたコードの git の SHA と、作業中の変更の有無（**main に在る SHA だけ通す**）
  * `data`：読んだ写しの目録（`manifest.json`）の SHA-256（手元で書き出した目録と突き合わせる）

**ここは純粋である**（形を決めて読み書きするだけ）。照らすのは `jobs/register_forest.py`。
書く側と読む側が同じ `to_json`・`from_json` を通るので、片方だけ形を変える道が無い。
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from bikechance_ml.json_shape import ShapeError, as_bool, as_dict, as_int, as_str

#: 封筒の書式の版。**欄を変えたら上げる。**
FORMAT: Final[int] = 1

#: 中身の種類（ほかの JSON と取り違えないための印）。
KIND: Final[str] = "lightgbm-registration"

#: 置く回が書くファイルの名前。**登録の口はこの名前で探す**（`study_arms.RunPaths` も同じ）。
ARTIFACT_FILE: Final[str] = "artifact.json.gz"
GATES_FILE: Final[str] = "gates.json.gz"
CARD_FILE: Final[str] = "card.md"
REGISTRATION_FILE: Final[str] = "registration.json"

#: `files` の鍵（照らすファイル）。
FILE_KEYS: Final[tuple[str, ...]] = ("artifact", "gates", "card")

#: モデルカードを置くリポジトリの中の場所（登録簿の `card_path`。手元の Mac がここへ写す）。
CARD_DIR: Final[str] = "docs/model_cards"


class RegistrationError(ValueError):
    """封筒が読めない、または形が違う。**登録しない。**"""


@dataclass(frozen=True)
class FileFacts:
    """1 つのファイルのバイト列の素性。"""

    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class Envelope:
    """登録の本文の封筒。**`body` は登録簿にそのまま渡す**（照らした後で）。"""

    model_version: str
    body: Mapping[str, object]
    files: Mapping[str, FileFacts]
    #: 当てはめたコードの git の SHA（取れなければ `None`）と、作業中の変更があったか
    code_sha: str | None
    code_dirty: bool | None
    #: 読んだ写しの目録（`manifest.json`）の SHA-256。写しから読んでいなければ `None`
    manifest_sha256: str | None
    software: Mapping[str, str]
    written_at: str


def card_path_of(model_version: str) -> str:
    """登録簿の `card_path`（リポジトリの根からの相対）。**Colab の書き出し先ではない。**"""
    return f"{CARD_DIR}/{model_version}.md"


def facts_of(body: bytes) -> FileFacts:
    return FileFacts(sha256=hashlib.sha256(body).hexdigest(), size_bytes=len(body))


def to_json(envelope: Envelope) -> str:
    """JSON にする。**鍵を並べ、人が読める形で書く**（同じ封筒からは同じ文字列）。"""
    document = {
        "format": FORMAT,
        "kind": KIND,
        "model_version": envelope.model_version,
        "body": dict(envelope.body),
        "files": {name: _facts_json(one) for name, one in envelope.files.items()},
        "code": {"sha": envelope.code_sha, "dirty": envelope.code_dirty},
        "data": {"manifest_sha256": envelope.manifest_sha256},
        "software": dict(envelope.software),
        "written_at": envelope.written_at,
    }
    return json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def _facts_json(one: FileFacts) -> dict[str, object]:
    return {"sha256": one.sha256, "bytes": one.size_bytes}


def from_json(text: str) -> Envelope:
    """封筒を読む。**種類・書式・欄の形を確かめる**（違えば `RegistrationError`）。"""
    try:
        document = as_dict(json.loads(text), "封筒")
        _refuse_other_kind(document)
        return _envelope_of(document)
    except (ShapeError, json.JSONDecodeError, KeyError) as error:
        raise RegistrationError(f"登録の本文の封筒を読めません: {error}") from error


def _refuse_other_kind(document: Mapping[str, object]) -> None:
    if document.get("kind") != KIND:
        raise RegistrationError(f"登録の本文の封筒ではありません（kind = {document.get('kind')}）")
    if as_int(document["format"], "format") != FORMAT:
        raise RegistrationError(f"封筒の書式 {document['format']} は読めません")


def _envelope_of(document: Mapping[str, object]) -> Envelope:
    code = as_dict(document["code"], "code")
    return Envelope(
        model_version=as_str(document["model_version"], "model_version"),
        body=as_dict(document["body"], "body"),
        files=_files_of(as_dict(document["files"], "files")),
        code_sha=_optional_str(code["sha"], "code.sha"),
        code_dirty=None if code["dirty"] is None else as_bool(code["dirty"], "code.dirty"),
        manifest_sha256=_optional_str(
            as_dict(document["data"], "data")["manifest_sha256"], "data.manifest_sha256"
        ),
        software={k: as_str(v, "software") for k, v in as_dict(document["software"], "s").items()},
        written_at=as_str(document["written_at"], "written_at"),
    )


def _files_of(files: Mapping[str, object]) -> dict[str, FileFacts]:
    """`files` の 3 つ。**欠けていれば止める**（照らせないファイルを登録しない）。"""
    found: dict[str, FileFacts] = {}
    for name in FILE_KEYS:
        one = as_dict(files[name], f"files.{name}")
        found[name] = FileFacts(
            sha256=as_str(one["sha256"], f"files.{name}.sha256"),
            size_bytes=as_int(one["bytes"], f"files.{name}.bytes"),
        )
    return found


def _optional_str(value: object, where: str) -> str | None:
    return None if value is None else as_str(value, where)
