"""学習の行を、日ごとに決まった乱数で薄める（`docs/261219_PLAN_memory.md` §4.3）。

**行の予算の内で、全日を使うための作り。** 日は毎週約 430 万行ずつ増えるので、全日を全濃度で
使い続けると、どこかで機械に載らなくなる（§2.5）。予算を決め、その内で古い日を薄くする。

**守る日には触らない。**
* **学習の最後の 7 日**（門の相手の B3 を当てはめる日。呼ぶ側が渡す）
* **名指しした日**（D-49 の強い雨の夜の日など。`ThinSpec.keep_days`）

**薄め方は 2 つある。**
* `u`（一様）：守る日のほかを、同じ割合 r で残す。残した行の重みは n/k 倍にする（n はその日の行、
  k は残した行）。**日ごとの重みの合計が（期待値で）変わらない**ので、全日を同じ重さで見る
  A1 の縮図になる
* `e`（古いほど薄く）：守る日のほかを、年齢 a（学習の最終日から数えた日数）に応じて
  p(a) = min(1, c × 2^(−(a − 7) / h)) の割合で残す。**重みは変えない**ので、古い日ほど軽くなる。
  c は、行の総数が予算に収まるように決める

**残す行は、日ごとに決まった乱数で選ぶ**（種は定数と日付）。同じ日の同じファイルなら、何度
走らせても、どの腕でも同じ行が残る。**乱数の鍵の小さい順に取る**ので、予算を小さくしたときに
残る行は、大きい予算で残る行の部分集合になる。

**行の総数は予算を超えない。** 日ごとの行数は切り捨てで決める。
"""

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

import numpy as np

from bikechance_ml.features.arrays import Bools

#: 一様に薄める（重みで戻す）。
UNIFORM: Final[str] = "u"

#: 古いほど薄くする（重みは変えない）。
RECENT: Final[str] = "e"

#: `e` の既定の半減期（日）。§4.3 の 4 週。
DEFAULT_HALF_LIFE_DAYS: Final[float] = 28.0

#: `e` の式の起点（日）。**守る直近の日数**と同じ 7 で、p(7) = min(1, c) から減り始める。
RECENT_START_DAYS: Final[int] = 7

#: 行を選ぶ乱数の種の定数。**日付と組にして使う**（日ごとに別の、決まった並び）。
THIN_SEED: Final[int] = 20261219

#: `e` の c を二分法で決める回数。区間は 2^−200 まで縮み、倍精度の幅より細かい。
BISECTION_STEPS: Final[int] = 200

_SPEC: Final[re.Pattern[str]] = re.compile(
    r"^(?P<mode>[ue]):(?P<budget>\d+)(?::(?P<half>[\d.]+))?$"
)


class ThinError(ValueError):
    """薄め方の指定が通らない（書き方・予算・守る日）。**当てはめる前に止める。**"""


@dataclass(frozen=True)
class ThinSpec:
    """薄め方の指定。"""

    mode: str
    budget_rows: int
    half_life_days: float
    #: 名指しで守る日（学習の最後の 7 日は、呼ぶ側が別に渡す）
    keep_days: tuple[date, ...]

    def describe(self) -> str:
        way = "一様に薄めて重みで戻す" if self.mode == UNIFORM else "古いほど薄く"
        half = f"・半減期 {self.half_life_days:g} 日" if self.mode == RECENT else ""
        return f"{way}（{self.mode}）・予算 {self.budget_rows:,} 行{half}"


@dataclass(frozen=True)
class DayPlan:
    """1 日ぶんの薄め方。"""

    day: date
    rows: int
    kept: int
    #: 残した行の重みに掛ける数（`u` で薄めた日だけ n/k。ほかは 1）
    weight_scale: float
    protected: bool


@dataclass(frozen=True)
class ThinPlan:
    """学習の日ぜんぶの薄め方。**日の並びは学習の日の順。**"""

    spec: ThinSpec
    days: tuple[DayPlan, ...]
    #: `u` は r、`e` は c
    factor: float

    @property
    def rows(self) -> int:
        return sum(one.rows for one in self.days)

    @property
    def kept(self) -> int:
        return sum(one.kept for one in self.days)

    def thinned(self) -> tuple[DayPlan, ...]:
        """行を落とした日だけ。"""
        return tuple(one for one in self.days if one.kept < one.rows)


# ── 指定を読む ────────────────────────────────────────────────
def parse_spec(text: str, keep_days: Iterable[date]) -> ThinSpec:
    """`u:19200000`・`e:19200000`・`e:19200000:28` を読む（予算は行、半減期は日）。"""
    found = _SPEC.match(text.strip())
    if found is None:
        raise ThinError(f"--thin は u:予算 か e:予算[:半減期] で書きます: {text!r}")
    budget = int(found.group("budget"))
    half = float(found.group("half")) if found.group("half") else DEFAULT_HALF_LIFE_DAYS
    if budget < 1 or half <= 0:
        raise ThinError(f"予算は 1 行以上、半減期は 0 日より長くします: {text!r}")
    if found.group("half") and found.group("mode") == UNIFORM:
        raise ThinError(f"半減期は e だけに書きます: {text!r}")
    return ThinSpec(found.group("mode"), budget, half, tuple(sorted(set(keep_days))))


# ── 決める ────────────────────────────────────────────────────
def plan(
    spec: ThinSpec, rows: Mapping[date, int], fit_days: Sequence[date], recent: Sequence[date]
) -> ThinPlan:
    """日ごとに残す行数を決める。**守る日だけで予算を超えるなら止める。**

    `rows` は読めた日の行数、`fit_days` は学習の日、`recent` は守る直近の日（B3 の日）。
    """
    protected = _protected(spec, fit_days, recent)
    room = spec.budget_rows - sum(rows[day] for day in protected)
    if room < 0:
        raise ThinError(f"守る日だけで {spec.budget_rows - room:,} 行あり、予算を超えます")
    others = {day: rows[day] for day in fit_days if day not in protected}
    rates, factor = _rates(spec, others, fit_days[-1], room)
    return ThinPlan(spec, tuple(_day_plan(spec, day, rows[day], rates) for day in fit_days), factor)


def _protected(spec: ThinSpec, fit_days: Sequence[date], recent: Sequence[date]) -> set[date]:
    """守る日。**名指しの日が学習の日に無ければ止める**（頼まれた日を黙って落とさない）。"""
    outside = sorted(set(spec.keep_days) - set(fit_days))
    if outside:
        listed = "、".join(day.isoformat() for day in outside)
        raise ThinError(f"--thin-keep の日が学習の日にありません: {listed}")
    return {*spec.keep_days, *recent}


def _rates(
    spec: ThinSpec, others: Mapping[date, int], last: date, room: int
) -> tuple[dict[date, float], float]:
    """守らない日ごとの残す割合と、その係数（`u` は r、`e` は c）。"""
    if spec.mode == UNIFORM:
        rate = uniform_rate(sum(others.values()), room)
        return dict.fromkeys(others, rate), rate
    ages = {day: (last - day).days for day in others}
    factor = recent_factor(others, ages, spec.half_life_days, room)
    return {day: recent_rate(ages[day], factor, spec.half_life_days) for day in others}, factor


def uniform_rate(rows: int, room: int) -> float:
    """一様に残す割合。**余りが行より多ければ 1**（薄めない）。"""
    return 1.0 if rows <= room else room / rows


def recent_rate(age_days: int, factor: float, half_life_days: float) -> float:
    """p(a) = min(1, c × 2^(−(a − 7) / h)）。"""
    return min(1.0, factor * math.exp2(-(age_days - RECENT_START_DAYS) / half_life_days))


def recent_factor(
    rows: Mapping[date, int], ages: Mapping[date, int], half_life_days: float, room: int
) -> float:
    """**行の総数が余りに収まる最大の c**（二分法。行は c について増える一方なので解は 1 つ）。"""
    top = max(
        (math.exp2((age - RECENT_START_DAYS) / half_life_days) for age in ages.values()),
        default=1.0,
    )
    if _expected(rows, ages, top, half_life_days) <= room:
        return top
    low, high = 0.0, top
    for _ in range(BISECTION_STEPS):
        middle = (low + high) / 2
        low, high = (
            (middle, high)
            if _expected(rows, ages, middle, half_life_days) <= room
            else (low, middle)
        )
    return low


def _expected(
    rows: Mapping[date, int], ages: Mapping[date, int], factor: float, half_life_days: float
) -> float:
    return sum(rows[day] * recent_rate(ages[day], factor, half_life_days) for day in rows)


def _day_plan(spec: ThinSpec, day: date, rows: int, rates: Mapping[date, float]) -> DayPlan:
    """1 日ぶん。**守る日は全部残し、重みも変えない。** 残す行は切り捨て。"""
    if day not in rates:
        return DayPlan(day, rows, rows, 1.0, protected=True)
    kept = min(rows, math.floor(rows * rates[day]))
    scale = rows / kept if spec.mode == UNIFORM and 0 < kept < rows else 1.0
    return DayPlan(day, rows, kept, scale, protected=False)


# ── 行を選ぶ ──────────────────────────────────────────────────
def keep_mask(day: date, rows: int, kept: int) -> Bools:
    """その日の行のうち、残す行の真偽。**日付で決まる乱数の鍵の小さい順に `kept` 行。**"""
    if kept >= rows:
        return np.ones(rows, dtype=np.bool_)
    mask = np.zeros(rows, dtype=np.bool_)
    if kept > 0:
        keys = np.random.default_rng([THIN_SEED, day.toordinal()]).random(rows)
        mask[np.argpartition(keys, kept - 1)[:kept]] = True
    return mask


def keep_masks(made: ThinPlan) -> dict[date, Bools]:
    """行を落とした日の真偽。**落とさない日は入れない**（呼ぶ側はぜんぶ使う）。"""
    return {one.day: keep_mask(one.day, one.rows, one.kept) for one in made.thinned()}


# ── 残す ──────────────────────────────────────────────────────
def as_rows(made: ThinPlan) -> list[dict[str, object]]:
    """日ごとの表（報告書・予測の表のメタデータに入れる）。"""
    return [
        {
            "day": one.day.isoformat(),
            "rows": one.rows,
            "kept": one.kept,
            "weight_scale": round(one.weight_scale, 9),
            "protected": one.protected,
        }
        for one in made.days
    ]
