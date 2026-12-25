"""Colab で当てはめた森を、手元の Mac が照らしてから置いて登録する（E3・D-56）。

**照らす 6 つ**（ファイル・森・門の表・本文・コード・データ）が、それぞれ 1 か所の食い違いを
見つけること、**1 つでも違えば何も書かない**こと、置く順（森 → 門の表 → カード → 登録）を見る。
**書く前に止まる所（配信中の名前・登録済みの版の置き換え・違う中身のカード）は、1 つも書かずに
止まる**ことも見る。封筒は本物の当てはめの書き出し（`fit_lightgbm.write_outputs`）から作る。
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Final

import pytest

from bikechance_ml.analysis import mirror
from bikechance_ml.features.grid import features_path
from bikechance_ml.io.supabase import PARQUET_BUCKET
from bikechance_ml.jobs import fit_lightgbm as fit
from bikechance_ml.jobs import provenance
from bikechance_ml.jobs import register_forest as job
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models import gates as gate_tables
from bikechance_ml.models import registration, registry
from tests.test_fit_lightgbm import PRINTS, VERSION, _made

#: 当てはめたコード（main に在る、変更の無い clone の SHA の代わり）。
SHA: Final[str] = "c" * 40

#: gzip の頭の後ろが壊れた deflate（読むと `zlib.error`。OSError でも ValueError でもない）。
CORRUPT_DEFLATE: Final[bytes] = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff\xff\xff\xff\xff"


def _manifest(prints: dict[str, tuple[int, str]] | None = None) -> bytes:
    """手元で書き出した写しの目録（**本文の日ごとの学習サンプルと同じ SHA-256・行数**）。"""
    found = prints or {day.isoformat(): (one.rows, one.sha256) for day, one in PRINTS.items()}
    entries = tuple(
        mirror.Entry(
            path=features_path(date.fromisoformat(day)),
            bucket=PARQUET_BUCKET,
            source_path=features_path(date.fromisoformat(day)),
            size_bytes=1,
            sha256=sha,
            rows=rows,
        )
        for day, (rows, sha) in found.items()
    )
    made = mirror.Manifest(mirror.MANIFEST_FORMAT, "2026-12-29T00:00:00+00:00", {}, entries, ())
    return mirror.to_json(made).encode()


def _placing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, bytes]:
    """**本物の書き出しの口で**、置く回のファイルと封筒を書く（Colab の置く回の代わり）。"""
    local = tmp_path / "data"
    local.mkdir()
    manifest = _manifest()
    (local / provenance.MANIFEST_NAME).write_bytes(manifest)
    monkeypatch.setattr(provenance, "code_state", lambda: provenance.CodeState(SHA, False))
    out = tmp_path / "placing"
    outputs = fit.Outputs(
        out=str(out / registration.ARTIFACT_FILE),
        gates=str(out / registration.GATES_FILE),
        report=None,
        card=str(out / registration.CARD_FILE),
        registration=str(out / registration.REGISTRATION_FILE),
    )
    fit.write_outputs(outputs, _made(chosen=True), local)
    return out, manifest


def test_the_envelope_carries_what_the_mac_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**封筒は本文・ファイルの素性・コード・データの目録を持つ**（照らす材料を 1 つに）。"""
    out, manifest = _placing(tmp_path, monkeypatch)
    envelope = registration.from_json((out / registration.REGISTRATION_FILE).read_text("utf-8"))
    assert envelope.model_version == VERSION
    assert envelope.body["status"] == "candidate"
    assert envelope.body["card_path"] == f"docs/model_cards/{VERSION}.md", "Colab の場所ではない"
    for name, file in (("artifact", "artifact.json.gz"), ("gates", "gates.json.gz")):
        body = (out / file).read_bytes()
        assert envelope.files[name] == registration.FileFacts(_sha(body), len(body))
    assert (envelope.code_sha, envelope.code_dirty) == (SHA, False)
    assert envelope.manifest_sha256 == _sha(manifest)
    assert set(envelope.software) >= {"python", "lightgbm", "numpy", "pyarrow"}


def test_the_envelope_round_trips_and_refuses_other_json() -> None:
    """**書く口と読む口は同じ形**。種類・書式の違う JSON、欠けた欄は読まない。"""
    facts = registration.facts_of(b"x")
    envelope = registration.Envelope(
        VERSION, {"a": 1}, dict.fromkeys(registration.FILE_KEYS, facts), None, None, None, {}, "t"
    )
    assert registration.from_json(registration.to_json(envelope)) == envelope
    document = json.loads(registration.to_json(envelope))
    for broken in (
        {**document, "kind": "other"},
        {**document, "format": registration.FORMAT + 1},
        {**document, "files": {"artifact": document["files"]["artifact"]}},
    ):
        with pytest.raises(registration.RegistrationError):
            registration.from_json(json.dumps(broken))
    with pytest.raises(registration.RegistrationError):
        registration.from_json("not json")


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def test_a_faithful_placing_run_has_no_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, manifest = _placing(tmp_path, monkeypatch)
    assert job.problems_of(job.read_placed(out), manifest, on_main=True) == ()


# ── 1 か所ずつ変えて、見つけること ─────────────────────────────
def _other_params(placed: job.Placed, **params: object) -> bytes:
    """作りを変えた森（**種・葉の数**）。"""
    artifact = lightgbm_artifact.from_bytes(placed.artifact)
    return lightgbm_artifact.to_bytes(replace(artifact, params={**artifact.params, **params}))


def _other_forest(placed: job.Placed) -> bytes:
    """作りは同じで、**バイト列の違う森**（門の表が持つ SHA-256 と組にならない）。"""
    artifact = lightgbm_artifact.from_bytes(placed.artifact)
    return lightgbm_artifact.to_bytes(replace(artifact, created_at="2026-12-30T00:00:00+00:00"))


#: 封筒か書き出しの 1 か所を変える。
Tamper = Callable[[job.Placed], job.Placed]


def _with_body(placed: job.Placed, **fields: object) -> job.Placed:
    envelope = replace(placed.envelope, body={**placed.envelope.body, **fields})
    return replace(placed, envelope=envelope)


def _with_code(placed: job.Placed, sha: str | None, dirty: bool | None) -> job.Placed:
    envelope = replace(placed.envelope, code_sha=sha, code_dirty=dirty)
    return replace(placed, envelope=envelope)


def _with_manifest(placed: job.Placed, manifest_sha256: str) -> job.Placed:
    return replace(placed, envelope=replace(placed.envelope, manifest_sha256=manifest_sha256))


def _rehashed(placed: job.Placed, artifact: bytes) -> job.Placed:
    """森だけ差し替え、**封筒のファイルの素性は合わせる**（中身の照らしで見つけること）。"""
    files = {**placed.envelope.files, "artifact": registration.facts_of(artifact)}
    return replace(placed, artifact=artifact, envelope=replace(placed.envelope, files=files))


@pytest.mark.parametrize(
    ("tamper", "expected"),
    [
        pytest.param(
            lambda one: replace(one, card=b"changed"),
            "card のバイト列が封筒と違います",
            id="カード",
        ),
        pytest.param(
            lambda one: _rehashed(one, _other_params(one, seed=7)),
            "森の作りが既定と違います: seed",
            id="種を変えた森",
        ),
        pytest.param(
            lambda one: _rehashed(one, _other_params(one, num_leaves=255)),
            "森の作りが既定と違います: num_leaves",
            id="葉を変えた森",
        ),
        pytest.param(
            lambda one: _rehashed(one, _other_forest(one)),
            "門の表を照らせません",
            id="門の表と組でない森",
        ),
        pytest.param(
            lambda one: _rehashed(one, CORRUPT_DEFLATE),
            "森を読めません: error",
            id="壊れた deflate の森",
        ),
        pytest.param(
            lambda one: _with_body(one, status="active"), "本文の status が違います", id="active"
        ),
        pytest.param(
            lambda one: _with_body(one, card_path="/content/drive/x.md"),
            "本文の card_path が違います",
            id="カードの場所",
        ),
        pytest.param(
            lambda one: _with_body(one, train_days=["2026-09-08"]),
            "森の train_days が本文と違います",
            id="学習日",
        ),
        pytest.param(
            lambda one: _with_code(one, None, False),
            "当てはめたコードの SHA がありません",
            id="コードの SHA が無い",
        ),
        pytest.param(
            lambda one: _with_code(one, SHA, True),
            "作業中の変更がありました",
            id="変更のある clone",
        ),
        pytest.param(
            lambda one: _with_manifest(one, "0" * 64),
            "読んだ写しの目録が、手元の目録と違います",
            id="別の写し",
        ),
    ],
)
def test_each_check_finds_one_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tamper: Tamper,
    expected: str,
) -> None:
    out, manifest = _placing(tmp_path, monkeypatch)
    problems = job.problems_of(tamper(job.read_placed(out)), manifest, on_main=True)
    assert any(expected in one for one in problems), problems


def test_code_that_is_not_on_main_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, manifest = _placing(tmp_path, monkeypatch)
    problems = job.problems_of(job.read_placed(out), manifest, on_main=False)
    assert problems == (f"当てはめたコード {SHA[:12]} が main にありません{job.NOT_ON_MAIN_HINT}",)


def test_a_sample_that_differs_from_the_manifest_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**目録が同じでも、本文の日ごとの SHA-256 と食い違えば、その日を名指す。**"""
    out, _ = _placing(tmp_path, monkeypatch)
    placed = job.read_placed(out)
    first = min(PRINTS)
    prints = {day.isoformat(): (one.rows, one.sha256) for day, one in PRINTS.items()}
    other = _manifest({**prints, first.isoformat(): (prints[first.isoformat()][0], "f" * 64)})
    matched = _with_manifest(placed, _sha(other))
    assert job.problems_of(matched, other, on_main=True) == (
        f"{first.isoformat()} の学習サンプルが目録と違います",
    )


# ── 置く・登録する ────────────────────────────────────────────
@dataclass
class FakeModels:
    """置いて登録する口の代役。**何をどの順に呼んだか**を残す。"""

    status: str | None = None
    calls: list[tuple[str, str]] = field(default_factory=list)

    def find_model(self, model_version: str) -> registry.Registered | None:
        if self.status is None:
            return None
        return registry.Registered(model_version, registry.LIGHTGBM_KIND, "v4", "x", self.status)

    def upload(self, bucket: str, path: str, body: bytes, content_type: str) -> None:
        self.calls.append(("upload", path))

    def register_model_version(self, row: Mapping[str, object]) -> str:
        self.calls.append(("register", str(row["model_version"])))
        return str(row["model_version"])


def test_placing_puts_the_forest_then_the_gates_then_registers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**森 → 門の表 → カード → 登録の順**。カードはリポジトリの中に写す。"""
    out, _ = _placing(tmp_path, monkeypatch)
    placed = job.read_placed(out)
    models = FakeModels()
    card = tmp_path / "repo" / registration.card_path_of(VERSION)
    job.place(models, placed, card)
    assert models.calls == [
        ("upload", lightgbm_artifact.artifact_path(VERSION)),
        ("upload", gate_tables.gates_path(VERSION)),
        ("register", VERSION),
    ]
    assert card.read_bytes() == placed.card


@pytest.mark.parametrize("registering", [False, True], ids=["置くだけ", "登録まで"])
def test_a_serving_name_is_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, registering: bool
) -> None:
    """**配信中（active・shadow）の名前なら、1 つも置かない**（W6-19、契約 38）。"""
    out, _ = _placing(tmp_path, monkeypatch)
    models = FakeModels(status="active")
    card = tmp_path / "repo" / registration.card_path_of(VERSION) if registering else None
    with pytest.raises(registry.ServingVersionError):
        job.place(models, job.read_placed(out), card)
    assert models.calls == []
    assert card is None or not card.exists()


def test_a_different_card_is_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, _ = _placing(tmp_path, monkeypatch)
    placed = job.read_placed(out)
    card = tmp_path / "card.md"
    card.write_bytes(b"another card")
    with pytest.raises(job.RegisterError):
        job.write_card(placed, card)
    assert card.read_bytes() == b"another card"


def test_a_different_card_stops_before_anything_is_placed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**カードで止まるなら、森も門の表も置かない**（当てはめ直した同じ名前の森。置いてから
    止まると、Storage だけが新しい森になり、登録簿とカードが古い森を指したまま残る）。"""
    out, _ = _placing(tmp_path, monkeypatch)
    models = FakeModels(status="candidate")
    card = tmp_path / "card.md"
    card.write_bytes(b"the card of the first fit")
    with pytest.raises(job.RegisterError, match="違う中身のカード"):
        job.place(models, job.read_placed(out), card)
    assert models.calls == []
    assert card.read_bytes() == b"the card of the first fit"


def test_uploading_alone_does_not_replace_a_registered_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**登録済みの版を、登録せずに置き換えない**（`--upload` だけ。登録簿と Storage がずれる）。"""
    out, _ = _placing(tmp_path, monkeypatch)
    models = FakeModels(status="candidate")
    with pytest.raises(job.RegisterError, match="登録済み"):
        job.place(models, job.read_placed(out), None)
    assert models.calls == []


def test_uploading_alone_places_an_unregistered_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """登録の無い版なら、`--upload` だけで森と門の表を置く（登録はしない）。"""
    out, _ = _placing(tmp_path, monkeypatch)
    models = FakeModels()
    job.place(models, job.read_placed(out), None)
    assert models.calls == [
        ("upload", lightgbm_artifact.artifact_path(VERSION)),
        ("upload", gate_tables.gates_path(VERSION)),
    ]


def test_registering_again_with_the_same_card_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**同じ中身でやり直すのは通す**（登録の口が落ちた後に、もう 1 度回す。candidate のまま）。"""
    out, _ = _placing(tmp_path, monkeypatch)
    placed = job.read_placed(out)
    card = tmp_path / "repo" / registration.card_path_of(VERSION)
    job.place(FakeModels(), placed, card)
    again = FakeModels(status="candidate")
    job.place(again, placed, card)
    assert [name for name, _ in again.calls] == ["upload", "upload", "register"]


# ── 入り口 ────────────────────────────────────────────────────
def _argv(out: Path, manifest: Path, *extra: str) -> list[str]:
    return ["--dir", str(out), "--manifest", str(manifest), *extra]


def test_checking_only_reads_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**照らすだけなら Storage を開かない**（秘密を読まない）。食い違いが無ければ 0。"""
    out, manifest = _placing(tmp_path, monkeypatch)
    path = tmp_path / "manifest.json"
    path.write_bytes(manifest)
    monkeypatch.setattr(provenance, "on_main", lambda sha, cwd=None, main="origin/main": True)
    monkeypatch.setattr(job, "open_storage", _no_storage)
    assert job.run(_argv(out, path)) == 0
    assert "どこにも書いていない" in capsys.readouterr().out


def test_a_problem_stops_before_storage_is_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**1 つでも違えば何も書かない**（Storage も開かない）。食い違いは全部出す。"""
    out, manifest = _placing(tmp_path, monkeypatch)
    path = tmp_path / "manifest.json"
    path.write_bytes(manifest)
    (out / registration.CARD_FILE).write_bytes(b"changed")
    monkeypatch.setattr(provenance, "on_main", lambda sha, cwd=None, main="origin/main": False)
    monkeypatch.setattr(job, "open_storage", _no_storage)
    assert job.run(_argv(out, path, "--upload", "--register")) == 1
    err = capsys.readouterr().err
    assert "card のバイト列が封筒と違います" in err and "main にありません" in err
    assert "何も書きません" in err


def test_a_serving_name_stops_the_run_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**配信中の名前は、置く口が止める**（終了コード 1 と一文。例外の山を出さない）。"""
    out, manifest = _placing(tmp_path, monkeypatch)
    path = tmp_path / "manifest.json"
    path.write_bytes(manifest)
    models = FakeModels(status="shadow")
    monkeypatch.setattr(provenance, "on_main", lambda sha, cwd=None, main="origin/main": True)
    monkeypatch.setattr(job, "read_storage_config", lambda: None)
    monkeypatch.setattr(job, "open_storage", lambda config: nullcontext(models))
    assert job.run(_argv(out, path, "--upload")) == 1
    assert "登録できません: ServingVersionError" in capsys.readouterr().err
    assert models.calls == []


def test_registering_needs_uploading(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        job.run(_argv(Path("x"), Path("y"), "--register"))
    assert "--upload と一緒に" in capsys.readouterr().err


def test_a_missing_placing_run_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert job.run(_argv(tmp_path, tmp_path / "manifest.json")) == 1
    assert "登録できません" in capsys.readouterr().err


def _no_storage(*args: object) -> None:
    raise AssertionError("照らすだけの回が Storage を開いた")
