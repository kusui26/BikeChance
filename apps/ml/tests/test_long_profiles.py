"""84 日の表（`jobs/build_profiles.py` の `--long`。E4、開発プランの D-54）。

**この 1 ファイルの主題は「転がして置いた表が、日次を素直に足した表と同じであること」。**
推論（E5）はこの表から LG の列を引き、当てはめ（E2）は同じ和を日次から作り直す——どちらかが
ずれれば、森が学んだ値と配る値が食い違う。守るのは 9 つ。

  * **転がしても足しても、バイト単位で同じ表**（84 日の境目を越えても）
  * **当てはめが日次から作る和（`profile_days`）と、置いた表から引く値が同じ**
  * **前日の版が無ければ日次を足す**（最初の版・作れなかった日の翌日）。転がす日は 3 ファイル
  * **あとから置いた日次は、最新の版を日次から足し直すと入る**（足し直さなければ、84 日後に
    足していない日を引いてずれる——その危うさも固定する）
  * **当日の日次が無ければ作らない**（足さずに置くと、84 日後に足していない日を引く）
  * **成功も失敗も `build_long_profiles` に記録する**（28 日の表の `build_profiles` と混ぜない）
  * **定時の回は、在れば作らず記録もしない**（28 日の表と同じ `--skip-if-exists`）
  * **35 日より古い日の表は置かない**（掃除の窓の外に置くと、掃除が見つけられない）
  * **掃除は `long.parquet` だけを消す**（`profile.parquet`・`daily.parquet` には触らない）
"""

import json
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from datetime import date, timedelta
from typing import Final

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bikechance_ml.features import profile
from bikechance_ml.features.grid import profile_path
from bikechance_ml.features.long_profile import LONG_PROFILE_DAYS
from bikechance_ml.jobs import build_profiles as job
from bikechance_ml.jobs import profile_days
from bikechance_ml.jobs.build_features import to_parquet_bytes

#: 収集を始めた日（月曜）。
FIRST: Final[date] = date(2026, 9, 7)
_ONE_DAY: Final[timedelta] = timedelta(days=1)


def _days(first: date, count: int) -> tuple[date, ...]:
    return tuple(first + _ONE_DAY * offset for offset in range(count))


def _daily(day: date) -> pa.Table:
    """その日の日次（3〜4 ポート）。**枠も値も日で変える**——足し引きを誤れば和が変わる。

    `a` の枠 30 だけは毎日在る（日数が曜日種別の日数どおりに増える）。4 日に 1 日だけ現れる
    ポート（`z`）は、窓から出るとセルごと消える（`n_days` が 0 の行を残さない）。
    """
    step = day.toordinal()
    cells = [
        ("hellocycling", "a", 30),
        ("hellocycling", "a", step % 7),
        ("hellocycling", "a", 40 + step % 3),
        ("docomo-cycle", "b", 95 - step % 5),
    ]
    cells += [("hellocycling", "z", 12)] if step % 4 == 0 else []
    kind = profile.day_dow_type(day, frozenset())
    n = [1 + (step + at) % 3 for at in range(len(cells))]
    columns: dict[str, list[object]] = {
        "system_id": [one[0] for one in cells],
        "station_id": [one[1] for one in cells],
        "dow_type": [kind for _ in cells],
        "slot15": [one[2] for one in cells],
        "n": list(n),
        "n_suspended": [count % 2 for count in n],
        "n_bike_ok": [count - 1 for count in n],
        "n_dock_ok": list(n),
        "sum_bikes": [count * (step % 9) for count in n],
        "sum_bikes_sq": [count * (step % 9) ** 2 for count in n],
        "sum_rentals_60": [count * (step % 4) for count in n],
        "sum_returns_60": [count * (step % 5) for count in n],
    }
    return pa.table(columns, schema=profile.DAILY_SCHEMA)


class Store:
    """`ProfilesPort`・`PrunesProfiles` を満たす試験用の入出力。**読みに来たパスを覚える。**

    一覧は Storage と同じく指定した 1 階層だけを返す（`profiles/` なら日付の階層、その下なら
    ファイルの名前）。削除は在ったものだけを返す。
    """

    def __init__(self, dailies: Sequence[date]) -> None:
        self.stored: dict[str, bytes] = {
            profile_path(one, profile.DAILY_NAME): to_parquet_bytes(_daily(one)) for one in dailies
        }
        self.reads: list[str] = []
        self.uploads: dict[str, bytes] = {}
        self.started: list[str] = []
        self.finished: list[tuple[int, str, Mapping[str, object]]] = []
        self.removals: list[tuple[str, ...]] = []

    def download(self, bucket: str, path: str) -> bytes | None:
        self.reads.append(path)
        return self.stored.get(path)

    def list_holidays(self) -> tuple[date, ...]:
        return ()

    def list_objects(self, bucket: str, prefix: str, limit: int) -> tuple[str, ...]:
        under = [path.removeprefix(prefix) for path in self.stored if path.startswith(prefix)]
        return tuple(sorted({one.split("/")[0] for one in under}))[:limit]

    def upload_parquet(self, path: str, body: bytes) -> None:
        self.uploads[path] = body
        self.stored[path] = body

    def remove_objects(self, bucket: str, paths: Sequence[str]) -> tuple[str, ...]:
        self.removals.append(tuple(paths))
        gone = tuple(path for path in paths if path in self.stored)
        for path in gone:
            del self.stored[path]
        return gone

    def job_started(self, job_name: str) -> int:
        self.started.append(job_name)
        return 5

    def job_finished(self, run_id: int, status: str, detail: Mapping[str, object]) -> None:
        self.finished.append((run_id, status, detail))


def _long_path(day: date) -> str:
    return profile_path(day, profile.LONG_NAME)


def _rolled(count: int) -> tuple[Store, date]:
    """日次を `count` 日置き、**最初の日から毎日** 84 日の表を作って置く（定時の回と同じ順）。"""
    covered = _days(FIRST, count)
    store = Store(covered)
    for one in covered:
        job.build_long_and_upload(store, one)
    return store, covered[-1]


# ── 転がしと足し合わせ ─────────────────────────────────────────
def test_the_window_is_84_days() -> None:
    """**窓は `day − 83 … day`**（当てはめの LG の窓 `[S − 84, S − 1]` の版 `S − 1`）。"""
    days = job.window_days(date(2026, 12, 18), LONG_PROFILE_DAYS)
    assert len(days) == LONG_PROFILE_DAYS == job.LONG.days
    assert (days[0], days[-1]) == (date(2026, 9, 26), date(2026, 12, 18))


def test_the_first_edition_sums_the_dailies() -> None:
    """**前日の版が無ければ日次を足す**（最初の版）。読むのは当日の日次・前日の版の有無・日次だけ。"""
    store = Store(_days(FIRST, 10))
    last = FIRST + _ONE_DAY * 9
    made = job.build_long(store, last)
    assert made.summary["carried"] is False
    assert (made.summary["dailies"], made.summary["first_day"]) == (10, FIRST.isoformat())
    assert made.body == job.sum_from_dailies(store, last, LONG_PROFILE_DAYS).body()
    assert store.reads[:2] == [profile_path(last, profile.DAILY_NAME), _long_path(last - _ONE_DAY)]
    assert all(path.endswith("/daily.parquet") for path in store.reads[2:])


def test_a_carried_edition_reads_three_files() -> None:
    """**転がす日は 3 ファイルだけ**：前日の版・当日の日次・84 日前の日次。"""
    store, last = _rolled(LONG_PROFILE_DAYS + 3)
    store.reads.clear()
    made = job.build_long(store, last)
    assert store.reads == [
        profile_path(last, profile.DAILY_NAME),
        _long_path(last - _ONE_DAY),
        profile_path(last - _ONE_DAY * LONG_PROFILE_DAYS, profile.DAILY_NAME),
    ]
    assert made.summary["carried"] is True
    assert made.summary["expired"] == (last - _ONE_DAY * LONG_PROFILE_DAYS).isoformat()


def test_before_84_days_nothing_expires() -> None:
    """**84 日前の日次が無ければ引かない**（収集を始めた日より前）。"""
    store, last = _rolled(5)
    assert job.build_long(store, last).summary["expired"] is None


@pytest.mark.parametrize("count", [2, LONG_PROFILE_DAYS, LONG_PROFILE_DAYS + 6])
def test_rolling_gives_the_bytes_of_summing(count: int) -> None:
    """**転がして置いた表が、日次を足した表とバイト単位で同じ**（84 日の境目を越えても）。

    同じだから、`long.parquet` は日次から作り直せる派生物と言える——前日の版が無い日に日次を
    足して作り直しても、鎖は切れない（28 日の表の J1 の完了条件 7 と同じ作法）。
    """
    store, last = _rolled(count)
    summed = job.sum_from_dailies(store, last, LONG_PROFILE_DAYS)
    assert len(summed.days) == min(count, LONG_PROFILE_DAYS)
    assert job.compare_with_stored(store, last, summed, job.LONG)["identical"] is True


def test_a_rebuilt_edition_continues_the_chain() -> None:
    """**1 日作れなかった翌日は日次を足して作り直し**、その先の転がしも足した表と同じになる。"""
    covered = _days(FIRST, LONG_PROFILE_DAYS + 4)
    store = Store(covered)
    for one in covered:
        if one != covered[-3]:
            job.build_long_and_upload(store, one)
    carried = [detail["carried"] for _, _, detail in store.finished]
    assert carried[-2:] == [False, True], "穴の翌日は足し、その次から転がす"
    last = covered[-1]
    summed = job.sum_from_dailies(store, last, LONG_PROFILE_DAYS)
    assert job.compare_with_stored(store, last, summed, job.LONG)["identical"] is True


def _late_daily(*, resum: bool) -> tuple[Store, date]:
    """**日次が 1 日欠けたまま鎖を作り、後でその日次を置く**（28 日の表の段が 2 回とも落ちた日を、
    手で埋めた）。`resum` なら最新の版を日次から足し直し、**欠けた日が窓を出るまで**転がす。"""
    covered = _days(FIRST, LONG_PROFILE_DAYS + 12)
    late, filled_on = covered[5], covered[20]
    store = Store([one for one in covered if one != late])
    for one in covered[:21]:
        if one != late:
            job.build_long_and_upload(store, one)
    store.stored[profile_path(late, profile.DAILY_NAME)] = to_parquet_bytes(_daily(late))
    if resum:
        job.build_long_and_upload(store, filled_on, resum=True)
    for one in covered[21:]:
        job.build_long_and_upload(store, one)
    assert covered[-1] > late + _ONE_DAY * LONG_PROFILE_DAYS, "欠けた日が窓を出るまで転がした"
    return store, covered[-1]


@pytest.mark.parametrize(("resum", "identical"), [(True, True), (False, False)])
def test_a_daily_placed_later_enters_when_the_latest_table_is_summed_again(
    resum: bool, identical: bool
) -> None:
    """**あとから置いた日次は、最新の版を日次から足し直すと入る**（その先の転がしも足した表と
    同じ）。足し直さなければ、転がした版はその日を含まず、84 日後の転がしが足していない日を
    引く——表は日次の和とずれたまま残る（だから手で埋めた回は足し直す。`build-features.yml`）。"""
    store, last = _late_daily(resum=resum)
    summed = job.sum_from_dailies(store, last, LONG_PROFILE_DAYS)
    assert job.compare_with_stored(store, last, summed, job.LONG)["identical"] is identical


@pytest.mark.parametrize("carried", [True, False], ids=["転がす日", "足す日"])
def test_a_missing_daily_stops_the_build(carried: bool) -> None:
    """**当日の日次が無ければ作らない**（足さずに置くと、84 日後に足していない日を引く）。

    **ほかを読む前に止まる**（足す日に、84 ファイルを読んでから止まらない）。
    """
    store, last = _rolled(3)
    del store.stored[profile_path(last, profile.DAILY_NAME)]
    if not carried:
        del store.stored[_long_path(last - _ONE_DAY)]
    store.reads.clear()
    with pytest.raises(job.MissingDailyError):
        job.build_long(store, last)
    assert store.reads == [profile_path(last, profile.DAILY_NAME)]


def test_the_table_has_the_layout_of_the_28_day_table() -> None:
    """**並び・行群は 28 日の表と同じ**（契約 28：1 行群 ＝ 1 つの `(dow_type, slot15)`）。"""
    store, last = _rolled(9)
    body = store.stored[_long_path(last)]
    table = pq.read_table(pa.BufferReader(body))
    profile.require_schema(table, profile.PROFILE_SCHEMA)
    assert table.equals(table.sort_by([(one, "ascending") for one in profile.PROFILE_ORDER]))
    keys = set(zip(table["dow_type"].to_pylist(), table["slot15"].to_pylist(), strict=True))
    assert pq.ParquetFile(pa.BufferReader(body)).num_row_groups == len(keys)


def test_the_fit_reads_the_same_values_from_the_dailies() -> None:
    """**当てはめ（E2）が日次から作る LG の和と、置いた表から引く値が同じ**（推論は表から引く）。

    基準の日 S の行は、前日の版 `long(S − 1)` を引く（`profile.source_day`）。
    """
    store, last = _rolled(LONG_PROFILE_DAYS + 5)

    def read(day: date) -> bytes | None:
        return store.stored.get(profile_path(day, profile.DAILY_NAME))

    fitted = next(profile_days.day_profiles(read, [last + _ONE_DAY], ["lg"]))
    assert fitted.long is not None
    table = pq.read_table(pa.BufferReader(store.stored[_long_path(last)]))
    served = profile.lookup(profile.Edition(last, table), fitted.ports)
    np.testing.assert_array_equal(served.keys, fitted.long.keys)
    np.testing.assert_array_equal(served.n_days, fitted.long.n_days)
    for name, values in fitted.long.values.items():
        np.testing.assert_array_equal(served.values[name], values, err_msg=name)


def test_the_summary_shows_the_days_of_each_kind() -> None:
    """**曜日種別ごとの日数の最大**を出す（週末のセルが 12 日に届くか。計画の §16.2）。"""
    store, last = _rolled(21)
    summary = job.long_summary(pq.read_table(pa.BufferReader(store.stored[_long_path(last)])))
    assert summary["days_max"] == {"sat": 3, "sun_holiday": 3, "weekday": 15}
    assert job.long_summary(profile.PROFILE_SCHEMA.empty_table()) == {"cells": 0, "days_max": {}}


# ── 記録 ──────────────────────────────────────────────────────
def test_a_build_is_recorded_under_its_own_name() -> None:
    """**記録は `build_long_profiles`**。置くのは `long.parquet` だけ（日次・28 日の表は別）。"""
    store = Store(_days(FIRST, 3))
    last = FIRST + _ONE_DAY * 2
    made = job.build_long_and_upload(store, last)
    assert store.started == [job.LONG_JOB_NAME] == ["build_long_profiles"]
    assert list(store.uploads) == [_long_path(last)]
    [(_, status, detail)] = store.finished
    assert status == "ok"
    assert detail["bytes"] == len(made.body) and detail["date"] == last.isoformat()
    assert {"carried", "cells", "days_max"} <= set(detail)


def test_a_failure_is_recorded_and_raised() -> None:
    """**落ちた回も記録してから投げ直す**（`job_failed:build_long_profiles` で鳴る）。"""
    store = Store(_days(FIRST, 2))
    with pytest.raises(job.MissingDailyError):
        job.build_long_and_upload(store, FIRST + _ONE_DAY * 2)
    assert store.uploads == {}
    [(_, status, detail)] = store.finished
    assert (status, detail["error"]) == ("failed", "MissingDailyError")


def test_the_names_are_not_the_28_day_ones() -> None:
    """**28 日の表と記録の名前を分ける**（日次の枠を起こす仕事は `build_profiles` だけを見る）。"""
    assert job.LONG.job_name != job.SHORT.job_name == job.JOB_NAME
    assert job.LONG.prune_job_name != job.SHORT.prune_job_name == job.PRUNE_JOB_NAME
    assert (job.LONG.name, job.SHORT.name) == ("long", "profile")


# ── 入口（定時の回と同じ引数）────────────────────────────────────
def _run(
    store: Store, monkeypatch: pytest.MonkeyPatch, *argv: str, yesterday: date | None = None
) -> int:
    """入口を Storage の代わりに `store` で回す。**`yesterday` を渡せば「昨日」をその日にする**
    （既定の日付と、置ける日の境目。置く回の試験は日付が 2026-09 なので、時計に任せない）。"""
    monkeypatch.setattr(job, "read_storage_config", lambda: None)
    monkeypatch.setattr(job, "open_storage", lambda config: nullcontext(store))
    if yesterday is not None:
        monkeypatch.setattr(job, "jst_yesterday", lambda now: yesterday)
    return job.run(["--long", *argv])


def test_the_scheduled_run_skips_an_existing_table(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**在れば作らず、記録もしない**（00:40 の回が作った日の 06:00 の回）。読むのは一覧だけ。"""
    store, last = _rolled(2)
    store.reads.clear()
    store.started.clear()
    argv = ("--date", f"{last}", "--upload", "--skip-if-exists")
    assert _run(store, monkeypatch, *argv, yesterday=last) == 0
    assert (store.reads, store.started) == ([], [])
    assert '"skipped": "exists"' in capsys.readouterr().out


def test_the_scheduled_run_builds_a_missing_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """**28 日の表が在っても、84 日の表が無ければ作る**（見るのは `long.parquet` の有無）。"""
    store = Store(_days(FIRST, 2))
    store.stored[profile_path(FIRST, profile.PROFILE_NAME)] = b"28 days"
    argv = ("--date", f"{FIRST}", "--upload", "--skip-if-exists")
    assert _run(store, monkeypatch, *argv, yesterday=FIRST) == 0
    assert list(store.uploads) == [_long_path(FIRST)]
    assert store.started == [job.LONG_JOB_NAME]


def test_a_dated_run_sums_yesterday_again(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**日付を指定した Actions の回の 84 日の段**（`--from-dailies --upload`。日付は昨日）：
    前日の版を読まずに日次を足し直して置き、記録に `from_dailies` を残す。"""
    store, last = _rolled(LONG_PROFILE_DAYS + 3)
    store.stored[_long_path(last)] = store.stored[_long_path(last - _ONE_DAY)]
    store.started.clear()
    store.reads.clear()
    assert _run(store, monkeypatch, "--from-dailies", "--upload", yesterday=last) == 0
    assert _long_path(last - _ONE_DAY) not in store.reads, "前日の版は読まない"
    summed = job.sum_from_dailies(store, last, LONG_PROFILE_DAYS)
    assert job.compare_with_stored(store, last, summed, job.LONG)["identical"] is True
    [(_, status, detail)] = store.finished[-1:]
    assert (status, detail["from_dailies"], detail["carried"]) == ("ok", True, False)
    assert store.started == [job.LONG_JOB_NAME]
    assert '"from_dailies": true' in capsys.readouterr().out


def test_an_old_table_is_not_placed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**35 日より古い日の表は置かない**（掃除は新しい日から確かめ、無い日が続くと打ち切るので、
    窓の外に置いた表は見つけられず残り続ける）。**窓の中の日と、書き出すだけの回は作る。**"""
    store = Store(_days(FIRST, 5))
    yesterday = FIRST + _ONE_DAY * (job.PROFILE_KEEP_DAYS + 2)
    cutoff = job.prune_cutoff(yesterday)
    assert _run(store, monkeypatch, "--date", f"{cutoff}", "--upload", yesterday=yesterday) == 2
    assert (store.reads, store.uploads) == ([], {})
    assert "掃除の窓" in capsys.readouterr().err
    assert _run(store, monkeypatch, "--date", f"{cutoff}", yesterday=yesterday) == 0
    assert store.uploads == {}
    inside = cutoff + _ONE_DAY
    assert _run(store, monkeypatch, "--date", f"{inside}", "--upload", yesterday=yesterday) == 0
    assert list(store.uploads) == [_long_path(inside)]


def test_from_dailies_compares_the_long_table(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**`--long --from-dailies --compare` は置いた 84 日の表と比べる**（違えば終了コード 1）。"""
    store, last = _rolled(LONG_PROFILE_DAYS + 2)
    assert _run(store, monkeypatch, "--date", f"{last}", "--from-dailies", "--compare") == 0
    out = capsys.readouterr().out
    assert '"identical": true' in out and '"table": "long"' in out
    assert f'"dailies": {LONG_PROFILE_DAYS}' in out
    store.stored[_long_path(last)] = store.stored[_long_path(last - _ONE_DAY)]
    assert _run(store, monkeypatch, "--date", f"{last}", "--from-dailies", "--compare") == 1


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["--cache", "x"], id="毎時の観測を読まない"),
        pytest.param(["--from-dailies", "--upload", "--compare"], id="足し直す回は比べない"),
        pytest.param(
            ["--from-dailies", "--upload", "--skip-if-exists"], id="足し直す回は在っても作る"
        ),
        pytest.param(["--compare"], id="比べるのは作り直したときだけ"),
        pytest.param(["--skip-if-exists"], id="在れば作らないのは置く回"),
        pytest.param(["--prune", "--upload"], id="消す回は作らない"),
        pytest.param(["--dry-run"], id="並べるのは消す回"),
    ],
)
def test_a_wrong_combination_is_refused(argv: list[str]) -> None:
    """**Storage を開く前に止める**（ここで Storage に触れる道が無い）。"""
    assert job.run(["--long", "--date", "2026-12-18", *argv]) == 2


def test_the_28_day_table_is_still_not_placed_from_dailies(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """**足し直して置けるのは 84 日の表だけ**（28 日の表は D-28 のまま。推論が読む表である）。"""
    assert job.run(["--date", "2026-12-18", "--from-dailies", "--upload"]) == 2
    assert "D-28" in capsys.readouterr().err


# ── 掃除（28 日の表と同じ 35 日・1 回 3 個まで）──────────────────────
def test_a_long_prune_removes_only_long_tables() -> None:
    """**消すのは `long.parquet` だけ、古い順に 3 個まで**（日次と 28 日の表には触らない）。"""
    covered = _days(FIRST, 50)
    store = Store(covered)
    for one in covered:
        store.stored[profile_path(one, profile.PROFILE_NAME)] = b"28 days"
        store.stored[_long_path(one)] = b"84 days"
    day = covered[-1]
    pruned = job.prune_and_record(store, day, job.PRUNE_MAX_PER_RUN, job.LONG)
    assert pruned.removed == tuple(_long_path(one) for one in covered[:3])
    assert store.started == [job.LONG_PRUNE_JOB_NAME] == ["prune_long_profiles"]
    assert all(path.endswith("/long.parquet") for batch in store.removals for path in batch)
    assert profile_path(FIRST, profile.PROFILE_NAME) in store.stored
    assert profile_path(FIRST, profile.DAILY_NAME) in store.stored
    assert job.prune_cutoff(day) == covered[-1] - timedelta(days=job.PROFILE_KEEP_DAYS)


def test_a_long_dry_run_lists_without_removing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**`--long --prune --dry-run` は並べるだけ**（消さず記録もしない）。"""
    covered = _days(FIRST, 40)
    store = Store(covered)
    store.stored |= {_long_path(one): b"84 days" for one in covered}
    assert _run(store, monkeypatch, "--date", f"{covered[-1]}", "--prune", "--dry-run") == 0
    assert (store.removals, store.started) == ([], [])
    printed = json.loads(capsys.readouterr().out)
    assert printed["found"] == [one.isoformat() for one in covered[:5]]
    assert (printed["removed"], printed["pending"], printed["dry_run"]) == ([], 2, True)
