"""学習の行の薄め方（`models/thinning.py`）を留める。

**薄め方が揺れると、腕どうしの比べが成り立たない。** ここでは、**同じ日なら同じ行が残ること**、
**守る日に触らないこと**、**予算を超えないこと**、**重みが決まりどおりであること**を重く見る
（`docs/261219_PLAN_memory.md` §4.3・§5.3 のテスト）。
"""

from datetime import date, timedelta

import numpy as np
import pytest

from bikechance_ml.models import thinning

LAST = date(2026, 12, 10)
#: 学習の日（古い順）。08-?? から 12-10 までの 40 日
FIT: tuple[date, ...] = tuple(LAST - timedelta(days=offset) for offset in range(39, -1, -1))
RECENT: tuple[date, ...] = FIT[-7:]
RAIN: tuple[date, ...] = (FIT[0], FIT[3])
ROWS: dict[date, int] = {day: 10_000 + 37 * index for index, day in enumerate(FIT)}
TOTAL: int = sum(ROWS.values())


def _plan(text: str, keep: tuple[date, ...] = RAIN) -> thinning.ThinPlan:
    return thinning.plan(thinning.parse_spec(text, keep), ROWS, FIT, RECENT)


# ── 書き方 ────────────────────────────────────────────────────
def test_the_three_ways_of_writing_are_read() -> None:
    uniform = thinning.parse_spec("u:19200000", RAIN)
    assert (uniform.mode, uniform.budget_rows, uniform.keep_days) == ("u", 19_200_000, RAIN)
    assert thinning.parse_spec("e:38000000", ()).half_life_days == 28.0
    assert thinning.parse_spec("e:38000000:14", ()).half_life_days == 14.0


@pytest.mark.parametrize("text", ["x:100", "u", "u:", "u:-5", "u:0", "e:10:0", "u:10:28", "e:1e6"])
def test_a_wrong_way_of_writing_is_refused(text: str) -> None:
    """**黙って既定に落ちない。** 半減期は `e` にだけ意味がある。"""
    with pytest.raises(thinning.ThinError):
        thinning.parse_spec(text, ())


def test_the_keep_days_are_sorted_once() -> None:
    assert thinning.parse_spec("u:5", (RAIN[1], RAIN[0], RAIN[1])).keep_days == RAIN


# ── 守る日 ────────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["u:200000", "e:200000"])
def test_the_protected_days_are_left_whole_and_unweighted(text: str) -> None:
    """**学習の最後の 7 日と名指しの日は、全部残して重みも変えない。**"""
    made = _plan(text)
    for one in made.days:
        if one.day in (*RECENT, *RAIN):
            assert (one.protected, one.kept, one.weight_scale) == (True, one.rows, 1.0)
        else:
            assert not one.protected


def test_a_budget_smaller_than_the_protected_days_is_refused() -> None:
    """**守る日を削って収めない。** 止めて、予算を見直させる。"""
    with pytest.raises(thinning.ThinError, match="守る日"):
        _plan("u:50000")


def test_a_keep_day_outside_the_fit_is_refused() -> None:
    """**頼まれた日を黙って落とさない**（窓の外の日を守ることはできない）。"""
    with pytest.raises(thinning.ThinError, match="学習の日にありません"):
        _plan("u:200000", keep=(LAST + timedelta(days=1),))


# ── 予算 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["u:200000", "e:200000", "e:300000:14"])
def test_the_budget_is_never_exceeded_and_nearly_used(text: str) -> None:
    """**予算を超えない**（切り捨て）。余りは 1 日 1 行未満なので、日の数を超えない。"""
    made = _plan(text)
    assert made.kept <= made.spec.budget_rows
    assert made.spec.budget_rows - made.kept < len(FIT)
    assert made.rows == TOTAL


@pytest.mark.parametrize("text", ["u:99999999", "e:99999999"])
def test_a_budget_above_all_rows_thins_nothing(text: str) -> None:
    """**予算が全部より大きければ、何も薄めない**（全濃度の腕と同じ行になる）。"""
    made = _plan(text)
    assert made.kept == TOTAL
    assert made.thinned() == ()
    assert all(one.weight_scale == 1.0 for one in made.days)


# ── 重み ──────────────────────────────────────────────────────
def test_uniform_thinning_gives_back_the_weight() -> None:
    """**`u` は残した行の重みを n/k 倍**にする（日ごとの重みの合計が変わらない）。"""
    made = _plan("u:200000")
    for one in made.thinned():
        assert one.weight_scale == pytest.approx(one.rows / one.kept)
        assert one.kept == int(one.rows * made.factor)


def test_recent_thinning_keeps_the_weight_and_halves_with_the_half_life() -> None:
    """**`e` は重みを変えず、半減期ごとに残す割合が半分になる**（どちらも 1 未満のとき）。"""
    made = _plan("e:200000:7")
    assert all(one.weight_scale == 1.0 for one in made.days)
    rates = {one.day: one.kept / one.rows for one in made.thinned()}
    older, newer = FIT[10], FIT[17]
    assert rates[older] == pytest.approx(rates[newer] / 2, rel=1e-3)


def test_recent_thinning_keeps_more_of_the_newer_days() -> None:
    made = _plan("e:200000")
    rates = [one.kept / one.rows for one in made.days if not one.protected]
    assert rates == sorted(rates), "新しい日ほど多く残すはずです"


def test_the_recent_rate_follows_the_formula() -> None:
    """p(a) = min(1, c × 2^(−(a − 7)/h))。**a = 7 で c、そこから半減期ごとに半分。**"""
    assert thinning.recent_rate(7, 0.5, 28.0) == pytest.approx(0.5)
    assert thinning.recent_rate(35, 0.5, 28.0) == pytest.approx(0.25)
    assert thinning.recent_rate(0, 3.0, 28.0) == 1.0


# ── 行を選ぶ ──────────────────────────────────────────────────
def test_the_same_day_keeps_the_same_rows() -> None:
    """**何度走らせても、どの腕でも同じ行が残る**（種は定数と日付）。"""
    first = thinning.keep_mask(LAST, 5_000, 1_234)
    assert np.array_equal(first, thinning.keep_mask(LAST, 5_000, 1_234))
    assert int(first.sum()) == 1_234


def test_another_day_keeps_other_rows() -> None:
    one = thinning.keep_mask(LAST, 5_000, 2_500)
    other = thinning.keep_mask(LAST - timedelta(days=1), 5_000, 2_500)
    assert not np.array_equal(one, other)


def test_a_smaller_budget_keeps_a_subset() -> None:
    """**予算を小さくして残る行は、大きい予算で残る行の部分集合**（T19 ⊂ T38）。"""
    small = thinning.keep_mask(LAST, 5_000, 800)
    large = thinning.keep_mask(LAST, 5_000, 3_000)
    assert bool(np.all(large[small]))


@pytest.mark.parametrize(("kept", "expected"), [(0, 0), (5_000, 5_000), (9_999, 5_000)])
def test_the_ends_are_exact(kept: int, expected: int) -> None:
    assert int(thinning.keep_mask(LAST, 5_000, kept).sum()) == expected


def test_only_the_thinned_days_get_a_mask() -> None:
    """**落とさない日には真偽を作らない**（呼ぶ側はその日をぜんぶ使う）。"""
    made = _plan("u:200000")
    masks = thinning.keep_masks(made)
    assert set(masks) == {one.day for one in made.thinned()}
    for one in made.thinned():
        assert int(masks[one.day].sum()) == one.kept
        assert len(masks[one.day]) == one.rows


def test_the_plan_is_recorded_day_by_day() -> None:
    rows = thinning.as_rows(_plan("u:200000"))
    assert [one["day"] for one in rows] == [day.isoformat() for day in FIT]
    assert set(rows[0]) == {"day", "rows", "kept", "weight_scale", "protected"}
