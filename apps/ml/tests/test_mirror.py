"""手元への写し（`analysis/mirror.py`）を留める。

**写しが壊れていると、Colab の数がすべて別のデータの数になる。** だからここでは、
**並べ方が `--local` と同じこと**、**無くてはならないものが欠けたら止まること**、
**目録との突き合わせが壊れを見落とさないこと**の 3 つを重く見る。
"""

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pyarrow as pa
import pytest

from bikechance_ml.analysis import mirror
from bikechance_ml.features import profile
from bikechance_ml.features.grid import features_path, profile_path
from bikechance_ml.io.supabase import PARQUET_BUCKET
from bikechance_ml.jobs import climate
from bikechance_ml.jobs.build_features import to_parquet_bytes
from bikechance_ml.jobs.provenance import MANIFEST_NAME
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models.registry import MODEL_BUCKET
from tests.test_model_artifact import ARTIFACT

FIRST = date(2026, 9, 7)
LAST = date(2026, 9, 9)
VERSION = ARTIFACT.model_version


def _parquet(rows: int) -> bytes:
    return to_parquet_bytes(pa.table({"x": list(range(rows))}))


@dataclass
class Shelf:
    """Storage の代役。**取られた回数を覚える**（在るファイルを取り直さないことを見る）。"""

    objects: dict[tuple[str, str], bytes] = field(default_factory=dict)
    asked: list[tuple[str, str]] = field(default_factory=list)

    def download(self, bucket: str, path: str) -> bytes | None:
        self.asked.append((bucket, path))
        return self.objects.get((bucket, path))


def _full_shelf(skip: date | None = None) -> Shelf:
    """3 日ぶんの学習サンプルと日次、版 1 つ、森 1 つ。`skip` の日の学習サンプルは無い。"""
    shelf = Shelf()
    for offset, day in enumerate((FIRST, date(2026, 9, 8), LAST)):
        if day != skip:
            shelf.objects[(PARQUET_BUCKET, features_path(day))] = _parquet(10 + offset)
        shelf.objects[(PARQUET_BUCKET, profile_path(day, profile.DAILY_NAME))] = _parquet(3)
    shelf.objects[(PARQUET_BUCKET, profile_path(LAST, profile.PROFILE_NAME))] = _parquet(5)
    body = lightgbm_artifact.to_bytes(ARTIFACT)
    shelf.objects[(MODEL_BUCKET, lightgbm_artifact.artifact_path(VERSION))] = body
    return shelf


def _wanted() -> tuple[mirror.Wanted, ...]:
    return mirror.wanted_for(FIRST, LAST, (LAST,), VERSION)


def _exported(tmp_path: Path, shelf: Shelf) -> mirror.Manifest:
    made = mirror.export(shelf, _wanted(), tmp_path)
    (tmp_path / MANIFEST_NAME).write_text(mirror.to_json(made), encoding="utf-8")
    return made


# ── 並べ方 ────────────────────────────────────────────────────
def test_the_copy_is_laid_out_like_the_local_option(tmp_path: Path) -> None:
    """**`--local` がそのまま読める並べ方**（`jobs/climate.read_bytes` と同じ規約）。"""
    shelf = _full_shelf()
    _exported(tmp_path, shelf)
    for day in (FIRST, LAST):
        expected = shelf.objects[(PARQUET_BUCKET, features_path(day))]
        assert climate.read_bytes(None, features_path(day), tmp_path) == expected
    path = profile_path(LAST, profile.PROFILE_NAME)
    assert climate.read_bytes(None, path, tmp_path) == shelf.objects[(PARQUET_BUCKET, path)]


def test_the_forest_goes_under_its_bucket(tmp_path: Path) -> None:
    """**森はバケットの名前を頭に付ける**（学習サンプルのパスとぶつからない）。"""
    _exported(tmp_path, _full_shelf())
    where = tmp_path / MODEL_BUCKET / lightgbm_artifact.artifact_path(VERSION)
    assert lightgbm_artifact.from_bytes(where.read_bytes()).model_version == VERSION


def test_every_day_is_asked_for_and_the_versions_are_sorted_once() -> None:
    """**毎日の学習サンプルと日次**、プロファイルの版は**重ねず日の順**。"""
    wanted = mirror.wanted_for(FIRST, LAST, (LAST, FIRST, LAST), None)
    paths = [one.path for one in wanted]
    assert paths.count(features_path(date(2026, 9, 8))) == 1
    versions = [one.path for one in wanted if one.path.endswith("profile.parquet")]
    assert versions == [profile_path(FIRST, "profile"), profile_path(LAST, "profile")]
    assert all(one.bucket == PARQUET_BUCKET for one in wanted)


# ── 欠け ──────────────────────────────────────────────────────
def test_a_missing_sample_day_is_listed_not_invented(tmp_path: Path) -> None:
    """**無い日は飛ばして目録に残す**（収集の欠損を補わない。CLAUDE.md §6）。"""
    made = _exported(tmp_path, _full_shelf(skip=date(2026, 9, 8)))
    assert made.missing == (features_path(date(2026, 9, 8)),)
    assert not (tmp_path / features_path(date(2026, 9, 8))).exists()


@pytest.mark.parametrize(
    "lost",
    [
        (PARQUET_BUCKET, profile_path(LAST, profile.PROFILE_NAME)),
        (MODEL_BUCKET, lightgbm_artifact.artifact_path(VERSION)),
    ],
)
def test_a_missing_version_or_forest_stops_the_copy(lost: tuple[str, str], tmp_path: Path) -> None:
    """**プロファイルの版と森は無くてはならない。** 欠けたままの写しで走らせない。

    版が無いと B2 は**黙って**サンプルから作る形に落ちる（`climate.source_for`）。
    """
    shelf = _full_shelf()
    del shelf.objects[lost]
    with pytest.raises(mirror.MissingRequiredError):
        mirror.export(shelf, _wanted(), tmp_path)


def test_a_forest_with_another_name_is_refused(tmp_path: Path) -> None:
    """**中身の版の名前まで見る。** 別の森を比べる相手にしない。"""
    shelf = _full_shelf()
    other = mirror.forest_wanted("lgbm-v1-20991231")
    shelf.objects[(other.bucket, other.path)] = lightgbm_artifact.to_bytes(ARTIFACT)
    with pytest.raises(mirror.NotAForestError):
        mirror.export(shelf, (other,), tmp_path)


# ── やり直し ──────────────────────────────────────────────────
def test_a_file_already_there_is_not_fetched_again(tmp_path: Path) -> None:
    """**やり直しても取り直さない**（在るファイルは書き終わったもの）。"""
    shelf = _full_shelf()
    first = _exported(tmp_path, shelf)
    asked = len(shelf.asked)
    again = mirror.export(shelf, _wanted(), tmp_path)
    assert len(shelf.asked) - asked == len(first.missing), "在るファイルを取り直しています"
    assert again.entries == first.entries


def test_nothing_half_written_is_left_behind(tmp_path: Path) -> None:
    """**一時ファイルは名前を変えて消える。** 書きかけを「在る」と数えない。"""
    _exported(tmp_path, _full_shelf())
    assert not list(tmp_path.rglob(f"*{mirror.PARTIAL_SUFFIX}"))


# ── 目録 ──────────────────────────────────────────────────────
def test_the_manifest_counts_bytes_hashes_and_rows(tmp_path: Path) -> None:
    made = _exported(tmp_path, _full_shelf())
    one = next(entry for entry in made.entries if entry.path == features_path(LAST))
    body = (tmp_path / one.path).read_bytes()
    assert one.size_bytes == len(body)
    assert one.rows == 12
    forest = next(entry for entry in made.entries if entry.bucket == MODEL_BUCKET)
    assert forest.rows is None


def test_the_manifest_round_trips_and_holds_no_address(tmp_path: Path) -> None:
    """**目録に URL を入れない**（Drive に置くので、パスと数だけにする。CLAUDE.md §5）。"""
    made = _exported(tmp_path, _full_shelf())
    text = mirror.to_json(made)
    assert mirror.from_json(text) == made
    assert "http" not in text


def test_a_manifest_of_another_format_is_refused() -> None:
    document = json.loads(mirror.to_json(mirror.Manifest(99, "t", {}, (), ())))
    with pytest.raises(ValueError, match="書式"):
        mirror.from_json(json.dumps(document))


# ── 突き合わせ ────────────────────────────────────────────────
def test_an_intact_copy_passes(tmp_path: Path) -> None:
    _exported(tmp_path, _full_shelf())
    assert mirror.verify(tmp_path) == ()
    assert mirror.run(["verify", "--root", str(tmp_path)]) == 0


def test_every_kind_of_damage_is_found(tmp_path: Path) -> None:
    """**無い・大きさが違う・同じ大きさで中身が違う**の 3 つを、どれも見落とさない。

    3 つ目は大きさだけ見る検査をすり抜ける（Drive の同期の途中で起こりうる）。
    """
    _exported(tmp_path, _full_shelf())
    (tmp_path / features_path(FIRST)).unlink()
    (tmp_path / features_path(LAST)).write_bytes(b"short")
    daily = tmp_path / profile_path(LAST, profile.DAILY_NAME)
    body = bytearray(daily.read_bytes())
    body[-1] ^= 0xFF
    daily.write_bytes(bytes(body))
    problems = mirror.verify(tmp_path)
    assert len(problems) == 3
    assert any("ありません" in one for one in problems)
    assert any("大きさ" in one for one in problems)
    assert any("SHA-256" in one for one in problems)
    assert mirror.run(["verify", "--root", str(tmp_path)]) == 1
