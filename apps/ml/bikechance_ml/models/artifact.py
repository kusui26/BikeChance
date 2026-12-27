"""LightGBM の成果物（W4 プラン §6.5・§6.5a、開発プラン §8.2）。

**`baselines/artifact.py` と同じ入れ物の役割。** 当てはめた結果を 1 つの gzip JSON に
固め、`models` バケットに置く。推論はこれを読み、**学習と同じ `models/matrix.py` を
通して**予測する（CLAUDE.md §2 の原則 4）。

**`lightgbm` を import しない**（PR E′）。配信のランタイムに OpenMP（`libgomp.so.1`）が
無く、`import lightgbm` が `OSError` で落ちるため（§12 の 126）。**木の構造そのもの**を
成果物に持ち、`models/forest.py` が numpy で歩く。当てはめた直後に `Booster.predict` と
突き合わせてあるので（`jobs/fit_lightgbm.py`）、**違う値を出す成果物は置かれない**。

成果物に**列の並びと語彙を焼き付ける**。読むときに `models/matrix.py` の現行と
突き合わせ、違えば止める。列が 1 つずれれば木は別の特徴量で分岐するが、**例外は出ず
確率だけが静かに変わる**ので、機械で照合する以外に気づく方法が無い。

**列の並びは特徴量の版で決まる**（`expected_columns`。v5 は v4 の 69 列の後ろに 14 列。
開発プランの D-54）。**v5 の森に v5 の列の無い表を渡すと止まる**（`matrix.MissingColumnsError`）
——推論は v5 の森にだけ、列を足した表を渡す（`jobs/serving_columns.py`）。登録簿は、推論が列を
作れない版の森を配らない（`models/registry.py` の `_refuse_unservable`）。
"""

import gzip
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from bikechance_ml.baselines import climatology
from bikechance_ml.features.arrays import Bools, Float64, Int64
from bikechance_ml.features.calendar import DOW_TYPE_ORDER
from bikechance_ml.features.feature_sets import FEATURE_SETS
from bikechance_ml.features.profile import DAYS_COLUMN
from bikechance_ml.models import forest as tree
from bikechance_ml.models.matrix import (
    CATEGORICAL_COLUMNS,
    MODEL_COLUMNS,
    VOCABULARIES,
    Matrix,
    columns_for,
)
from bikechance_ml.models.matrix import build as build_matrix
from bikechance_ml.models.predictor import Prediction

#: 成果物の書式の版。**読み方を変えたら上げる。**
#:
#: v1（PR E）：`Booster.model_to_string()` を文字列で持ち、配信側で `lightgbm` に読ませた。
#: v2（PR E′）：**木の構造を平たい配列で持つ**。配信側は `lightgbm` を読み込まない。
FORMAT_VERSION: Final[int] = 2

#: `model_versions.kind` に入る値。
KIND: Final[str] = "lightgbm"

#: 成果物の Content-Type（`models` バケットの許可リストと揃える）。
CONTENT_TYPE: Final[str] = "application/gzip"

#: 目標時刻の曜日種別の列（`build_now`・`build_day` の出力）。確度の下限はこれで引く。
TARGET_DOW_COLUMN: Final[str] = "target_dow_type"

#: 「配らない曜日種別」（下限が `None`）を日数で表した値。**どのセルも届かない。**
_NEVER_DAYS: Final[int] = int(np.iinfo(np.int64).max)


class ArtifactMismatchError(RuntimeError):
    """成果物と、いまのコードの特徴量の作り方が食い違う。**配らない。**"""


class UnknownDowTypeError(ValueError):
    """目標の曜日種別に、知らない値がある。**確度の下限を引けないので止める。**"""


@dataclass(frozen=True)
class LightGbmArtifact:
    """配信に要るものを全部入れた成果物。"""

    format_version: int
    model_version: str
    feature_set: str
    created_at: str
    train_days: tuple[str, ...]
    horizons_min: tuple[int, ...]
    #: 学習したときの列の並び。**推論はこれと現行を突き合わせる**
    columns: tuple[str, ...]
    categorical: tuple[str, ...]
    vocabularies: Mapping[str, tuple[str, ...]]
    params: Mapping[str, object]
    #: ターゲット名 → 平たくした森
    forests: Mapping[str, tree.Forest]

    def describe(self) -> str:
        trees = {name: len(one) for name, one in self.forests.items()}
        nodes = {name: one.n_nodes for name, one in self.forests.items()}
        return f"{self.model_version}（学習 {len(self.train_days)} 日、木 {trees}、節 {nodes}）"


def artifact_path(model_version: str) -> str:
    """`models` バケット内のパス。**版がそのままファイル名**になる。"""
    return f"{KIND}/{model_version}.json.gz"


def to_bytes(artifact: LightGbmArtifact) -> bytes:
    """gzip した JSON にする。**同じ成果物からは同じバイト列が出る。**"""
    document = {
        "format_version": artifact.format_version,
        "model_version": artifact.model_version,
        "kind": KIND,
        "feature_set": artifact.feature_set,
        "created_at": artifact.created_at,
        "train_days": list(artifact.train_days),
        "horizons_min": list(artifact.horizons_min),
        "columns": list(artifact.columns),
        "categorical": list(artifact.categorical),
        "vocabularies": {name: list(values) for name, values in artifact.vocabularies.items()},
        "params": dict(artifact.params),
        "forests": {name: tree.to_json(one) for name, one in artifact.forests.items()},
    }
    return gzip.compress(json.dumps(document, ensure_ascii=False, sort_keys=True).encode(), mtime=0)


def from_bytes(body: bytes) -> LightGbmArtifact:
    """gzip した JSON を読む。**書式と特徴量の作り方を照合する。**"""
    document = json.loads(gzip.decompress(body).decode())
    version = int(document["format_version"])
    if version != FORMAT_VERSION:
        raise ValueError(f"成果物の書式が {version} で、この版（{FORMAT_VERSION}）では読めません")
    artifact = LightGbmArtifact(
        format_version=version,
        model_version=str(document["model_version"]),
        feature_set=str(document["feature_set"]),
        created_at=str(document["created_at"]),
        train_days=tuple(str(one) for one in document["train_days"]),
        horizons_min=tuple(int(one) for one in document["horizons_min"]),
        columns=tuple(str(one) for one in document["columns"]),
        categorical=tuple(str(one) for one in document["categorical"]),
        vocabularies={
            str(name): tuple(str(one) for one in values)
            for name, values in document["vocabularies"].items()
        },
        params=dict(document["params"]),
        forests={name: tree.from_json(one) for name, one in document["forests"].items()},
    )
    _refuse_mismatch(artifact)
    return artifact


def _refuse_mismatch(artifact: LightGbmArtifact) -> None:
    """列の並び・カテゴリ・語彙が、いまの `models/matrix.py` と同じか。

    **1 つでも違えば配らない。** 木は位置で特徴量を見るので、並びがずれても例外は
    出ない。カテゴリの語彙がずれれば、同じ番号が別の意味になる。どちらも
    「確率だけが静かに変わる」壊れ方をする。

    列の並びは**成果物の版の並び**と比べる（`expected_columns`）。
    """
    expected = expected_columns(artifact.feature_set)
    if artifact.columns != expected:
        raise ArtifactMismatchError(
            f"列の並びが違います（成果物 {len(artifact.columns)} 列 / "
            f"{artifact.feature_set} は {len(expected)} 列）"
        )
    if artifact.categorical != CATEGORICAL_COLUMNS:
        raise ArtifactMismatchError(f"カテゴリ列が違います: {artifact.categorical}")
    current = {name: tuple(values) for name, values in VOCABULARIES.items()}
    if dict(artifact.vocabularies) != current:
        raise ArtifactMismatchError("カテゴリの語彙が違います（番号が別の意味になります）")


def expected_columns(feature_set: str) -> tuple[str, ...]:
    """版の列の並び。**知っている版は版の並び**（`matrix.columns_for`）。

    **知らない版は、いまと同じく v4 の並び**を求める（計画の §16.4「知らない版は、いまと同じく
    配らない」）。配るかどうかは、登録簿が版の名前で決める（`models/registry.py`）。
    """
    return columns_for(feature_set) if feature_set in FEATURE_SETS else MODEL_COLUMNS


def predict(built: tree.Forest, matrix: Matrix) -> Float64:
    """1 ターゲットぶんの確率。**学習と同じ列の並びで渡す。**"""
    return tree.probability(built, matrix.values)


def build(
    forests: Mapping[str, tree.Forest],
    model_version: str,
    feature_set: str,
    created_at: str,
    train_days: Sequence[str],
    horizons_min: Sequence[int],
    params: Mapping[str, object],
) -> LightGbmArtifact:
    """平たくした森を成果物にする。**列の並び（版で決まる）と語彙を焼き付ける。**"""
    return LightGbmArtifact(
        format_version=FORMAT_VERSION,
        model_version=model_version,
        feature_set=feature_set,
        created_at=created_at,
        train_days=tuple(train_days),
        horizons_min=tuple(horizons_min),
        columns=expected_columns(feature_set),
        categorical=CATEGORICAL_COLUMNS,
        vocabularies={name: tuple(values) for name, values in VOCABULARIES.items()},
        params=dict(params),
        forests=dict(forests),
    )


@dataclass(frozen=True)
class LightGbmPredictor:
    """LightGBM の版。**学習と同じ `models/matrix.py` を通して予測する。**

    **`feature_set` が一致しなければ配れない。** LightGBM は成果物の列（v4 で 69 列）
    すべてを読むので、版が違えば「同じ名前で意味の違う列」を見る
    （v1 は容量まわり、v2 は `minutes_since_last_change`、v3 は天気、v4 はプロファイルが
    変わった）。ベースラインと違ってここは厳密に照合する（`models/registry.py`）。

    **行列は成果物の列の並びで作る**（v5 の森なら、表に v5 の列が要る。無ければ止まる）。
    """

    artifact: LightGbmArtifact

    @property
    def model_version(self) -> str:
        return self.artifact.model_version

    @property
    def kind(self) -> str:
        return KIND

    @property
    def feature_set(self) -> str:
        return self.artifact.feature_set

    # `system_id` と `at` は使わない（**全ポート共通のモデル**なので、系統も日付も
    # 特徴量の列として渡っている）。それでも `Predictor` の署名に合わせて受け取る
    def predict(self, system_id: str, at: datetime, table: pa.Table) -> Prediction:  # noqa: ARG002
        """全ターゲットぶんの確率。**1 回の行列で 10 水平すべてを出す。**

        `informed` は**目標セルの履歴の厚さ**で決める（W6-11、`profile_informed`）。
        以前は常に真で、**全ポートが確度 3 を名乗っていた**——LightGBM は欠損を木の中で
        扱うので「引けなかった」状態は無いが、履歴の薄いセルを「信じてよい」とは言えない。
        """
        built = build_matrix(table, columns=self.artifact.columns)
        informed = profile_informed(table)
        return Prediction(
            probability={name: predict(one, built) for name, one in self.artifact.forests.items()},
            informed=dict.fromkeys(self.artifact.forests, informed),
        )

    def unknown_ports(self, system_id: str, table: pa.Table) -> int:  # noqa: ARG002
        """**0。** 全ポート共通のモデル（Global Model）なので、知らないポートが無い。"""
        return 0


def to_predictor(artifact: LightGbmArtifact) -> LightGbmPredictor:
    """成果物から配信用の口を作る。"""
    return LightGbmPredictor(artifact=artifact)


def profile_informed(table: pa.Table) -> Bools:
    """LightGBM の行の「本来の情報」（W6-11）。**目標セルの `prof_n_days` が、目標の曜日種別の
    配る側の下限（`climatology.SERVE_DAYS`）以上か。**

    下限は **B3 の気候値と同じもの**（平日 3・土日祝 4。D-37）で読む——確度 3 の意味を、
    B3 のセルと LightGBM のセルで揃えるため（W6 プラン §6.8 の「設計の補い」の 7）。
    **配らない曜日種別（下限が `None`）は、どのセルも届かない。**
    """
    days = np.asarray(
        table.column(DAYS_COLUMN).combine_chunks().to_numpy(zero_copy_only=False), dtype=np.int64
    )
    floors = np.array([_floor_days(one) for one in DOW_TYPE_ORDER], dtype=np.int64)
    return np.asarray(days >= floors[_dow_index(table)], dtype=np.bool_)


def _floor_days(dow_type: str) -> int:
    floor = climatology.SERVE_DAYS[dow_type]
    return _NEVER_DAYS if floor is None else floor


def _dow_index(table: pa.Table) -> Int64:
    """目標の曜日種別を `DOW_TYPE_ORDER` の番号にする。**知らない値があれば止める。**"""
    order = pa.array(DOW_TYPE_ORDER, type=pa.string())
    found = pc.index_in(table.column(TARGET_DOW_COLUMN).combine_chunks(), value_set=order)
    index = np.asarray(pc.fill_null(found, -1).to_numpy(zero_copy_only=False), dtype=np.int64)
    if bool((index < 0).any()):
        raise UnknownDowTypeError("目標の曜日種別に、知らない値があります")
    return index
