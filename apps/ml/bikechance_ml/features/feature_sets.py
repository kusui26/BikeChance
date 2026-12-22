"""特徴量の版ごとの、**学習サンプルの後ろに足す列**（開発プランの D-54・§6.3）。純粋。

**学習サンプル（`features/`）は v4 のまま**（69 列）。v5 の列は、森が行の上を歩く所で
付ける（当てはめ・比べる森・合成器の境目。`features/added_columns.py`）。だから版は
「v4 の列の後ろに、どの族を足すか」で決まる。

  * **FL（流れ）**：28 日のプロファイルから、いまの枠の次から到着の枠までの貸出・返却の
    見込みと、到着の台数・空きの見込み（`features/flow_ahead.py`）
  * **LG（長いプロファイル）**：84 日のプロファイルの、到着の枠（`features/long_profile.py`）

**v4 の列は変えない。** 足す列は必ず後ろに付くので、v5 の行列の前の 69 列は v4 の行列と
同じになる——v4 の森には前の 69 列だけを渡せる（並べて歩く形。計画の §16.4）。

**置けるのは v4 だけ**（E5 で推論が v5 の列を作れるようになるまで）。v5 の族を 1 つずつ
足した版（`v5-fl`・`v5-lg`）は段 F で測るだけの版で、置かない。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from bikechance_ml.features.constants import FEATURE_SET

#: FL の族の列（`features/flow_ahead.py` が作る順）。
FLOW_COLUMNS: Final[tuple[str, ...]] = (
    "fl_mean_bikes_now",
    "fl_dev_now",
    "fl_drift",
    "fl_net_h",
    "fl_rent_h",
    "fl_ret_h",
    "fl_exp_bikes",
    "fl_exp_docks",
)

#: LG の族の列（`features/long_profile.py` が作る順）。
LONG_COLUMNS: Final[tuple[str, ...]] = (
    "lg_p_bike",
    "lg_p_dock",
    "lg_mean_bikes",
    "lg_rentals_per_hour",
    "lg_returns_per_hour",
    "lg_n_days",
)

#: 族の名前 → 列。**並びは足す順**（FL → LG）。どの版でも、この順で後ろに付く。
FAMILIES: Final[dict[str, tuple[str, ...]]] = {"fl": FLOW_COLUMNS, "lg": LONG_COLUMNS}


class UnknownFeatureSetError(ValueError):
    """知らない特徴量の版。**黙って v4 として扱わない。**"""


@dataclass(frozen=True)
class FeatureSet:
    """特徴量の版：**v4 の列の後ろに足す族**と、置く回で使えるか。"""

    name: str
    #: 足す族（`FAMILIES` の順）
    families: tuple[str, ...]
    #: 置く回（`--upload`・`--register`）で使えるか。**測るだけの版は置かない**
    placeable: bool

    @property
    def added_columns(self) -> tuple[str, ...]:
        """v4 の列の後ろに足す列（族の順）。"""
        return columns_of(self.families)


#: いまの学習サンプルの版（足す族なし）。
V4: Final[FeatureSet] = FeatureSet(name=FEATURE_SET, families=(), placeable=True)

#: 知っている版。**置けるのは v4 だけ**（v5 は E5 で推論が列を作れるようになってから）。
FEATURE_SETS: Final[dict[str, FeatureSet]] = {
    V4.name: V4,
    "v5": FeatureSet(name="v5", families=("fl", "lg"), placeable=False),
    # 段 F で族を 1 つずつ測る版（計画の §16.3 の FL・LG の腕）。**置かない**
    "v5-fl": FeatureSet(name="v5-fl", families=("fl",), placeable=False),
    "v5-lg": FeatureSet(name="v5-lg", families=("lg",), placeable=False),
}


def feature_set(name: str) -> FeatureSet:
    """版の名前から引く。**知らない名前は止める。**"""
    if name not in FEATURE_SETS:
        raise UnknownFeatureSetError(f"知らない特徴量の版です: {name}（知っている版: {_known()}）")
    return FEATURE_SETS[name]


def families_for(name: str) -> tuple[str, ...]:
    """成果物の版の名前から、足す族を引く。**知らない版は族なし**（v4 の並び。`expected_columns`）。

    森の成果物は、知らない版でも v4 の並びなら読める（配るかどうかは登録簿が決める）。
    その森を歩く表には、何も足さない。
    """
    known = FEATURE_SETS.get(name)
    return () if known is None else known.families


def columns_of(families: Iterable[str]) -> tuple[str, ...]:
    """族の列を、**`FAMILIES` の順**に並べる（渡した順に依らない）。"""
    wanted = frozenset(families)
    unknown = wanted - FAMILIES.keys()
    if unknown:
        raise UnknownFeatureSetError(f"知らない族です: {sorted(unknown)}")
    return tuple(name for family, names in FAMILIES.items() if family in wanted for name in names)


def families_of(sets: Iterable[FeatureSet]) -> tuple[str, ...]:
    """いくつかの版の族を合わせる（`FAMILIES` の順）。**比べる森を同じ行列で歩く**ときに使う。"""
    wanted = {family for one in sets for family in one.families}
    return tuple(family for family in FAMILIES if family in wanted)


def _known() -> str:
    return "・".join(FEATURE_SETS)
