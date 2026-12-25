"""応募の資料の答え合わせ（E7。`analysis/answer_*.py`・`analysis/station_classes.py`）。

**この 1 ファイルの主題は 5 つ。**

  * **畳んでも同じ数**：件数に畳んだ後の Brier・ECE・信頼度図が、行のままの計算と一致する
  * **段階は画面どおり**（5% 刻みに丸めた後の数で分ける）
  * **行き先は、予測の時点で分かることだけで選ぶ**。答えの無い代わりは両方から外す
  * **日次の評価と違えば書かない**
  * **差の区間は、ポートを単位に引き直す**（同じ種なら同じ値）
"""

import csv
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest

from bikechance_ml.analysis import answer_check, answer_report, answer_store, station_classes
from bikechance_ml.analysis import answer_figures as figures
from bikechance_ml.analysis.answer_tally import (
    N_PROBABILITIES,
    SHOWN_PERCENT,
    SWITCH_FIELDS,
    Classes,
    HorizonRows,
    Neighbours,
    PairTally,
    add_pairs,
    choose,
    tally_pair,
    tally_probabilities,
    tally_series,
    tally_switch,
)
from bikechance_ml.eval import metrics, served
from bikechance_ml.eval.dataset import BUCKET_LABELS, TARGETS
from bikechance_ml.eval.slices import ALL
from bikechance_ml.features.arrays import Int16
from bikechance_ml.features.calendar import day_type
from bikechance_ml.features.constants import GRID_POINTS_PER_DAY, HORIZONS_MIN
from bikechance_ml.features.grid import JST, Grid, build_grid
from bikechance_ml.features.reference import StationAttributeRow
from bikechance_ml.jobs import evaluate
from bikechance_ml.jobs.drop_cells import DailyMetric
from bikechance_ml.json_shape import as_dict, as_int, as_list
from tests.test_eval_served import DAY, at, cycle_at, observations, override, serve, stream

ROWS, CYCLES = 40, 50


def random_rows(seed: int = 0) -> tuple[HorizonRows, Int16]:
    """確率・いまの台数・答え・残す行を、ばらばらに作る。"""
    rng = np.random.default_rng(seed)
    shape = (ROWS, CYCLES)
    p_x1000 = rng.integers(0, N_PROBABILITIES, shape).astype(np.int16)
    rows = HorizonRows(
        keep=rng.random(shape) < 0.8,
        now=rng.integers(0, 14, shape).astype(np.int16),
        label=(rng.random(shape) < p_x1000 / 1000).astype(np.int8),
    )
    return rows, p_x1000


# ── 画面の丸め ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("p_x1000", "percent"),
    [(0, 0), (24, 0), (25, 5), (575, 55), (576, 60), (824, 80), (825, 85), (974, 95), (1000, 99)],
)
def test_the_shown_percent_matches_the_app(p_x1000: int, percent: int) -> None:
    """**0.575 は 55%**（倍精度で 11.499… になる）。式の順を変えると 60% になって段が変わる。"""
    assert SHOWN_PERCENT[p_x1000] == percent


# ── 畳んでも同じ数 ────────────────────────────────────────────
def test_folded_scores_equal_the_scores_of_the_rows() -> None:
    rows, p_x1000 = random_rows()
    folded = figures.score(tally_probabilities(rows, p_x1000))
    label, probability = rows.label[rows.keep], p_x1000[rows.keep] / 1000
    assert folded.n == int(rows.keep.sum())
    assert folded.brier == pytest.approx(metrics.brier(label, probability), abs=1e-15)
    now = (rows.now[rows.keep] >= 1).astype(np.float64)
    assert folded.brier_now == pytest.approx(metrics.brier(label, now), abs=1e-15)
    assert folded.ece == pytest.approx(metrics.ece(label, probability), abs=1e-7)


def test_the_bands_split_every_row_once() -> None:
    rows, p_x1000 = random_rows(1)
    split = figures.bands(tally_probabilities(rows, p_x1000))
    assert split.high.n + split.middle.n + split.low.n == int(rows.keep.sum())
    high = rows.keep & (p_x1000 >= 825)
    assert split.high.n == int(high.sum())
    assert split.high.realized == pytest.approx(rows.label[high].mean())
    held = rows.keep & (rows.now >= 1)
    assert split.now.realized == pytest.approx(rows.label[held].mean())


def test_the_warning_counts_only_ports_that_had_something() -> None:
    """**いま 0 の行は数えない**（いまの台数だけでも、だめだと分かる）。"""
    rows, p_x1000 = random_rows(2)
    found = figures.warned(tally_probabilities(rows, p_x1000))
    held = rows.keep & (rows.now >= 1)
    failed, flagged = held & (rows.label == 0), held & (p_x1000 < 825)
    assert found.failures == int(failed.sum())
    assert found.caught == pytest.approx((failed & flagged).sum() / failed.sum())
    assert found.flagged_failed == pytest.approx((failed & flagged).sum() / flagged.sum())


def test_every_failure_is_counted_with_the_ports_that_were_already_empty() -> None:
    """**いま 0 の行も数える。** いまの台数だけの判断が知らせられるのは、そこだけ。"""
    rows, p_x1000 = random_rows(3)
    found = figures.failed(tally_probabilities(rows, p_x1000))
    bad, flagged = rows.keep & (rows.label == 0), rows.keep & (p_x1000 < 825)
    empty = rows.keep & (rows.now == 0)
    assert found.failures == int(bad.sum())
    assert found.caught == pytest.approx((bad & flagged).sum() / bad.sum())
    assert found.caught_now == pytest.approx((bad & empty).sum() / bad.sum())
    assert found.flagged_failed == pytest.approx((bad & flagged).sum() / flagged.sum())
    assert found.now_failed == pytest.approx((bad & empty).sum() / empty.sum())


def test_an_empty_cut_is_not_reported_as_zero() -> None:
    """**行が 1 つも無い切り口は、0 ではなく「無し」。**"""
    empty = np.zeros((len(BUCKET_LABELS), 2, N_PROBABILITIES), dtype=np.int64)
    assert np.isnan(figures.bands(empty).high.realized)
    assert answer_report._clean({"a": [float("nan")]}) == {"a": [None]}


# ── 行き先を変えたとき ────────────────────────────────────────
def near_of(index: list[list[int]], metres: list[list[float]]) -> Neighbours:
    return Neighbours(np.array(index, dtype=np.int32), np.array(metres, dtype=np.float64))


def test_the_nearest_reliable_port_is_chosen() -> None:
    warned = np.array([[True], [False], [False]])
    reliable = np.array([[False], [False], [True]])
    choice = choose(
        warned, reliable, near_of([[1, 2], [0, 2], [1, 0]], [[50, 90], [50, 60], [60, 90]])
    )
    assert choice.port[0, 0] == 2, "近い 1 番は頼れないので、次の 2 番"
    assert choice.distance_m[0, 0] == 90
    assert choice.port[1, 0] == -1, "注意の出ていないポートは変えない"


def one_moment(now: list[int], label: list[int], keep: list[bool]) -> HorizonRows:
    """ポートを縦に並べた、1 つの周期だけの場面。"""
    return HorizonRows(
        keep=np.array(keep, dtype=np.bool_)[:, None],
        now=np.array(now, dtype=np.int16)[:, None],
        label=np.array(label, dtype=np.int8)[:, None],
    )


def switch_of(
    rows: HorizonRows, p_x1000: list[int], near: Neighbours, servable: list[bool] | None = None
) -> dict[str, float]:
    p = np.array(p_x1000, dtype=np.int16)[:, None]
    held = np.array(servable or [True] * len(p_x1000), dtype=np.bool_)[:, None]
    return dict(zip(SWITCH_FIELDS, tally_switch(rows, p, held, near).tolist(), strict=True))


def test_switching_replaces_the_outcome_of_the_warned_port() -> None:
    """0 番は注意が出て空振り、近くの 1 番は「ほぼ大丈夫」で実際に有った。"""
    rows = one_moment(now=[2, 5], label=[0, 1], keep=[True, True])
    found = switch_of(rows, [400, 990], near_of([[1], [0]], [[120], [120]]))
    assert (found["go"], found["fail_stay"], found["fail_switch"]) == (2, 1, 0)
    assert (found["switched"], found["extra_m"]) == (1, 120)


def test_an_unknown_outcome_is_left_out_of_both_sides() -> None:
    """**選んだ後で答えが無いと分かった代わりは、変えない場合からも外す**（良い所だけ残さない）。"""
    rows = one_moment(now=[2, 5], label=[0, 1], keep=[True, False])
    found = switch_of(rows, [400, 990], near_of([[1], [0]], [[120], [120]]))
    assert (found["go"], found["fail_stay"], found["unknown"], found["switched"]) == (0, 0, 1, 0)


def test_a_port_that_was_not_served_is_not_a_choice() -> None:
    """**そのとき配っていなかった（古い・止まっている）ポートは、近くても選ばない。**"""
    rows = one_moment(now=[2, 5], label=[0, 1], keep=[True, True])
    near = near_of([[1], [0]], [[120], [120]])
    assert switch_of(rows, [400, 990], near, servable=[True, False])["no_choice"] == 1


def test_an_empty_port_is_not_a_place_to_head_for() -> None:
    """**いま 0 台のポートへは、いまの台数を見れば向かわない。** 空振りに数えない。"""
    rows = one_moment(now=[0, 5], label=[0, 1], keep=[True, True])
    found = switch_of(rows, [100, 990], near_of([[1], [0]], [[120], [120]]))
    assert (found["go"], found["fail_stay"], found["warned"]) == (1, 0, 0)


def test_a_warned_port_without_a_choice_stays() -> None:
    rows = one_moment(now=[2, 5], label=[0, 1], keep=[True, True])
    found = switch_of(rows, [400, 700], near_of([[1], [0]], [[120], [120]]))
    assert (found["switched"], found["no_choice"], found["no_choice_fail"]) == (0, 2, 1)
    assert found["fail_switch"] == found["fail_stay"] == 1


def test_the_neighbours_are_in_order_and_within_the_radius() -> None:
    """**同じ距離なら番号の若い方**（計画 §21.5）。座標の無いポートは近所を持たない。"""
    spot = {"a": (35.0, 139.0), "b": (35.001, 139.0), "c": (34.999, 139.0), "d": (35.01, 139.0)}
    spot["e"] = (35.0, 139.01)  # 同じ緯度の、東へ約 900 m
    rows = [StationAttributeRow(k, lat, lon, None, None, None) for k, (lat, lon) in spot.items()]
    found = answer_check.neighbours_of(rows, ["a", "b", "c", "d", "x", "e"])
    assert [int(i) for i in found.index[0] if i >= 0] == [1, 2]
    assert found.distance_m[0, 0] == pytest.approx(111.2, abs=0.1)
    assert (found.index[3] == -1).all(), "1 km 先は代わりにしない"
    assert (found.index[5] == -1).all(), "緯度が同じでも、遠ければ代わりにしない"
    assert (found.index[4] == -1).all(), "座標が無い"


# ── 1 日ぶんを通す ────────────────────────────────────────────
STATIONS = ["p1", "p2"]
SPLITS = {
    "region": Classes(answer_check.REGIONS, np.array([0, 5])),
    "distance": Classes(answer_check.DISTANCES, np.array([1, 1])),
}


def small_day() -> tuple[served.Truth, Grid, served.Served]:
    """2 つのポート・2 つの周期。p1 は 9:05 だけ 0 台になる。"""
    rows = override(stream("p1", at(8, 40), 300), at(9, 5), 0, 10)
    table = observations([*rows, *stream("p2", at(8, 40), 300)])
    grid = build_grid(DAY, evaluate.LOOKBACK_HOURS, 3)
    truth = served.to_truth(table, [("hellocycling", one) for one in STATIONS], grid)
    cycles = [cycle_at(at(8, 55)), cycle_at(at(9, 0))]
    return truth, grid, serve(STATIONS, cycles, p_bike=0.7, p_dock=0.9)


def daily_rows(truth: served.Truth, grid: Grid, one: served.Served) -> list[DailyMetric]:
    """本物の日次の評価が書く行（読む口の形）。"""
    return [
        DailyMetric(
            r.model_version, r.metric_date, r.system_id, r.target, r.h_min, r.bucket, r.n, r.brier
        )
        for r in served.evaluate(one, truth, grid).rows
    ]


def test_a_folded_day_agrees_with_the_daily_evaluation() -> None:
    truth, grid, one = small_day()
    rows = daily_rows(truth, grid, one)
    tally = tally_series(one, truth, grid, SPLITS, near_of([[1], [0]], [[100], [100]]))
    assert answer_check.check_against(tally, rows, "hellocycling", "test-v0") == len(rows)
    assert {ALL} < {r.bucket for r in rows}, "全体の行も、段ごとの行も照らしている"
    assert tally.by_class["region"].sum() == tally.counts.sum(), "分けても行は減らない"


def test_a_different_count_stops_the_run() -> None:
    truth, grid, one = small_day()
    rows = daily_rows(truth, grid, one)
    tally = tally_series(one, truth, grid, SPLITS, near_of([[1], [0]], [[100], [100]]))
    with pytest.raises(answer_check.MismatchError, match="件数"):
        broken = [replace(rows[0], n=rows[0].n + 1), *rows[1:]]
        answer_check.check_against(tally, broken, "hellocycling", "test-v0")
    with pytest.raises(answer_check.MismatchError, match="日次の評価が無い"):
        answer_check.check_against(tally, rows, "docomo-cycle", "test-v0")
    with pytest.raises(answer_check.MismatchError, match="件数の和"):
        shorter = [one for one in rows if one.h_min != HORIZONS_MIN[0]]
        answer_check.check_against(tally, shorter, "hellocycling", "test-v0")


def test_the_pair_uses_only_cycles_that_both_models_have() -> None:
    truth, grid, old = small_day()
    new = serve(STATIONS, [cycle_at(at(9, 0))], p_bike=0.9, p_dock=0.9)
    pair = tally_pair(old, new, truth, grid)
    assert (pair.rows == len(HORIZONS_MIN)).all(), "1 周期ぶんだけ"
    both_same = tally_pair(old, old, truth, grid)
    assert (both_same.squared[:, 0] == both_same.squared[:, 1]).all()


# ── 配った予測 ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("moment", "cycle"),
    [
        (None, GRID_POINTS_PER_DAY),
        (datetime(2026, 9, 6, 8, 0, tzinfo=JST), 0),
        (datetime(2026, 9, 7, 8, 24, 10, tzinfo=JST), 101),
        (datetime(2026, 9, 8, 8, 0, tzinfo=JST), GRID_POINTS_PER_DAY),
    ],
)
def test_the_served_model_changes_at_the_switch(moment: datetime | None, cycle: int) -> None:
    """8:24:10 に切り替えたら、8:25 の周期（101 番）から新しいモデル。"""
    assert answer_check.switch_cycle(DAY, moment) == cycle


def test_the_splice_takes_each_side_from_its_model() -> None:
    old, new = serve(["p1"], [0, 1, 2], p_bike=0.1), serve(["p1"], [1, 2], p_bike=0.9)
    mixed = answer_check.splice(old, new, 2)
    assert mixed.present[0, :3].tolist() == [True, True, True]
    assert mixed.p_x1000["bike"][0, 0, :3].tolist() == [100, 100, 900]


@pytest.mark.parametrize(
    ("moment", "percents"),
    [
        (None, {70}),
        (at(8, 0), {20}),
        (at(8, 57), {70, 20}),
    ],
)
def test_the_served_series_follows_the_switch(moment: datetime | None, percents: set[int]) -> None:
    """切り替えの前は古いモデル、後は新しいモデル。**途中の日は、周期ごとに片方だけ。**"""
    truth, grid, old = small_day()
    new = serve(STATIONS, [cycle_at(at(8, 55)), cycle_at(at(9, 0))], p_bike=0.2, p_dock=0.2)
    held = answer_check.Loaded(tuple(STATIONS), truth, old, new)
    request = answer_check.Request(DAY, "a", "b", moment, Path("classes.csv"), Path("out"))
    near = near_of([[1], [0]], [[100], [100]])
    series = answer_check.fold_series(
        held, request, lambda one: tally_series(one, truth, grid, SPLITS, near)
    ).series
    bike = series["served"].counts[0].sum(axis=(0, 1, 2))
    assert {int(p) // 10 for p in np.flatnonzero(bike)} == percents
    assert series["served"].counts.sum() == series["old"].counts.sum(), "1 つの周期を 1 回だけ"


def test_the_two_models_are_compared_on_common_rows_only() -> None:
    """片方が 1 周期欠けたら、**表に使う数は両方とも外す**。日次の評価と照らす数は外さない。"""
    truth, grid, old = small_day()
    new = serve(STATIONS, [cycle_at(at(9, 0))], p_bike=0.2, p_dock=0.2)
    held = answer_check.Loaded(tuple(STATIONS), truth, old, new)
    request = answer_check.Request(DAY, "a", "b", None, Path("classes.csv"), Path("out"))
    near = near_of([[1], [0]], [[100], [100]])
    folded = answer_check.fold_series(
        held, request, lambda one: tally_series(one, truth, grid, SPLITS, near)
    )
    common = int(tally_pair(old, new, truth, grid).rows.sum())
    assert folded.series["old"].counts.sum() == folded.series["new"].counts.sum() == common
    assert folded.own["old"].counts.sum() == 2 * common, "照らす方は、出した行すべて"
    assert folded.series["served"].counts.sum() == 2 * common, "配った予測も、出した行すべて"
    assert folded.series["old"].issued == 2 * len(HORIZONS_MIN) * len(TARGETS)


# ── 朝の場面 ──────────────────────────────────────────────────
def test_the_morning_counts_arrivals_between_eight_and_nine() -> None:
    """8:00 に出した予測は、55 分先までが 8 時台に着く。**60 分先（9:00）は入らない。**"""
    table = observations([*stream("p1", at(6, 0), 400), *stream("p2", at(6, 0), 400)])
    grid = build_grid(DAY, evaluate.LOOKBACK_HOURS, 3)
    truth = served.to_truth(table, [("hellocycling", one) for one in STATIONS], grid)
    one = serve(STATIONS, [cycle_at(at(8, 0))], p_bike=0.7, p_dock=0.9)
    tally = tally_series(one, truth, grid, SPLITS, near_of([[1], [0]], [[100], [100]]))
    per_horizon = tally.morning.sum(axis=(0, 2, 3, 4, 5))
    inside = [h for h, n in zip(HORIZONS_MIN, per_horizon, strict=True) if n]
    assert inside == [h for h in HORIZONS_MIN if h < 60]
    assert tally.morning.sum(axis=(0, 1, 3, 4, 5)).tolist() == [12, 0, 0, 0, 0, 12], "地域ごと"


def test_the_morning_report_uses_weekdays_only() -> None:
    sunday, monday = stored_day(date(2027, 1, 10)), stored_day(date(2027, 1, 4))
    assert as_dict(answer_report._morning([sunday], "old"), "朝") == {"weekdays": 0, "region": []}
    both = as_dict(answer_report._morning([sunday, monday], "old"), "朝")
    assert both["weekdays"] == 1


# ── 2 つのモデルの差 ──────────────────────────────────────────
def pair_of(names: tuple[str, ...], old: float, new: float) -> PairTally:
    rng = np.random.default_rng(3)
    size = (len(TARGETS), len(names))
    noise = rng.random(size)
    squared = np.stack([old + noise, new + noise, 2 + noise], axis=1)
    return PairTally(names, np.full(size, 10, dtype=np.int64), squared)


def test_the_improvement_has_a_repeatable_interval() -> None:
    names = tuple(f"p{i}" for i in range(200))
    pair = pair_of(names, old=1.0, new=0.9)
    one, two = (figures.improvement([pair], (0, 1)) for _ in range(2))
    assert one == two, "種を固定しているので、走らせ直しても同じ"
    assert one.low < one.improvement < one.high
    assert one.improvement == pytest.approx(1 - pair.squared[:, 1].sum() / pair.squared[:, 0].sum())


def test_days_are_added_by_port_name() -> None:
    total = add_pairs([pair_of(("a", "b"), 1, 1), pair_of(("b", "c"), 1, 1)])
    assert total.stations == ("a", "b", "c")
    assert total.rows[0].tolist() == [10, 20, 10]


# ── 置き場と束ね ──────────────────────────────────────────────
def stored_day(day: date) -> answer_store.Day:
    truth, grid, one = small_day()
    tally = tally_series(one, truth, grid, SPLITS, near_of([[1], [0]], [[100], [100]]))
    return answer_store.Day(
        system_id="hellocycling",
        day=day,
        day_type=day_type(day, frozenset()),
        versions={"old": "a", "new": "b"},
        cycles={"old": 2, "new": 2},
        series=dict.fromkeys(answer_store.SERIES, tally),
        pair=tally_pair(one, one, truth, grid),
    )


def test_the_covered_share_counts_what_was_left_out() -> None:
    """**除いた行の割合を、書けるようにしておく**（計画 §21.4）。"""
    body = answer_report._series([stored_day(date(2027, 1, 4))], "served")
    whole = rows_in({"all": as_dict(body["scope"], "scope")["all"]})
    assert body["issued"] == 4 * len(HORIZONS_MIN) * len(TARGETS)
    assert body["covered"] == pytest.approx(whole / as_int(body["issued"], "issued"))


def test_a_stored_day_reads_back_the_same(tmp_path: Path) -> None:
    plain = stored_day(date(2026, 12, 30))
    # 系列ごとに違う印を付ける（取り違えに気づけるように）
    marked = {
        name: replace(tally, morning=tally.morning + mark)
        for mark, (name, tally) in enumerate(plain.series.items(), start=1)
    }
    one = replace(plain, series=marked)
    found = answer_store.read(answer_store.write(tmp_path, one))
    assert (found.series["served"].counts == one.series["served"].counts).all()
    for name in answer_store.SERIES:
        assert (found.series[name].morning == one.series[name].morning).all(), name
    assert found.series["new"].issued == one.series["new"].issued > 0
    assert found.pair.stations == one.pair.stations
    assert list(tmp_path.iterdir()) == [answer_store.path_of(tmp_path, one.system_id, one.day)]


def test_a_day_without_common_rows_has_no_improvement() -> None:
    """**切り替えた日に片方のログしか無い周期だけだと、そろう行が無い**（12/21 で見つけた）。"""
    one = stored_day(date(2026, 12, 21))
    empty = replace(one.pair, rows=one.pair.rows * 0, squared=one.pair.squared * 0)
    assert np.isnan(answer_report._one_day([replace(one, pair=empty)]))


def test_a_missing_day_stops_the_report(tmp_path: Path) -> None:
    answer_store.write(tmp_path, stored_day(date(2026, 12, 30)))
    days = answer_check.days_in(date(2026, 12, 30), date(2026, 12, 31))
    with pytest.raises(
        FileNotFoundError, match="まだ畳んでいない日があります: 2026-12-31_hellocycling"
    ):
        answer_store.read_all(tmp_path, ("hellocycling",), days)


def rows_in(cuts: object) -> int:
    """切り口の並び（辞書でもリストでも）の、行の数の和。"""
    held = list(cuts.values()) if isinstance(cuts, dict) else as_list(cuts, "切り口")
    return sum(as_int(as_dict(one, "切り口")["n"], "n") for one in held)


def test_the_parts_of_the_report_add_up_to_the_whole() -> None:
    """**内訳を足すと全体に戻る**（年末年始とふだんの週・水平・段・地域）。"""
    days = [stored_day(date(2027, 1, 3)), stored_day(date(2027, 1, 4))]
    body = answer_report._series(days, "served")
    scopes = as_dict(body["scope"], "scope")
    whole = rows_in({"all": scopes["all"]})
    regions = as_dict(body["class"], "class")["region"]
    parts = ("period", "horizon", "bucket", "day_type", "system", "daily")
    for cuts in (*(body[name] for name in parts), regions):
        assert rows_in(cuts) == whole
    assert list(as_dict(body["day_type"], "day_type")) == ["newyear", "weekday"]


def test_a_bucket_keeps_its_place() -> None:
    """**いまの台数の段を取り出しても、「いま 0」と「いま 1 以上」が入れ替わらない。**"""
    day = stored_day(date(2027, 1, 4))
    cuts = as_dict(answer_report._series([day], "served")["bucket"], "bucket")
    for label in BUCKET_LABELS:
        cut = as_dict(cuts[label], label)
        now = as_dict(as_dict(cut["bands"], "bands")["now"], "now")
        assert now["n"] == (0 if label == "0" else cut["n"])


def test_the_report_splits_the_period() -> None:
    days = [stored_day(date(2027, 1, 3)), stored_day(date(2027, 1, 4))]
    body = answer_report._series(days, "served")
    assert list(as_dict(body["period"], "period")) == ["年末年始", "ふだんの週"]


# ── ポートの分け方 ────────────────────────────────────────────
SQUARE = np.array([[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]], dtype=np.float64)
HOLE = np.array([[1, 1], [3, 1], [3, 3], [1, 3], [1, 1]], dtype=np.float64)


def test_a_point_in_a_hole_is_outside() -> None:
    points = np.array([[0.5, 0.5], [2.0, 2.0], [5.0, 2.0]])
    area = station_classes.Area(13_101, (SQUARE, HOLE))
    assert station_classes.inside_area(points, area).tolist() == [True, False, False]


@pytest.mark.parametrize(
    ("code", "name"),
    [
        (13_101, "東京 23 区"),
        (13_123, "東京 23 区"),
        (13_201, "首都圏のほか"),
        (27_100, "関西"),
        (23_100, "東海"),
        (1_100, "そのほか"),
    ],
)
def test_the_region_comes_from_the_code(code: int, name: str) -> None:
    assert station_classes.region_name(code) == name


def test_a_port_at_sea_is_unknown() -> None:
    ports = [station_classes.Port("s", "a", 2.5, 0.5), station_classes.Port("s", "b", 60.0, 60.0)]
    areas = iter([station_classes.Area(13_101, (SQUARE,))])
    assert station_classes.regions_of(ports, areas) == ["東京 23 区", "不明"]


@pytest.mark.parametrize(
    ("metres", "name"),
    [(0, "300 m 未満"), (300, "300〜800 m"), (800, "800 m〜2 km"), (2_000, "2 km 以上")],
)
def test_the_distance_edges_belong_to_the_far_side(metres: float, name: str) -> None:
    assert station_classes.distance_name(metres) == name


def test_the_distance_is_to_the_line_not_to_its_ends() -> None:
    """駅は点ではなく線。**線の途中がいちばん近いこともある。**"""
    port = station_classes.Port("s", "a", 35.001, 139.0)
    segment = np.array([[[138.99, 35.0], [139.01, 35.0]]])
    assert station_classes.nearest_station_m(port, segment) == pytest.approx(111.2, abs=0.2)


def test_the_class_table_falls_back_to_unknown(tmp_path: Path) -> None:
    path = tmp_path / "classes.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(
            [("system_id", "station_id", "region", "distance"), ("s", "a", "関西", "300 m 未満")]
        )
    found = answer_check.classes_of(answer_check.read_classes(path), "s", ["a", "b"])
    assert found["region"].of.tolist() == [2, 5]
    assert found["distance"].of.tolist() == [0, 4]
