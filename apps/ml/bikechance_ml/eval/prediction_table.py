"""検証の行の予測を 1 つの表にする（`fit_lightgbm --predictions`）。

`docs/261219_PLAN_memory.md` §5.3 の 2。

**腕どうしを、同じ行の上で比べるための表。** 報告書には切り口ごとの集計しか無い。日ごとの対の差や、
報告書に無い切り口は、そこからは作れない。

**行の並びは `samples.take(evaluate)` のまま。** 同じ折りの腕は、同じ検証の日を
同じファイルから読む。だから並びも同じになる。比べる側（`analysis/study_compare.py`）は、
鍵の列でそれを確かめてから比べる。

**語彙は検証の行に出たものだけにする。** `Samples` の語彙は窓ぜんぶの和集合なので、窓の長さが違う
腕どうしでは番号がずれる。検証の行だけで作り直せば、同じ行の腕は同じ辞書と同じ番号になる
（どちらも昇順）。

**確率は float32 で持つ**（1 行 4 B）。腕どうしの差を読むのに要る桁（Brier の 1e-6）より十分細かい。

**表の素性はメタデータに入れる**（`METADATA_KEY`）。列の役割（門の相手・候補・比べる森）と、
呼ぶ側が渡す事実（分割・薄め方・天気・データの SHA-256 など）である。
"""

import json
import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Final

import numpy as np
import pyarrow as pa

from bikechance_ml.eval.dataset import TARGETS, Samples
from bikechance_ml.features.arrays import Float64, Int64, Strings

#: 表の書式の版。列や意味を変えたら上げる。
FORMAT: Final[int] = 1

#: メタデータの鍵。
METADATA_KEY: Final[bytes] = b"bikechance.predictions"

#: 列の役割。**門の相手（B3）・当てはめた候補・比べる森。**
REFERENCE: Final[str] = "reference"
CANDIDATE: Final[str] = "candidate"
COMPARED: Final[str] = "compared"

#: 行を見分ける鍵の列。**腕どうしで、これが全部同じなら同じ行である。**
KEY_COLUMNS: Final[tuple[str, ...]] = ("day", "system", "port", "minute_of_day", "h_min")

#: 雨の列（森が見た `precip_mm_target`）。
RAIN_COLUMN: Final[str] = "precip_mm_target"

#: 確率の列の頭。
PROBABILITY_PREFIX: Final[str] = "p_"

_EPOCH_ORDINAL: Final[int] = date(1970, 1, 1).toordinal()


class MisalignedPredictionsError(ValueError):
    """予測・雨の列の行数が、検証の行と合わない。**別の行の数を同じ表に並べない。**"""


class DuplicateColumnError(ValueError):
    """2 つのモデルが同じ列の名前になる。**片方を黙って上書きしない。**"""


def column_name(target: str, model: str) -> str:
    """確率の列の名前（`p_bike__lgbm_70x0.15`・`p_dock__b3`）。"""
    return f"{PROBABILITY_PREFIX}{target}__{_slug(model)}"


def _slug(model: str) -> str:
    """モデルの名前を列に使える形にする（`LGBM 70×0.15` → `lgbm_70x0.15`）。"""
    plain = model.lower().replace("×", "x").replace("森", "forest")
    return re.sub(r"[^0-9a-z.\-]+", "_", plain).strip("_")


def build(
    evaluated: Samples,
    precip_mm: Float64,
    probability: Mapping[str, Mapping[str, Float64]],
    roles: Mapping[str, str],
    facts: Mapping[str, object],
) -> pa.Table:
    """表を作る。`probability` はターゲット → モデル → 確率で、**どれも `evaluated` と同じ並び。**

    `roles` に載せたモデルだけを列にする（B0〜B2 は腕どうしで同じなので入れない）。
    """
    refuse_misaligned(evaluated, precip_mm, probability, roles)
    columns = {
        **key_columns(evaluated),
        **value_columns(evaluated, precip_mm),
        **probability_columns(probability, roles),
    }
    meta = {"format": FORMAT, "columns": describe_columns(probability, roles), **facts}
    encoded = json.dumps(meta, ensure_ascii=False).encode()
    return pa.table(columns).replace_schema_metadata({METADATA_KEY: encoded})


def refuse_misaligned(
    evaluated: Samples,
    precip_mm: Float64,
    probability: Mapping[str, Mapping[str, Float64]],
    roles: Mapping[str, str],
) -> None:
    """**行数が 1 つでも違えば止める。** 名前の衝突も止める。"""
    lengths = {len(precip_mm)} | {
        len(by_model[model]) for by_model in probability.values() for model in roles
    }
    if lengths != {len(evaluated)}:
        raise MisalignedPredictionsError(
            f"検証の行は {len(evaluated):,} 行なのに、列の行数が {sorted(lengths)} です"
        )
    names = [_slug(model) for model in roles]
    if len(set(names)) != len(names):
        raise DuplicateColumnError(f"列の名前がぶつかります: {sorted(roles)}")


def key_columns(evaluated: Samples) -> dict[str, pa.Array]:
    """行を見分ける鍵。**系統とポートは、検証の行に出た語彙だけの辞書にする。**"""
    days = np.asarray(evaluated.day.astype(np.int64) - _EPOCH_ORDINAL, dtype=np.int32)
    return {
        "day": pa.array(days).cast(pa.date32()),
        "system": dictionary_of(evaluated.system.astype(np.int64), evaluated.systems),
        "port": dictionary_of(evaluated.port.astype(np.int64), evaluated.ports),
        "minute_of_day": pa.array(evaluated.minute_of_day, type=pa.int16()),
        "h_min": pa.array(evaluated.h_min, type=pa.int16()),
    }


def dictionary_of(codes: Int64, vocabulary: Sequence[str]) -> pa.DictionaryArray:
    """**出た語だけ**の辞書（昇順）と、その番号。"""
    present, inverse = np.unique(codes, return_inverse=True)
    words: Strings = np.asarray(vocabulary, dtype=np.str_)[present]
    return pa.DictionaryArray.from_arrays(
        pa.array(np.asarray(inverse, dtype=np.int32)), pa.array(words.tolist(), type=pa.string())
    )


def value_columns(evaluated: Samples, precip_mm: Float64) -> dict[str, pa.Array]:
    """重み・答え・台数・曜日種別・雨。"""
    labels = {one.label: pa.array(evaluated.labels[one.label], type=pa.int8()) for one in TARGETS}
    counts = {
        one.counts: pa.array(evaluated.counts[one.counts], type=pa.int16()) for one in TARGETS
    }
    return {
        "dow_type": pa.array(evaluated.dow_type, type=pa.int8()),
        "weight": pa.array(evaluated.weight, type=pa.float32()),
        **labels,
        **counts,
        RAIN_COLUMN: pa.array(np.asarray(precip_mm, dtype=np.float32), type=pa.float32()),
    }


def probability_columns(
    probability: Mapping[str, Mapping[str, Float64]], roles: Mapping[str, str]
) -> dict[str, pa.Array]:
    """ターゲット × モデルの確率（float32）。"""
    return {
        column_name(target, model): pa.array(
            np.asarray(by_model[model], dtype=np.float32), type=pa.float32()
        )
        for target, by_model in probability.items()
        for model in roles
    }


def describe_columns(
    probability: Mapping[str, Mapping[str, Float64]], roles: Mapping[str, str]
) -> dict[str, dict[str, str]]:
    """列 → ターゲット・モデル・役割。**読む側は名前を解かずに、これで引く。**"""
    return {
        column_name(target, model): {"target": target, "model": model, "role": roles[model]}
        for target in probability
        for model in roles
    }


def facts_of(table: pa.Table) -> dict[str, object]:
    """表のメタデータ。**無ければ止める**（素性の分からない表で比べない）。"""
    metadata = table.schema.metadata or {}
    if METADATA_KEY not in metadata:
        raise ValueError("予測の表のメタデータがありません")
    found: dict[str, object] = json.loads(metadata[METADATA_KEY].decode())
    return found
