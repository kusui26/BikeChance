"""推論が読むポートプロファイルの版（W6 の PR D、W6-04・W6-05。84 日の表は開発プランの D-54）。

**前日の版を、要る行群だけ Range 要求で読む。** まだ無ければ 1 つ古い版（最大 2 日前。契約 32）。
学習が読む版と同じ規則（`profile.source_day`）で、どの版を読んだかは必ず記録に残る。

**どんな失敗でも止めない**（W6-05）。読めなければ `edition` が None で、理由が `reason` に残る。
その周期に何を配るかは、読んだ側が版ごとに決める（契約 33）。

  * `read_short`：28 日の表（`profile.parquet`）。`prof_*` が引く到着の枠。**流れの列（FL）を
    読む版を配る周期だけ**、いまの枠から到着の枠まで読む（`added_columns.short_cells`）
  * `read_rest`：28 日の表の、**まだ読んでいない枠**。shadow だけが FL を読む周期に、active を
    配った後で読み足す（shadow のために、active の読みを広げない。契約 34）
  * `read_long`：84 日の表（`long.parquet`）。長いプロファイルの列（LG）が引く到着の枠。
    **LG の列を足す周期だけ**読む

2 つの表の日付は、別々に下がりうる（片方だけ前日の版がまだ無い朝）。当てはめは同じ日の版を
使うが、1 日ずれた窓の和はほとんど同じなので、無いほうに合わせて両方を下げることはしない。
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Final

from bikechance_ml.features import added_columns, profile
from bikechance_ml.features.grid import jst_date, profile_path
from bikechance_ml.io import range_file
from bikechance_ml.io.supabase import PARQUET_BUCKET, error_label
from bikechance_ml.jobs.timing import ms_since

#: 何日前までさかのぼって探すか（W6-04、契約 32）。**前日の版は 00:40 JST の回が置く**
#: （Actions の遅れで 2 時間前後）ので、それまでの周期は 1 つ古い版を読む。
PROFILE_FALLBACK_DAYS: Final[int] = 2

#: 読む表が無かったときの理由。
MISSING: Final[str] = "missing"

#: 引くセル `(曜日種別, 枠)`。
type Cells = Sequence[tuple[str, int]]


@dataclass(frozen=True)
class ProfileRead:
    """推論が読んだプロファイルの版（W6 の PR D）。**読めなければ `edition` は None。**"""

    edition: profile.Edition | None
    #: **実際に落としたバイト数**（フッタ・読み直し・無い版の確かめ・止まった読みも含む）。
    #: 28 日の表は、到着の枠だけなら **1 周期 2 MB 未満**が約束（J2 の完了条件 3）。v5 の森を歩く
    #: 周期は 2.0〜2.5 MB（13 枠）と、84 日の表の 1.7〜1.9 MB（12/24 に本番の版で測った）
    bytes_read: int
    #: 読むのに掛かった時間（無い版を確かめる往復・読み・形の確かめを含む）
    load_ms: int
    #: 読めなかった理由。`missing`（どの日の版も無い）か `failed:<例外の種類>`。読めたら None
    reason: str | None
    #: 読むと決めて読めたセル。**ここに無いセルは「表に無い」のではなく「読んでいない」**
    cells: frozenset[tuple[str, int]] = frozenset()


def read_short(
    source: range_file.FetchesRanges,
    at: datetime,
    holidays: frozenset[date],
    families: Sequence[str] = (),
) -> ProfileRead:
    """28 日の表。**`families` は、配る版が読む列の族**（FL があれば、読む枠が増える）。"""
    return _read(
        source,
        _edition_days(at),
        profile.PROFILE_NAME,
        lambda: added_columns.short_cells(families, at, holidays),
    )


def read_rest(
    source: range_file.FetchesRanges, held: ProfileRead, cells: Cells
) -> ProfileRead | None:
    """28 日の表の、`cells` のうち**まだ読んでいないセル**。足りていれば None（要求も送らない）。

    読むのは**先に読んだのと同じ日の版だけ**——途中で新しい版が置かれても、1 行の中に 2 つの日の
    版を混ぜない。
    """
    rest = tuple(sorted(set(cells) - held.cells))
    if held.edition is None or not rest:
        return None
    return _read(source, (held.edition.day,), profile.PROFILE_NAME, lambda: rest)


def read_long(
    source: range_file.FetchesRanges, at: datetime, holidays: frozenset[date]
) -> ProfileRead:
    """84 日の表。引くのは到着の枠だけ（`prof_*` と同じセル）。"""
    return _read(
        source,
        _edition_days(at),
        profile.LONG_NAME,
        lambda: profile.serving_cells(at, holidays),
    )


def _read(
    source: range_file.FetchesRanges, days: Sequence[date], name: str, cells: Callable[[], Cells]
) -> ProfileRead:
    """**`days` の順に版を探し、在る 1 つめを読む。** 要る行群だけ。どんな失敗でも止めない。

    **握り潰しにはならない**——失敗の種類は `reason` に残る（Storage の不調・前の並びの版・
    壊れた版・知らない失敗）。**下がるのは無いときだけ**：在るのに読めない版を飛ばして古い版を
    使うと、読むはずの版と記録が食い違う。
    """
    started = time.monotonic_ns()
    counted = _Counted(source)
    try:
        wanted = tuple(cells())
        edition = _first_edition(counted, days, name, wanted)
    except Exception as cause:
        reason = f"failed:{error_label(cause)}"
        return ProfileRead(None, sum(counted.sizes), ms_since(started), reason)
    missing = None if edition is not None else MISSING
    return ProfileRead(edition, sum(counted.sizes), ms_since(started), missing, frozenset(wanted))


@dataclass
class _Counted:
    """Range 要求で**実際に落としたバイト**を数える口（読み直し・無い版の確かめ・失敗も含む）。

    **並行に呼ばれる**（`io/fanout`）。数は足し込まずに `append` で残す——CPython の
    `list.append` は 1 つの操作なので、並行でも取りこぼさない。
    """

    source: range_file.FetchesRanges
    sizes: list[int] = field(default_factory=list)

    def download_range(self, bucket: str, path: str, byte_range: str) -> range_file.Piece | None:
        piece = self.source.download_range(bucket, path, byte_range)
        self.sizes.append(0 if piece is None else len(piece.body))
        return piece


def _edition_days(at: datetime) -> list[date]:
    """読みに行く版の日（新しい順）。**1 つ目は学習と同じ `source_day`**（前日）。"""
    first = profile.source_day(jst_date(at))
    return [first - timedelta(days=back) for back in range(PROFILE_FALLBACK_DAYS)]


def _first_edition(
    source: range_file.FetchesRanges, days: Sequence[date], name: str, cells: Cells
) -> profile.Edition | None:
    """在る中でいちばん新しい版。**無い版の確かめは末尾の 1 往復だけ**で済む（本文は無い）。"""
    reads = (_read_edition(source, day, name, cells) for day in days)
    return next((one for one in reads if one is not None), None)


def _read_edition(
    source: range_file.FetchesRanges, day: date, name: str, cells: Cells
) -> profile.Edition | None:
    """1 日ぶんの版の、要る行群だけを読む。**無ければ None。** 読めたら形を確かめる。"""
    read = range_file.read_row_groups(
        source,
        PARQUET_BUCKET,
        profile_path(day, name),
        lambda metadata: profile.wanted_groups(metadata, cells),
    )
    if read is None:
        return None
    edition = profile.Edition(day=day, table=read.table)
    profile.check_edition(edition)
    return edition
