"""特徴量の表を、モデルに渡す行列にする（開発プラン §7.2、W4 プラン §6.5）。

**純粋。** 学習も推論も**この 1 実装**を通る。列の順序・型・カテゴリの符号化が
1 つでもずれると、木は別の特徴量を見て分岐する——しかも**例外は出ず、確率だけが
静かに変わる**。だから、ここを 1 か所にして落ちる検査で固定する（W4-04 と同じ考え）。

決めていること。

  * **列は `MODEL_COLUMNS` の順**。`features/schema.py` の `feature_columns()`（v4 で 68 列）に
    `system_id` を足した 69 列である。`station_id` は入れない（21,000 カテゴリになる。
    ポート固有性は近傍と履歴プロファイルで表す。開発プラン §7.2）
  * **カテゴリは順序を持たない列**。文字列 4 つと、順序に意味の無い整数の ID 2 つ。
    `pref_code` は入れない（実測で近傍の残差に足すものが無く、`muni_code` のほうが
    当たる。W3 プラン §10.2a、開発プラン §7.2）
  * **文字列の語彙はコードの定数から決める**（学習データから作らない）。`day_type` も
    `dow_type` も `features/calendar.py` が持っている閉じた集合なので、
    「学習に出てこなかった値」で番号がずれることが**構造的に起きない**
  * **欠損は NaN のまま渡す**。LightGBM は欠損を扱える（0 で埋めない）
  * **版で足す列は後ろに付く**（v5 の FL・LG。`features/feature_sets.py`）。v5 の行列の前の 69 列は
    v4 の行列と同じなので、v4 の森には前の 69 列だけを渡せる（`select`）。列の並びは成果物に
    焼き付き（`columns_for`）、表に無い列があれば止める（黙って欠けとして歩かない）
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from bikechance_ml.features import feature_sets
from bikechance_ml.features.arrays import Bools, Float32, Float64
from bikechance_ml.features.calendar import DAY_TYPES, DOW_TYPES
from bikechance_ml.features.schema import SCHEMA, feature_columns

#: `system_id` を特徴量として渡す。**`feature_columns()` は鍵として外している**が、
#: 系統ごとの癖（`gap` の有無・容量の意味）はモデルに知らせたい（開発プラン §7.2）。
SYSTEM_COLUMN: Final[str] = "system_id"

#: モデルに渡す列と、その順序（v4）。**この並びが成果物に焼き付く。**
MODEL_COLUMNS: Final[tuple[str, ...]] = (SYSTEM_COLUMN, *feature_columns())

#: 学習サンプルにある、真偽の列（0/1 にする）。版で足す列は、どれも float32 である。
_BOOL_COLUMNS: Final[frozenset[str]] = frozenset(
    field.name for field in SCHEMA if field.type == pa.bool_()
)

#: 文字列の語彙。**コードの定数**（`features/calendar.py`）と `SYSTEM_IDS` から作る。
VOCABULARIES: Final[Mapping[str, tuple[str, ...]]] = {
    SYSTEM_COLUMN: ("docomo-cycle", "hellocycling"),
    "day_type": tuple(DAY_TYPES),
    # **これは LightGBM のカテゴリ番号で、`DOW_TYPE_ORDER` とは別物である。**
    # 語彙は成果物に焼き込まれ、読むときに照合する（`models/artifact.py`）ので、
    # 並びが `DOW_TYPE_ORDER` と違っていても構わない——**揃えようとしない**。
    # 揃えると「1 つの並びを直せば全部直る」ように見えて、実際には
    # 過去の成果物が別の意味になる（W5 プラン §12 の 132）
    "dow_type": tuple(DOW_TYPES),
    "target_dow_type": tuple(DOW_TYPES),
}

#: カテゴリとして渡す列。**順序を持たない列だけ。**
#:
#: `pref_code` は入れない（開発プラン §7.2）。`region_id` は入れる：ドコモの地域 ID で、
#: `muni_code` と同じく順序に意味が無い（W3-07a で整数のカテゴリとして使うと決めた）。
CATEGORICAL_COLUMNS: Final[tuple[str, ...]] = (
    SYSTEM_COLUMN,
    "muni_code",
    "region_id",
    "day_type",
    "dow_type",
    "target_dow_type",
)

#: モデルに渡す行列の型。
#:
#: **`float32` にしてある。** 仮数 24 ビットで足りることを実データで確かめた
#: （2026-09-19、117 万行）：**62 列のうち 60 列は float64 と完全に一致**し、
#: 違うのは `lat` と `lon` だけで、往復の誤差は **7.6e-06 度（約 0.6 m）**・相対 5e-08。
#: LightGBM は特徴量を高々 255 の区間に量子化するので、この差が分岐を変えることは
#: 事実上ない（**変わらないことは当てはめて確かめる**——`--report` の指標を突き合わせる）。
#:
#: **学習と配信で同じ型を使う。** 別々にすると、当てはめた閾値と配信で比べる値の型が
#: 違い、境界のすぐ近くで分岐が入れ替わる。`refuse_if_different` はそれを見張るが、
#: **見張る前に型を揃えておくほうが確実である。**
#:
#: 28 日ぶんの行列は **8.1 GB → 4.05 GB** になる（W5 プラン §12 の 168）。
DTYPE: Final[type[np.float32]] = np.float32

#: 語彙外の値を報告するときに、何件まで名前を出すか。**全部は出さない**
#: （1,640 万行のうち全部が語彙外なら、例外の文言そのものが巨大になる）。
UNKNOWN_SAMPLE: Final[int] = 10

#: 単調制約（開発プラン §7.2）。**当てる対象と同じ側の台数に対して非減少**にする。
#: 「自転車が多いほど借りられる確率は下がらない」を構造として持たせ、異常な形を防ぐ。
MONOTONE_COLUMNS: Final[Mapping[str, str]] = {"bike": "bikes", "dock": "docks"}

#: 版で足す列の単調制約（D-54）。**到着の台数・空きの見込み**も、同じ理屈で当てる側に非減少。
#: 行列に無ければ（v4）何も足さない。段 F の FLG− は、これを外して比べる（`added=False`）。
ADDED_MONOTONE_COLUMNS: Final[Mapping[str, str]] = {"bike": "fl_exp_bikes", "dock": "fl_exp_docks"}


class MissingColumnsError(ValueError):
    """表に、行列に入れる列が無い。**v5 の森に v5 の列の無い表を渡したら、ここで止まる**
    （黙って欠けとして歩くと、確率だけが静かに変わる）。"""


class UnknownCategoryError(ValueError):
    """語彙に無い値が来た。**黙って別の番号に落とさない。**

    `day_type` も `dow_type` も閉じた集合で、増えるとしたらコードを直したときである。
    そのとき古い成果物は**別の意味の番号**を見ることになるので、ここで止める。
    """


@dataclass(frozen=True)
class Matrix:
    """モデルに渡す行列。**列の順序は `columns`**（v4 なら `MODEL_COLUMNS`）。"""

    #: **float32**（`DTYPE`）。行列そのものは 28 日で 4.05 GB になる
    values: Float32
    columns: tuple[str, ...]

    def __len__(self) -> int:
        return int(self.values.shape[0])


def columns_for(feature_set: str) -> tuple[str, ...]:
    """版の列の並び：**v4 の列の後ろに、版の族の列**。知らない版は止める。"""
    return (*MODEL_COLUMNS, *feature_sets.feature_set(feature_set).added_columns)


def columns_with(families: Sequence[str]) -> tuple[str, ...]:
    """v4 の列の後ろに、族の列を足した並び（族は `FAMILIES` の順に並べ直す）。"""
    return (*MODEL_COLUMNS, *feature_sets.columns_of(families))


def categorical_indices(columns: Sequence[str] = MODEL_COLUMNS) -> tuple[int, ...]:
    """カテゴリ列の位置。**LightGBM には位置で渡す**（名前ではなく）。"""
    return tuple(index for index, name in enumerate(columns) if name in CATEGORICAL_COLUMNS)


def monotone_constraints(
    target: str, columns: Sequence[str] = MODEL_COLUMNS, *, added: bool = True
) -> tuple[int, ...]:
    """列ごとの単調制約（`+1` / `0`）。**当てる対象で位置が変わる。**

    `added` は版で足す列の制約（`ADDED_MONOTONE_COLUMNS`）を入れるか。**外すのは測るだけの回**
    （段 F の FLG−）。行列にその列が無ければ、どちらでも同じになる。
    """
    wanted = {MONOTONE_COLUMNS[target], *([ADDED_MONOTONE_COLUMNS[target]] if added else [])}
    return tuple(1 if name in wanted else 0 for name in columns)


class MatrixOverflowError(ValueError):
    """確保した行数の外へ書こうとした。**黙って切り詰めない。**"""


class UnfilledMatrixError(ValueError):
    """確保したのに埋め残した行がある。**`np.empty` の中身は未定義である。**"""


def empty(rows: int, columns: Sequence[str] = MODEL_COLUMNS) -> Matrix:
    """**先に置き場所を確保する。** 中身は未定義なので、必ず最後まで埋める。

    **素直に書くと `np.column_stack([_column(...) for ...])` になる**が、それは
    62 列ぶんの配列をすべて作ってから、同じ大きさの結果をもう 1 つ確保する
    ——**山が行列の 2 倍**になる。28 日ぶん（1,688 万行）では 8 GB が 16 GB になり、
    それだけでランナーに載らない（W5 プラン §12 の 168）。
    """
    return Matrix(values=np.empty((rows, len(columns)), dtype=DTYPE), columns=tuple(columns))


def fill(into: Matrix, at: int, table: pa.Table, keep: Bools | None = None) -> int:
    """`at` 行目からこの表のぶんを埋め、**次に埋める位置**を返す。

    **日ごとに読んで区間を埋めるための口**である（`jobs/window.py`）。窓ぜんぶを
    1 つの表にしてから埋めると、**行列と同じものを表の形でもう 1 つ持つ**ことになる
    ——28 日ぶんで 4.59 GiB（§12 の 168 の「Linux で測った」）。

    `keep` を渡すと**その行だけ**を取る。`table.filter(...)` を先に通すのと同じ結果に
    なるが、**表まるごとの写しを作らない**——**選ぶのは列ごと**なので、同時に生きるのは
    「行列と 1 列と、その列の選んだぶん」に収まる。
    """
    rows = _rows(table, keep)
    if at + rows > len(into):
        raise MatrixOverflowError(
            f"{len(into):,} 行しか確保していないのに {at + rows:,} 行目まで埋めようとしています"
        )
    refuse_missing(table, into.columns)
    for index, name in enumerate(into.columns):
        # **1 列ずつ書き写して、その列はすぐ捨てる**（次の周回で参照が切れる）
        column = _column(table, name)
        into.values[at : at + rows, index] = column if keep is None else column[keep]
    return at + rows


def refuse_unfilled(built: Matrix, at: int) -> None:
    """**埋め残しを許さない。** `np.empty` の中身は未定義で、例外は出ない。

    埋め残した行は**ゴミのまま学習に入る**——確率だけが静かに変わる。
    """
    if at != len(built):
        raise UnfilledMatrixError(f"{len(built):,} 行を確保して {at:,} 行しか埋めていません")


def refuse_missing(table: pa.Table, columns: Sequence[str]) -> None:
    """**行列に入れる列が、表に全部あるか。** 無ければ名前を挙げて止める（先頭のいくつか）。"""
    present = frozenset(table.column_names)
    missing = [name for name in columns if name not in present]
    if missing:
        raise MissingColumnsError(
            f"表に {len(missing)} 列がありません（{missing[:UNKNOWN_SAMPLE]}）。"
            "版で足す列なら、行に付けてから渡します（features/added_columns.py）"
        )


def select(built: Matrix, columns: Sequence[str]) -> Matrix:
    """行列から列を選ぶ。**前から続く列なら写さない**（v5 の行列から v4 の森の 69 列）。

    比べる森の版が混ざるときに、1 つの行列を作って森ごとに選ぶ（`jobs/fit_lightgbm.py`）。
    前から続かない選び方（v5-lg の森に、FL と LG のある行列）は写しになる。
    """
    wanted = tuple(columns)
    if wanted == built.columns:
        return built
    absent = [name for name in wanted if name not in built.columns]
    if absent:
        raise MissingColumnsError(
            f"行列に {len(absent)} 列がありません（{absent[:UNKNOWN_SAMPLE]}）"
        )
    if built.columns[: len(wanted)] == wanted:
        return Matrix(values=built.values[:, : len(wanted)], columns=wanted)
    index = [built.columns.index(name) for name in wanted]
    return Matrix(values=np.ascontiguousarray(built.values[:, index]), columns=wanted)


def build(
    table: pa.Table, keep: Bools | None = None, columns: Sequence[str] = MODEL_COLUMNS
) -> Matrix:
    """特徴量の表を行列にする。**学習の表でも推論の表でも同じ結果になる。**

    どちらも `columns`（v4 なら `MODEL_COLUMNS`）を選ぶだけなので、学習の表に余分にある列
    （ラベル・重み）は自然に落ちる。**足りない列があれば止める**（`refuse_missing`。黙って
    NaN で埋めない）。

    **`empty` に `fill` を 1 回だけ掛けたもの**である（配信はこちらを通る。表が 1 つ
    しかないので分ける意味が無い）。**組み立て方の正は `fill` の 1 か所**にある。
    """
    built = empty(_rows(table, keep), columns)
    fill(built, 0, table, keep)
    return built


def _rows(table: pa.Table, keep: Bools | None) -> int:
    """この表から取る行数。"""
    return table.num_rows if keep is None else int(keep.sum())


def _column(table: pa.Table, name: str) -> Float64:
    """1 列を float64 にする。**NULL は NaN**（0 で埋めない）。"""
    if name in VOCABULARIES:
        return _encoded(table, name)
    values = table.column(name).combine_chunks()
    if name in _BOOL_COLUMNS:
        # **真偽は 0/1、NULL は NaN。** `to_numpy` は NULL を含むと object になるので、
        # 先に float へ落としてから numpy に渡す
        floats = values.cast(pa.float64()).to_numpy(zero_copy_only=False)
        return np.asarray(floats, dtype=np.float64)
    return np.asarray(values.to_numpy(zero_copy_only=False), dtype=np.float64)


def _encoded(table: pa.Table, name: str) -> Float64:
    """文字列を語彙の番号にする。**語彙に無い値は例外**（黙って落とさない）。

    **Python のリストを通さない。** `to_pylist()` は 1 列ぶんの Python オブジェクトを
    全部作るので、1,640 万行では**その 1 列だけで 2 GB を超える**（W5 プラン §12 の 168）。
    語彙は高々 4 語なので、**語ごとに当たる場所を塗る**ほうが速くて小さい。

    **語彙外は最後にまとめて数える。** 「非 null なのにどの語にも当たらなかった」行が
    あれば、そこに語彙外の値が居る。**何が居たかは、その行だけを取り出して見る**
    （全行を Python に持ち上げない）。
    """
    vocabulary = VOCABULARIES[name]
    values = table.column(name).combine_chunks()
    codes = np.full(table.num_rows, np.nan, dtype=np.float64)
    for index, word in enumerate(vocabulary):
        hit = np.asarray(pc.fill_null(pc.equal(values, word), False).to_numpy(zero_copy_only=False))
        codes[hit] = float(index)
    missing = np.asarray(pc.is_null(values).to_numpy(zero_copy_only=False))
    stray = np.flatnonzero(np.isnan(codes) & ~missing)
    if stray.size:
        found = sorted({values[int(one)].as_py() for one in stray[:UNKNOWN_SAMPLE]})
        raise UnknownCategoryError(f"{name} に語彙外の値: {found}")
    return codes
