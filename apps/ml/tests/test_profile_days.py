"""日ごとの前日の版（`jobs/profile_days.py`）。**転がしても、その日の窓を足し直したのと同じ。**

見るのは 3 つ。
  1. **漏れない**：基準の日 S は `[S − 窓, S − 1]` だけを読む（S 当日は読まない。CLAUDE.md §2 の 5）
  2. **転がしの誤り**：日が続く・飛ぶ・戻る、のどれでも、足し直した版と同じになる
  3. **無い日次は飛ばす**（埋めない）。足していない日を引かない
"""

import io
from datetime import date, timedelta
from pathlib import Path
from typing import Final

import pyarrow.parquet as pq
import pytest

from bikechance_ml.features import profile
from bikechance_ml.features.added_columns import DayProfiles
from bikechance_ml.jobs import climate, profile_days
from tests.daily_fixture import daily_for, write_dailies
from tests.test_profile_window import assert_same

#: 日次の在る日（09-07〜10-20）。**途中の 2 日（09-30・10-01）は無い**。
FIRST: Final[date] = date(2026, 9, 7)
LAST: Final[date] = date(2026, 10, 20)
GAPS: Final[frozenset[date]] = frozenset({date(2026, 9, 30), date(2026, 10, 1)})


def _present(day: date) -> bool:
    return FIRST <= day <= LAST and day not in GAPS


def reader(calls: list[date] | None = None) -> profile_days.ReadDaily:
    """手元で日次を作って渡す口（無い日は `None`）。読んだ日を `calls` に残す。"""

    def read(day: date) -> bytes | None:
        if calls is not None:
            calls.append(day)
        if not _present(day):
            return None
        buffer = io.BytesIO()
        pq.write_table(daily_for(day), buffer)
        return buffer.getvalue()

    return read


def expected(day: date, length: int, ports: tuple[tuple[str, str], ...]) -> profile.Lookup:
    """**足し直した版**：`[day − length, day − 1]` の在る日次を、本番の作り方で足す。"""
    window = [day - timedelta(days=offset) for offset in range(length, 0, -1)]
    present = [one for one in window if _present(one)]
    edition = profile.Edition(
        profile.source_day(day), profile.sum_dailies(daily_for(one) for one in present)
    )
    return profile.lookup(edition, ports)


def check(made: DayProfiles, day: date) -> None:
    assert made.short is not None and made.long is not None
    assert_same(made.short, expected(day, profile.PROFILE_DAYS, made.ports))
    assert_same(made.long, expected(day, 84, made.ports))
    assert made.short.day == made.long.day == profile.source_day(day)


@pytest.mark.parametrize(
    "days",
    [
        pytest.param((date(2026, 10, 8), date(2026, 10, 9), date(2026, 10, 10)), id="続く"),
        pytest.param((date(2026, 9, 20), date(2026, 10, 2), date(2026, 10, 21)), id="飛ぶ"),
        pytest.param((date(2026, 10, 15), date(2026, 9, 25)), id="戻る"),
        pytest.param((date(2026, 9, 7), date(2026, 9, 8)), id="最初の日"),
    ],
)
def test_each_day_reads_the_window_before_it(days: tuple[date, ...]) -> None:
    """**転がしても、その日の窓を足し直したのと同じ**（続く・飛ぶ・戻る・日次の無い最初の日）。"""
    for day, made in zip(
        days, profile_days.day_profiles(reader(), days, ("fl", "lg")), strict=True
    ):
        check(made, day)


def test_the_base_day_itself_is_never_read() -> None:
    """**漏れない**：基準の日の日次も、それより後の日次も読まない（前日まで）。"""
    calls: list[date] = []
    day = date(2026, 10, 10)
    next(profile_days.day_profiles(reader(calls), (day,), ("fl", "lg")))
    assert calls and max(calls) == day - timedelta(days=1)
    assert min(calls) == day - timedelta(days=84)


def test_the_first_day_has_no_cell() -> None:
    """**前日までに日次が無ければ、セルは無い**（データの始まりの日。欠けとして引ける）。"""
    made = next(profile_days.day_profiles(reader(), (FIRST,), ("fl", "lg")))
    assert made.short is not None and made.short.keys.size == 0
    assert made.long is not None and made.long.keys.size == 0


def test_only_the_windows_of_the_families_are_made() -> None:
    """**族が読む窓だけ作る**（v5-fl は 84 日を作らない。読む日次も 28 日ぶん）。"""
    calls: list[date] = []
    day = date(2026, 10, 10)
    made = next(profile_days.day_profiles(reader(calls), (day,), ("fl",)))
    assert made.long is None and made.short is not None
    assert min(calls) == day - timedelta(days=profile.PROFILE_DAYS)


def test_the_needed_days_cover_the_longest_window() -> None:
    days = (date(2026, 12, 1), date(2026, 12, 3))
    needed = profile_days.needed_days(days, ("fl", "lg"))
    assert needed[0] == date(2026, 12, 1) - timedelta(days=84)
    assert needed[-1] == date(2026, 12, 2)
    assert profile_days.needed_days(days, ()) == ()
    assert profile_days.needed_days((), ("fl",)) == ()


def test_the_ports_are_those_in_the_read_dailies() -> None:
    """**和の配列の添字はポートの並びで決まる**——読む日次に在るポートを並べたもの。"""
    day = date(2026, 10, 10)
    made = next(profile_days.day_profiles(reader(), (day,), ("fl",)))
    assert made.ports == tuple(sorted(made.ports))
    assert len(made.ports) == 3


def test_the_daily_reader_reads_each_day_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**日次は 1 度だけ取る**（Storage を 3 度叩かない）。無い日も `None` で覚える。"""
    days = (date(2026, 10, 1), date(2026, 10, 2))
    root = write_dailies(tmp_path, days[:1])
    counted: list[str] = []
    original = climate.read_bytes

    def counting(source: climate.Downloads | None, path: str, local: Path | None) -> bytes | None:
        counted.append(path)
        return original(None, path, local)

    monkeypatch.setattr(climate, "read_bytes", counting)
    read = profile_days.daily_reader(None, root)
    for _ in range(3):
        assert read(days[0]) is not None
        assert read(days[1]) is None
    assert len(counted) == 2


def test_the_columns_from_the_reader_match_the_files(tmp_path: Path) -> None:
    """手元の写し（`--local`）から読んでも、作り物の日次と同じ版になる。"""
    day = date(2026, 10, 10)
    window = [day - timedelta(days=offset) for offset in range(1, 85)]
    root = write_dailies(tmp_path, [one for one in window if _present(one)])
    read = profile_days.daily_reader(None, root)
    check(next(profile_days.day_profiles(read, (day,), ("fl", "lg"))), day)
