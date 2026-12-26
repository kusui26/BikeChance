"""ポートプロファイル（開発プラン §6.3 の「ポート履歴プロファイル」、W5 プラン §6.2）。

**「このポートの、この曜日種別の、この 15 分枠は、ふだんどうか」を数える。**

**これは B2（気候値）と同じ量である**（W5-01）。開発プラン §6.3 の `prof_p_bike` と
§7.1 の B2 は、**同じ `(ポート, 曜日種別, 15 分枠)` のセルを別の名前で呼んでいる**。
別々に作れば 2 つの実装が 2 つの数を出すので、**表を 1 つにして両方がそこから引く**。

**抽出した `features/` からは作らない**（W5-02）。1 セル 1 日あたりの行は**抽出後
1.62 行（中央 1）**しか無く、**全格子なら 3 点**（288 格子点 ÷ 96 枠）である
（W5 プラン §2.3d の実測）。気候値が痩せていたのは日数ではなく抽出のせいだった。

**28 日を待たない**（W5-03）。セルごとに `n_days` を持ち、**下限は読む側が決める**。
`capacity_est` が `capacity_days` を持つのと同じ作法である。

**数えるだけで、割らない。** 率（`n_bike_ok / n`）にすると 28 日ぶんを足せなくなるし、
**分母の取り方を先に決めてしまう**——休止していた時間を分母に入れるかどうかは読む側の
判断で、そのために `n_suspended` を別に数えてある。

**ここは純粋な部分だけを持つ。** Parquet を読むのも置くのも `jobs/build_profiles.py`。

**`profile.parquet` は配信が部分読みする並びで書く**（W5 の契約 28、W6 の PR C）。並びは
`PROFILE_ORDER`（`dow_type, slot15, system_id, station_id`）で、**1 行群 ＝ 1 つの
`(dow_type, slot15)`**。並べるのは `_fold` の 1 か所で、行群の区切りは `row_groups` が出す。
**推論が 1 周期に要るセル**（`serving_cells`）と、**それを持つ行群**（`wanted_groups`）も
ここで決める（W6 の PR D）——並びの約束を知っているのがここだからである。

**特徴量（`prof_*`）もここから引く**（W5 プラン §6.10 の PR J1）。引き方は `Lookup` の 1 つで、
学習（`build_day`）も推論（`build_now`）も同じものを通る。
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final

import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from bikechance_ml.features import asof, exclude, flow, labels
from bikechance_ml.features.arrays import Bools, Float32, Float64, Int16, Int32, Int64
from bikechance_ml.features.calendar import DOW_TYPE_ORDER, DowType, day_type, dow_type
from bikechance_ml.features.constants import GRID_MINUTES, HORIZONS_MIN, MISSING
from bikechance_ml.features.grid import Grid, build_grid, jst_date, jst_minute_of_day
from bikechance_ml.features.schema import PROFILE_COLUMNS

_MINUTES_PER_DAY: Final[int] = 24 * 60

#: 1 枠の長さ（分）。
SLOT_MINUTES: Final[int] = 15

#: 1 日を 15 分で割った枠の数。**`baselines/climatology.py` の `SLOTS_PER_DAY` と同じ値**
#: でなければ、B2 のセルとプロファイルのセルが別のものになる（W5-01）。
SLOTS_PER_DAY: Final[int] = _MINUTES_PER_DAY // SLOT_MINUTES

#: 1 枠に入る 5 分格子点の数。**3**（15 ÷ 5）。`daily` の `n` の上限でもある。
GRID_POINTS_PER_SLOT: Final[int] = SLOT_MINUTES // GRID_MINUTES

#: プロファイルの窓（日）。開発プラン §6.3 の「過去 28 日（前日まで）」。
#: **待つための数ではなく、忘れるための数である**（W5-03）。
PROFILE_DAYS: Final[int] = 28

#: 表の形の版。**列や意味を変えたら上げる**（`REFERENCE_SET` と同じ作法）。
PROFILE_SET: Final[str] = "p0"

#: 出力ファイルの名前。パスは `grid.profile_path` が組み立てる。
DAILY_NAME: Final[str] = "daily"
PROFILE_NAME: Final[str] = "profile"
#: **84 日の表**（v5 の LG の列が引く。E4、開発プランの D-54）。列・並び・書き方は `profile` と
#: 同じで、窓の長さ（`long_profile.LONG_PROFILE_DAYS`）だけが違う。作るのは `jobs/build_profiles.py`
LONG_NAME: Final[str] = "long"

#: セルを決める鍵。
KEY_COLUMNS: Final[tuple[str, ...]] = ("system_id", "station_id", "dow_type", "slot15")

#: `profile.parquet` の並び（**W5 の契約 28**）。鍵は `KEY_COLUMNS` と同じ 4 つで、
#: 並べる順だけが違う。
#:
#: **配信は、この並びに依存して 1 周期ぶんの行群だけを落とす**（W5 プラン §6.10 の「先に
#: 測った」②′。いちばん重い平日の周期で 1.56 MB：9/26 の版と `build_profiles.profile_bytes`
#: の書き方。W6 プランの所見 204）。前の並び `system_id, station_id, …` では、どの行群も全 96 枠・
#: 全 3 曜日種別を含むので、絞ってもファイル全体（9/26 の版で 19.3 MB）を落とす。崩れても例外は
#: 出ず、**下りが黙って 10 倍になる**——だから並べる所を `_fold` の 1 か所にし、書く前に確かめる。
PROFILE_ORDER: Final[tuple[str, ...]] = ("dow_type", "slot15", "system_id", "station_id")

#: 行群を切る鍵。**1 行群 ＝ 1 つの `(dow_type, slot15)`**（**行数ではなく鍵の変わり目で切る**。
#: セルの数は枠ごとに揃っていないので、行数で切ると境目がずれて 1 周期が触る群が増える）。
ROW_GROUP_KEY: Final[tuple[str, ...]] = PROFILE_ORDER[:2]

#: 足し合わせる列と型。**鍵以外はすべて和である**（だから転がせる）。
#:
#: `sum_rentals_60` / `sum_returns_60` は **60 分の移動窓の合計の和**である
#: （`features/flow.py` の `rentals_60` をそのまま足したもの）。「その 15 分枠で
#: 何台出たか」ではない——**`n` で割れば「この時間帯の 1 時間あたりの流量」**になり、
#: 開発プラン §6.3 の `prof_rentals_per_hour` がそれである。**名前で単位が分かるようにする。**
SUM_TYPES: Final[dict[str, pa.DataType]] = {
    # 1 日は最大 3、28 日でも 84。**窓を延ばすなら型を見直す**——84 日の表（`LONG_NAME`）でも
    # 252 と日数 84 で int16 に収まる（E4 で見直した。本番の 09-26〜12-18 の 84 日で、`n` の
    # 最大 171・日数の最大 57・`sum_bikes_sq` の最大 169 万。int32 の和にも十分な余白がある）。
    # **足し込みの型変換は溢れたら止まる**（`_fold` の `cast` は安全な変換）ので、黙って回らない
    "n": pa.int16(),
    "n_suspended": pa.int16(),
    "n_bike_ok": pa.int16(),
    "n_dock_ok": pa.int16(),
    "sum_bikes": pa.int32(),
    "sum_bikes_sq": pa.int32(),
    "sum_rentals_60": pa.int32(),
    "sum_returns_60": pa.int32(),
}

SUM_COLUMNS: Final[tuple[str, ...]] = tuple(SUM_TYPES)


def _schema(*, with_days: bool) -> pa.Schema:
    fields = [
        pa.field("system_id", pa.string(), nullable=False),
        pa.field("station_id", pa.string(), nullable=False),
        # **その日は 1 種別しか無い**（`daily`）。`profile` には 3 種別が並ぶ
        pa.field("dow_type", pa.string(), nullable=False),
        # 15 分枠（0〜95）。**B2 の `slot15` と同じ切り方**
        pa.field("slot15", pa.int16(), nullable=False),
    ]
    if with_days:
        # **セルに寄与した日数。** 読む側の下限（`baselines/climatology.py` の
        # `MIN_CELL_DAYS`）はこれで判定する。**ここでは切らない**——切ると転がし
        # （`profile(D-1) + daily(D) - daily(D-28)`）で落としたセルの累計が戻らなくなる
        fields.append(pa.field("n_days", pa.int16(), nullable=False))
    fields.extend(pa.field(name, SUM_TYPES[name], nullable=False) for name in SUM_COLUMNS)
    return pa.schema(fields)


#: `daily.parquet` の列（1 日ぶんの素の集計）。
DAILY_SCHEMA: Final[pa.Schema] = _schema(with_days=False)

#: `profile.parquet` の列（直近 `PROFILE_DAYS` 日の累計）。
PROFILE_SCHEMA: Final[pa.Schema] = _schema(with_days=True)

#: 読み込む余白（時間）。as-of の上限（10 分）と流量の窓（60 分）を覆う最小の整数時間に
#: 1 時間の余裕を足したもの。**ラベルも同時刻履歴も要らない**ので、学習の 25 時間は要らない。
LOOKBACK_HOURS: Final[int] = 2


class SchemaMismatchError(ValueError):
    """読んだ表の列が契約と違う。**足りない列を捏造しない**（W3 プラン §12 の 97）。"""


class LayoutError(ValueError):
    """表が契約 28 の並びになっていない。**そのまま書くと、配信の下りが黙って 10 倍になる。**"""


@dataclass(frozen=True)
class DayInputs:
    """1 日ぶんを数えるのに要るもの。**参照スナップショットも天気も要らない。**

    ポートの並びは**その日の観測から作る**（`station_keys`）。参照スナップショットを
    要求すると、プロファイルが `build_reference` の後でしか作れなくなる——**数えるのに
    要らないものを前提にしない。**
    """

    day: date
    table: pa.Table
    holidays: frozenset[date]


def station_keys(table: pa.Table) -> tuple[tuple[str, str], ...]:
    """その日に現れた `(system_id, station_id)` を昇順に並べる。

    **台帳を持ち込まない。** 観測が無いポートはどのみち 1 点も数えられないので、
    表に出す意味が無い（`n = 0` の行を作らない）。
    """
    if table.num_rows == 0:
        return ()
    columns = ["system_id", "station_id"]
    seen = (
        table.select(columns)
        .group_by(columns)
        .aggregate([])
        .sort_by([(one, "ascending") for one in columns])
    )
    return tuple(
        zip(
            seen.column("system_id").to_pylist(),
            seen.column("station_id").to_pylist(),
            strict=True,
        )
    )


def day_dow_type(day: date, holidays: frozenset[date]) -> DowType:
    """その JST 暦日の曜日種別。**`features/build.py` と同じ関数を通る。**"""
    return dow_type(day_type(day, holidays))


def source_day(day: date) -> date:
    """基準時刻が `day` のとき、**どの日の版を読むか**。答えは**前日**。

    開発プラン §6.2 のリーク防止：「ポート単位の履歴プロファイルは、`t` の**前日
    23:59 まで**のデータで計算した値のみ使う」。`profile(D)` は **D 当日まで**を
    含むので（`build_reference` の `reference(D)` と同じ作法）、`D + 1` の基準時刻が
    読んでよいのは `profile(D)` である。

    **1 行の関数を置くのは、これを 2 か所で書かせないため。** 学習（`build_features`）も
    推論（`jobs/infer.py`）も同じ規則で読む——**「学習は前日、推論は最新」にすると、
    そこが新しい train/serve skew になる**（`read_reference` と同じ理由）。
    """
    return day - timedelta(days=1)


def build_day(inputs: DayInputs) -> pa.Table:
    """1 日ぶんの素の集計（`daily.parquet`）。

    **全格子で数える。** 1 ポート 1 日あたり 288 点、1 枠につき 3 点である（W5-02）。
    """
    keys = station_keys(inputs.table)
    if not keys:
        return DAILY_SCHEMA.empty_table()
    grid = build_grid(inputs.day, lookback_hours=LOOKBACK_HOURS, lookahead_hours=0)
    counted = _count(inputs.table, keys, grid)
    return _to_table(keys, counted, day_dow_type(inputs.day, inputs.holidays))


@dataclass(frozen=True)
class Counted:
    """セルごとの和。`port` は `keys` の添字、`slot` は 0〜95。"""

    slot: Int16
    port: Int32
    values: dict[str, Int64]


def _count(table: pa.Table, keys: Sequence[tuple[str, str]], grid: Grid) -> Counted:
    """格子点の状態をセルに畳む。**割らない。数えるだけ。**"""
    observations = asof.to_observations(table, keys)
    row = asof.as_of_feature(observations, grid.times_ms)[:, grid.day_slice()]
    bikes = asof.gather(observations.bikes, row, MISSING)
    docks = asof.gather(observations.docks, row, MISSING)
    flags = asof.gather(observations.flags, row, MISSING)
    flows = flow.compute_flow(observations)
    return _accumulate(
        usable=usable_points(
            keys=keys,
            feature_row=row,
            observed_at_ms=asof.gather(observations.observed_at_ms, row, 0),
            grid_ms=np.asarray(grid.day_times_ms(), dtype=np.int64)[None, :],
            bikes=bikes,
            docks=docks,
        ),
        bikes=bikes,
        docks=docks,
        flags=flags,
        rentals=asof.gather(flows.rentals, row, 0),
        returns=asof.gather(flows.returns, row, 0),
        n_ports=len(keys),
    )


def usable_points(
    *,
    keys: Sequence[tuple[str, str]],
    feature_row: Int32,
    observed_at_ms: Int64,
    grid_ms: Int64,
    bikes: Int16,
    docks: Int16,
) -> Bools:
    """数えてよい格子点。**`features/exclude.py` の部品をそのまま使う**（契約 6）。

    **`exclude_at_base` はそのまま使えない**——あれは基準時刻 `t` の側の除外で、
    **休止も落とす**。プロファイルには `t` が無く、休止した時間を分母に入れるかは
    読む側の判断なので、ここでは落とさずに `n_suspended` として数える。

    残りの 4 つ（実在しないポート・as-of が無い・観測が古すぎる・観測されていない）は
    **`exclude_at_base` と同じ判定**であり、`tests/test_features_profile.py` が
    「休止を除けば両者は一致する」ことを機械で固定している。
    """
    phantom = np.broadcast_to(exclude.phantom_mask(keys)[:, None], feature_row.shape)
    fresh = ~exclude.too_old(grid_ms, observed_at_ms, feature_row)
    return np.asarray(
        ~phantom & (feature_row != asof.NO_ROW) & (bikes != MISSING) & (docks != MISSING) & fresh,
        dtype=np.bool_,
    )


def _accumulate(
    *,
    usable: Bools,
    bikes: Int16,
    docks: Int16,
    flags: Int16,
    rentals: Int32,
    returns: Int32,
    n_ports: int,
) -> Counted:
    """`(ポート × 格子点)` の行列を `(ポート × 枠)` に畳む。"""
    slot_of = np.arange(usable.shape[1]) // GRID_POINTS_PER_SLOT
    cell = np.broadcast_to(np.arange(n_ports)[:, None], usable.shape) * SLOTS_PER_DAY + slot_of
    taken = cell[usable]
    size = n_ports * SLOTS_PER_DAY
    summed = {
        name: np.bincount(taken, weights=values, minlength=size).astype(np.int64)
        for name, values in _terms(usable, bikes, docks, flags, rentals, returns).items()
    }
    index = np.flatnonzero(summed["n"] > 0)
    return Counted(
        slot=np.asarray(index % SLOTS_PER_DAY, dtype=np.int16),
        port=np.asarray(index // SLOTS_PER_DAY, dtype=np.int32),
        values={name: values[index] for name, values in summed.items()},
    )


def _terms(
    usable: Bools, bikes: Int16, docks: Int16, flags: Int16, rentals: Int32, returns: Int32
) -> dict[str, Int64]:
    """格子点 1 つが各列に足す量。**`labels.py` と同じ定義でラベルを数える。**

    `n_bike_ok` は `y_bike(t)` そのもの——「その時刻に借りられたか」で、B2 が当てる
    ラベルと同じ式である（W5-01）。休止していれば 0 になるので、**`n_suspended` を
    分母から引けば「開いていたときに借りられた割合」**が出る。
    """
    taken = bikes[usable].astype(np.int64)
    return {
        "n": np.ones(taken.size, dtype=np.int64),
        "n_suspended": exclude.suspended(flags)[usable].astype(np.int64),
        "n_bike_ok": labels.y_bike(bikes, flags)[usable].astype(np.int64),
        "n_dock_ok": labels.y_dock(docks, flags)[usable].astype(np.int64),
        "sum_bikes": taken,
        "sum_bikes_sq": np.square(taken),
        "sum_rentals_60": rentals[usable].astype(np.int64),
        "sum_returns_60": returns[usable].astype(np.int64),
    }


def _to_table(keys: Sequence[tuple[str, str]], counted: Counted, kind: DowType) -> pa.Table:
    """数えた結果を `daily.parquet` の形にする。**鍵の昇順で書く。**

    ポートの名前は `take` で引く（2 百万行ぶんの Python の繰り返しを作らない）。
    """
    port = pa.array(counted.port)
    return pa.table(
        {
            "system_id": pa.array([one[0] for one in keys]).take(port),
            "station_id": pa.array([one[1] for one in keys]).take(port),
            "dow_type": pa.array([kind] * len(counted.slot), type=pa.string()),
            "slot15": counted.slot,
            **{name: counted.values[name] for name in SUM_COLUMNS},
        },
        schema=DAILY_SCHEMA,
    )


# ── 転がす（純粋）──────────────────────────────────────────────
def roll(previous: pa.Table | None, today: pa.Table, expired: pa.Table | None) -> pa.Table:
    """`profile(D) = profile(D-1) + daily(D) - daily(D-28)`。

    **28 日ぶんを毎日読み直さない**（1 回 150〜400 MB になる）。`build_reference` の
    `capacity_daily_max` と同じ持ち回りで、読むのは 3 ファイルだけである（W5-05）。

    **無い日は飛ばす。** `previous` が無ければ当日だけ、`expired` が無ければ引かない。
    **足りないことは `n_days` に出る**ので、黙って埋めない。
    """
    require_schema(today, DAILY_SCHEMA)
    parts = [_as_profile(today, +1)]
    if previous is not None:
        require_schema(previous, PROFILE_SCHEMA)
        parts.insert(0, previous)
    if expired is not None:
        require_schema(expired, DAILY_SCHEMA)
        parts.append(_as_profile(expired, -1))
    return _fold(parts)


def sum_dailies(dailies: Iterable[pa.Table]) -> pa.Table:
    """`daily` を素直に足し合わせる。**転がしの答え合わせ**（検算）と、作り直しに使う。

    転がし（`roll`）と結果が食い違えば、どこかで足し引きが崩れている。**毎日の転がしには
    使わない**（28 ファイルを読むことになる）。入口は `build_profiles --from-dailies`（D-28）。

    **1 日ずつ畳む。** 全日を 1 つの表につないでから畳むと、17 日ぶんで山が **11.7 GB**
    になった（2026-09-24、手元の `peak memory footprint`）。1 日ずつなら **5.7 GB**（7 日ぶんで
    4.2 GB）。残る山は**文字列 3 列を鍵にした `group_by` の 1 段ぶん**で、毎日の転がし（`roll`）と
    同じ `_fold` である（pyarrow 自身の確保の最大が 7.3 GB。解放を毎段呼んでも変わらない）。
    和は足す順に依らず、どの段でも足すだけ（引かない）なので `n_days > 0` で消えるセルも
    無い——**畳み方を変えても結果は同じ表になる**（`tests/test_build_profiles.py` と、本番の
    3 日ぶんでバイト単位で確かめた）。渡すのが生成器なら、**読んだそばから畳んで捨てられる**。
    """
    total: pa.Table | None = None
    for one in dailies:
        require_schema(one, DAILY_SCHEMA)
        added = _as_profile(one, +1)
        total = _fold([added] if total is None else [total, added])
    return PROFILE_SCHEMA.empty_table() if total is None else total


def _as_profile(daily: pa.Table, sign: int) -> pa.Table:
    """`daily` を `profile` の形にする。`sign = -1` なら**すべての和を反転**する。"""
    scale = pa.scalar(sign, type=pa.int16())
    columns: dict[str, pa.ChunkedArray | pa.Array] = {
        name: daily.column(name) for name in KEY_COLUMNS
    }
    columns["n_days"] = pa.array(np.full(daily.num_rows, sign, dtype=np.int16))
    columns.update(
        {name: pc.multiply(daily.column(name), scale.cast(SUM_TYPES[name])) for name in SUM_COLUMNS}
    )
    return pa.table(columns, schema=PROFILE_SCHEMA)


def _fold(parts: Sequence[pa.Table]) -> pa.Table:
    """鍵でまとめて足す。**`n_days` が 0 以下になったセルは消す。**

    引いた日にしか寄与が無かったセルは、引いたあと空になる。**0 の行を残すと表が
    単調に太り、「1 度も観測していない」と「28 日前に観測した」が区別できなくなる。**

    **契約 28 の並び（`PROFILE_ORDER`）で返す。** `profile` の表を作るのはここだけ
    （`roll`・`sum_dailies`）なので、並べる所も 1 つで済む。読み手はどれも並びに依存しない
    （`Lookup`・`profile_climatology.cells` は鍵で引き、`summarize` は束ねる）——並びが効くのは
    ファイルの行群だけである。
    """
    joined = pa.concat_tables(parts)
    if joined.num_rows == 0:
        return PROFILE_SCHEMA.empty_table()
    totals = ("n_days", *SUM_COLUMNS)
    grouped = joined.group_by(list(KEY_COLUMNS)).aggregate([(one, "sum") for one in totals])
    alive = grouped.filter(pc.greater(grouped.column("n_days_sum"), 0))
    columns: dict[str, pa.ChunkedArray | pa.Array] = {
        name: alive.column(name) for name in KEY_COLUMNS
    }
    columns.update(
        {one: alive.column(f"{one}_sum").cast(PROFILE_SCHEMA.field(one).type) for one in totals}
    )
    built = pa.table(columns, schema=PROFILE_SCHEMA)
    return built.sort_by([(one, "ascending") for one in PROFILE_ORDER])


def row_groups(table: pa.Table) -> tuple[tuple[int, int], ...]:
    """`profile.parquet` の行群の区切り（`(始まり, 終わり)` の並び。**1 つの `(dow_type, slot15)`
    ＝ 1 行群**。W5 の契約 28）。

    **並びを確かめてから切る。** 同じ `(dow_type, slot15)` が 1 か所に固まり、昇順に並んで
    いなければ `LayoutError`——`_fold` が並べた表なら必ず通る。行群の中のポートの並びは
    `_fold` が決め、ここでは見ない（配信が落とす量には効かない）。
    """
    require_schema(table, PROFILE_SCHEMA)
    if table.num_rows == 0:
        return ()
    group = _group_ids(table)
    changes = np.flatnonzero(np.diff(group)) + 1
    starts = np.concatenate([np.zeros(1, dtype=np.int64), changes])
    stops = np.concatenate([changes, np.asarray([len(group)], dtype=np.int64)])
    if bool(np.any(np.diff(group[starts]) <= 0)):
        raise LayoutError("(dow_type, slot15) が 1 か所に固まって昇順に並んでいない")
    return tuple(zip(starts.tolist(), stops.tolist(), strict=True))


def _group_ids(table: pa.Table) -> Int64:
    """行ごとの行群の鍵（`ROW_GROUP_KEY`）を 1 本の整数にする。

    曜日種別は `DOW_TYPE_ORDER` の番号にする。`DOW_TYPE_ORDER` は名前の昇順なので、
    **文字列で並べた表と同じ順に番号が増える**。
    """
    dow_name, slot_name = ROW_GROUP_KEY
    index = pc.index_in(table.column(dow_name), value_set=pa.array(DOW_TYPE_ORDER))
    if index.null_count:
        raise LayoutError(f"知らない曜日種別がある（{DOW_TYPE_ORDER} のどれでもない）")
    dow = np.asarray(index.to_numpy(zero_copy_only=False), dtype=np.int64)
    return np.asarray(dow * SLOTS_PER_DAY + _int64(table, slot_name), dtype=np.int64)


def wanted_groups(metadata: pq.FileMetaData, cells: Iterable[tuple[str, int]]) -> tuple[int, ...]:
    """`cells` のどれかを持つ行群の番号（昇順。W6 の PR D）。**契約 28 の揃えでなければ止める。**

    行群の鍵（`ROW_GROUP_KEY`）の統計の最小と最大で選ぶ——PR C の書き手は、この 2 列にだけ
    統計を書く（W6 プランの所見 204）。**1 つの行群が 2 組以上の `(dow_type, slot15)` を持てば
    `LayoutError`**：前の並び（ポートが先）の版は、どの行群も全枠を含むので、選ぶと丸ごと落とす
    ことになる（下りが黙って 10 倍。W5 の契約 28）。**読まずに止め、理由を記録に残させる。**
    """
    wanted = frozenset(cells)
    positions = [metadata.schema.names.index(name) for name in ROW_GROUP_KEY]
    keys = [
        _stats_key(metadata.row_group(index), positions) for index in range(metadata.num_row_groups)
    ]
    return tuple(index for index, key in enumerate(keys) if key in wanted)


def _stats_key(group: pq.RowGroupMetaData, positions: Sequence[int]) -> tuple[str, int]:
    """行群の `(dow_type, slot15)`。**統計の最小と最大が等しい**ことを確かめて取る。"""
    stats = [group.column(position).statistics for position in positions]
    if any(one is None or not one.has_min_max for one in stats):
        raise LayoutError("行群を選ぶ鍵に統計が無い（契約 28 の書き方でない）")
    if any(one.min != one.max for one in stats):
        raise LayoutError(
            "1 つの行群に 2 組以上の (dow_type, slot15) がある（契約 28 の並びでない）"
        )
    return (str(stats[0].min), int(stats[1].min))


def require_schema(table: pa.Table, schema: pa.Schema) -> None:
    """**ファイル自身の列**が契約どおりか（W3 プラン §12 の 97 と同じ理由）。"""
    if table.schema.names != schema.names:
        raise SchemaMismatchError(f"プロファイルの列が違う: {table.schema.names}")


# ── 読む（純粋）────────────────────────────────────────────────
def summarize(profile: pa.Table, *, serve_days: Mapping[str, int | None]) -> dict[str, object]:
    """報告用の要約。**読む側が実際に配るセルの数**を中心に出す。

    **下限は受け取る**（既定を持たない）。下限を決めるのは読む側
    （`baselines/climatology.py` の `SERVE_DAYS`。**曜日種別ごと**、D-37）で、ここに既定を
    置くと**同じ数が 2 か所に在る**ことになる——以前はそうで、検査で等しさを縛っていた。
    `None` の曜日種別は配らないので、使えるセルは 0 と数える。
    """
    if profile.num_rows == 0:
        return {"cells": 0, "usable_cells": 0, "ports": 0}
    days = profile.column("n_days")
    usable = _meets_floor(profile, serve_days)
    return {
        "cells": profile.num_rows,
        "usable_cells": int(pc.sum(usable).as_py() or 0),
        "ports": _distinct_ports(profile),
        "serve_days": dict(serve_days),
        "days_max": int(pc.max(days).as_py() or 0),
        "by_dow_type": _by_dow_type(profile, usable),
        "suspended_share": _suspended_share(profile),
    }


def _meets_floor(profile: pa.Table, serve_days: Mapping[str, int | None]) -> pa.ChunkedArray:
    """行ごとに、**その曜日種別の下限**に日数が届いているか。配らない種別は偽。"""
    names = list(serve_days)
    floors = pa.array([serve_days[name] for name in names], type=pa.int64())
    need = pc.take(floors, pc.index_in(profile.column("dow_type"), value_set=pa.array(names)))
    met = pc.greater_equal(profile.column("n_days").cast(pa.int64()), need)
    # 下限が無い（配らない・知らない種別）の行は比べられず空になる——使えないと数える
    return pc.fill_null(met, False)


def _distinct_ports(profile: pa.Table) -> int:
    columns = ["system_id", "station_id"]
    return int(profile.select(columns).group_by(columns).aggregate([]).num_rows)


def _by_dow_type(profile: pa.Table, usable: pa.ChunkedArray) -> dict[str, dict[str, int]]:
    """曜日種別ごとのセル数。**週末のセルが 0 のままかどうかがここに出る**（§2.3c）。"""
    counted = (
        profile.append_column("usable", usable)
        .group_by(["dow_type"])
        .aggregate([("usable", "sum"), ("n_days", "max"), ("slot15", "count")])
    )
    return {
        str(kind): {
            "cells": int(cells),
            "usable": int(ok or 0),
            "days_max": int(days or 0),
        }
        for kind, cells, ok, days in zip(
            counted.column("dow_type").to_pylist(),
            counted.column("slot15_count").to_pylist(),
            counted.column("usable_sum").to_pylist(),
            counted.column("n_days_max").to_pylist(),
            strict=True,
        )
    }


def _suspended_share(profile: pa.Table) -> float:
    """全格子点のうち休止していた割合。**分母をどう取るかの判断材料**（W5 プラン §6.2）。"""
    total = int(pc.sum(profile.column("n")).as_py() or 0)
    if total == 0:
        return 0.0
    return round(int(pc.sum(profile.column("n_suspended")).as_py() or 0) / total, 6)


# ── 特徴量として引く（純粋。W5 プラン §6.10 の PR J1）──────────────
#: 日数の列。**NULL にしない**（0 ＝ 履歴が無い）。値の列とは扱いが違うので名前で分ける。
DAYS_COLUMN: Final[str] = "prof_n_days"

#: 値の列（`features/schema.py` の `PROFILE_COLUMNS` から日数を除いたもの）。
VALUE_COLUMNS: Final[tuple[str, ...]] = tuple(
    name for name in PROFILE_COLUMNS if name != DAYS_COLUMN
)

#: `prof_*` を作るのに読む和の列。**`n_suspended` は読まない**——休止していた時間も分母に
#: 入れる（B2 と同じ定義。W5-01。`baselines/profile_climatology.py` の `fit`）。
SUMMED_COLUMNS: Final[tuple[str, ...]] = (
    "n",
    "n_bike_ok",
    "n_dock_ok",
    "sum_bikes",
    "sum_bikes_sq",
    "sum_rentals_60",
    "sum_returns_60",
)

#: `(system_id, station_id)` を 1 本の文字列にするときの区切り。**`eval/dataset.port_keys`
#: と同じ**（`system_id` は `SYSTEM_IDS` の 2 つに限られ、区切りを含まない）。
_PORT_SEPARATOR: Final[str] = "/"

#: 1 ポートのセルの数（曜日種別 × 枠）。**`cell_keys` の鍵はポートごとにこの数だけ続く。**
CELLS_PER_PORT: Final[int] = len(DOW_TYPE_ORDER) * SLOTS_PER_DAY


def target_slot(minute_of_day: npt.ArrayLike, h_min: npt.ArrayLike) -> Int64:
    """目標時刻 `t + h` の 15 分枠（0〜95）。**B2 と `prof_*` が同じ規則で引く 1 か所**（W5-01）。

    **日をまたいだら 0 に戻る。** 曜日種別のほうは呼ぶ側が**目標の日**で決める
    （`target_dow_type`）。`baselines/climatology.py` の `slot15` もここを通る——
    **2 か所に書くと、片方を直したときに B2 と `prof_*` が別のセルを指す**。
    """
    minute = np.asarray(minute_of_day, dtype=np.int64) + np.asarray(h_min, dtype=np.int64)
    return np.asarray((minute % _MINUTES_PER_DAY) // SLOT_MINUTES, dtype=np.int64)


def target_day_offset(minute_of_day: npt.ArrayLike, h_min: npt.ArrayLike) -> Int64:
    """目標時刻 `t + h` が、基準の日の**何日先**か（水平は 180 分までなので 0 か 1）。

    **`target_slot` と同じ足し算で日をまたぐ。** 枠が 0 に戻った行は、日が 1 つ進んでいる。
    B2 の leave-one-out が「答えが入った日」を引くのに使う（W5 プランの所見 180）。
    """
    minute = np.asarray(minute_of_day, dtype=np.int64) + np.asarray(h_min, dtype=np.int64)
    return np.asarray(minute // _MINUTES_PER_DAY, dtype=np.int64)


def serving_cells(at: datetime, holidays: frozenset[date]) -> tuple[tuple[str, int], ...]:
    """基準時刻 `at` の推論が引くセル `(曜日種別, 枠)`（昇順・重複なし。W6 の PR D）。

    **学習と同じ部品で決める**——枠は `target_slot`、曜日種別は目標時刻の日（`target_day_offset`
    が 1 なら翌日）の `day_dow_type`。`build._profile_columns` が引くセルと同じになることは、
    検査が「要るセルだけを読んだ表と、全部を読んだ表から同じ特徴量が出る」ことで固定している。
    **水平は最長 180 分なので、セルは 7〜8 個、曜日種別は多くて 2 つ**（翌日にまたぐのは 21:00
    から）。
    """
    day = jst_date(at)
    minute = jst_minute_of_day(at)
    horizons = np.asarray(HORIZONS_MIN, dtype=np.int64)
    kinds = (day_dow_type(day, holidays), day_dow_type(day + timedelta(days=1), holidays))
    slots = target_slot(minute, horizons).tolist()
    ahead = target_day_offset(minute, horizons).tolist()
    return tuple(sorted({(kinds[step], slot) for slot, step in zip(slots, ahead, strict=True)}))


@dataclass(frozen=True)
class Edition:
    """**どの日の版か**を一緒に持ったプロファイル（`profile(day)`）。`prof_*` の源。

    日付を持つのは記録に出すためである——**どの版で作った特徴量か**が後から読める
    （`DayStats.profile_date`・`inference_log.detail.profile_date`）。読む版の規則は
    「基準時刻の前日」（`source_day`）で、学習も推論も同じ。
    """

    day: date
    table: pa.Table


class CorruptProfileError(ValueError):
    """プロファイルの表が壊れている（同じセルが 2 行ある、格子点が 0 のセルがある）。

    **黙って片方を使わない。** `_fold` は鍵でまとめて `n_days > 0` のセルだけを残し、
    `daily` は `n > 0` のセルしか書かないので、正しく作った表では起きない。
    """


@dataclass(frozen=True)
class Cells:
    """行ごとに引いた `prof_*`。**セルが無い行は値が NaN、日数が 0。**"""

    values: Mapping[str, Float32]
    n_days: Int16


@dataclass(frozen=True)
class Lookup:
    """プロファイルを `(ポート, 曜日種別, 枠)` で引ける形にしたもの。**`prof_*` の源。**

    **持つのは在るセルだけ**で、鍵（整数）を昇順に並べて `np.searchsorted` で引く。
    全ポート × 3 × 96 の格子は確保しない——**J2 で推論が要る枠だけを読んだ表**
    （W5 プラン §6.10 の「先に測った」①）を渡しても、同じ形で引ける。

    **ポートの番号は台帳の並び**（`StationFacts.station_keys()`）で、組み立ての行と
    同じ番号で引く。台帳に無いポートの行は捨ててある。**鍵の整数は `cell_keys` の 1 か所で
    作る**（版の表から作る `lookup` も、窓の和から作る `features/profile_window.py` も、引く
    `take` も同じ関数）。外へ出さないので、B2 の成果物の番号（`baselines/climatology.cell_key`）
    と揃える必要は無い。
    """

    #: 版の日付。**渡されなかったら None**（推論は J2 までこちらを通る）
    day: date | None
    keys: Int64
    values: Mapping[str, Float32]
    n_days: Int16

    def take(self, port: Int64, dow_type: Int64, slot: Int64) -> Cells:
        """行ごとに引く。**無いセルは NaN と 0**（値を 0 で埋めない。日数の 0 は「無い」）。"""
        wanted = cell_keys(port, dow_type, slot)
        if self.keys.size == 0:
            return _missing(len(wanted))
        index = np.clip(np.searchsorted(self.keys, wanted), 0, self.keys.size - 1)
        found = np.asarray(self.keys[index] == wanted, dtype=np.bool_)
        return Cells(
            values={
                name: np.asarray(np.where(found, values[index], np.nan), dtype=np.float32)
                for name, values in self.values.items()
            },
            n_days=np.asarray(np.where(found, self.n_days[index], 0), dtype=np.int16),
        )


def absent_cells(held: Lookup, cells: Iterable[tuple[str, int]]) -> tuple[tuple[str, int], ...]:
    """`cells` のうち、**どのポートにも 1 つも無い**セル（渡した順）。空の版なら全部。"""
    slots = np.unique(held.keys % CELLS_PER_PORT).tolist()
    present = {(DOW_TYPE_ORDER[one // SLOTS_PER_DAY], one % SLOTS_PER_DAY) for one in slots}
    return tuple(one for one in cells if one not in present)


def lookup(edition: Edition | None, ports: Sequence[tuple[str, str]]) -> Lookup:
    """プロファイルを**台帳の並び**（`ports`）で引ける形にする。**渡されなければ空。**

    台帳に無いポートの行は捨てる（引かれることが無い）。**台帳にあってプロファイルに無い
    ポート**は、引くと NaN と 0 になる——その日現れた新しいポートと同じ扱いである。
    """
    if edition is None:
        return _nothing()
    table = edition.table
    require_schema(table, PROFILE_SCHEMA)
    port = port_index(table, ports)
    inside = port >= 0
    keys = cell_keys(port[inside], _dow_index(table)[inside], _int64(table, "slot15")[inside])
    order = np.argsort(keys, kind="stable")
    return lookup_of_cells(
        edition.day,
        np.asarray(keys[order], dtype=np.int64),
        {name: _float64(table, name)[inside][order] for name in SUMMED_COLUMNS},
        _int64(table, "n_days")[inside][order],
    )


def lookup_of_cells(
    day: date | None, keys: Int64, summed: Mapping[str, Float64], n_days: Int64
) -> Lookup:
    """**在るセルの和**から引ける形を作る。割り算（`derive`）と検査は、ここの 1 か所。

    通るのは 2 つの道：版の表から作る `lookup`（学習サンプル・推論）と、日次の表の窓の和から
    作る `features/profile_window.py`（v5 の列。D-54）。**同じ和なら同じ値になる**——割るのも
    float32 に落とすのも、この関数だけがする。

    `keys` は `cell_keys` の鍵で、**昇順・重複なし**（崩れていたら止める）。`summed` は
    `SUMMED_COLUMNS` の和、`n_days` はセルに寄与した日数（どれも `keys` と同じ並び）。
    """
    _refuse_duplicates(keys)
    if bool(np.any(summed["n"] <= 0)):
        raise CorruptProfileError("格子点が 0 のセルがある（n <= 0）")
    return Lookup(
        day=day,
        keys=keys,
        values={name: np.asarray(one, dtype=np.float32) for name, one in derive(summed).items()},
        n_days=np.asarray(n_days, dtype=np.int16),
    )


def check_edition(edition: Edition) -> None:
    """読んだ版が**引ける形か**を、`lookup` と同じ検査で確かめる（列・同じセルが 2 行・格子点 0）。

    推論は読んだ時点で確かめる。組み立て（`build_now`）の途中で止まると、プロファイルを
    読まない B3 の配信まで止まるからである（W6-05）。ポートは表に在るものを全部使う。
    """
    require_schema(edition.table, PROFILE_SCHEMA)
    lookup(edition, table_ports(edition.table))


def table_ports(table: pa.Table) -> list[tuple[str, str]]:
    """表に在るポート `(system_id, station_id)`。つなぐのは `port_index` と同じ区切り。"""
    names = pc.binary_join_element_wise(
        table.column("system_id"), table.column("station_id"), _PORT_SEPARATOR
    )
    return [_split_port(str(one)) for one in pc.unique(names).to_pylist()]


def _split_port(name: str) -> tuple[str, str]:
    """`system_id/station_id` を分ける。**最初の区切りで切る**（`system_id` に区切りは無い）。"""
    system_id, _, station_id = name.partition(_PORT_SEPARATOR)
    return (system_id, station_id)


def derive(summed: Mapping[str, Float64]) -> dict[str, Float64]:
    """セルの和から `prof_*` を作る。**割るのはここだけ**（表は割らずに持つ。このファイルの冒頭）。

    `prof_p_bike` は **B2 の率そのもの**（`n_bike_ok / n`。休止も分母に入る。W5-01）。
    流量の 2 列は **60 分の窓の和を格子点の数で割る**ので「1 時間あたり」になる
    （`SUM_TYPES` の注記）。
    """
    points = summed["n"]
    mean = summed["sum_bikes"] / points
    variance = summed["sum_bikes_sq"] / points - mean * mean
    return {
        "prof_p_bike": summed["n_bike_ok"] / points,
        "prof_p_dock": summed["n_dock_ok"] / points,
        "prof_mean_bikes": mean,
        # **0 で止める。** 全点が同じ台数のセルでは、丸めで -1e-16 のような値が出る
        "prof_std_bikes": np.sqrt(np.maximum(variance, 0.0)),
        "prof_rentals_per_hour": summed["sum_rentals_60"] / points,
        "prof_returns_per_hour": summed["sum_returns_60"] / points,
    }


def cell_keys(port: Int64, dow_type: Int64, slot: Int64) -> Int64:
    """`(ポート, 曜日種別, 枠)` を 1 本の整数にする（`Lookup` の鍵。上の注記）。

    **ポートごとに `CELLS_PER_PORT` 個の連番**になる——密な配列の添字としてもそのまま使える
    （`features/profile_window.py`）。台帳に無いポート（-1）は負の鍵になり、どのセルにも当たらない。
    """
    return np.asarray(
        (np.asarray(port, dtype=np.int64) * len(DOW_TYPE_ORDER) + dow_type) * SLOTS_PER_DAY + slot,
        dtype=np.int64,
    )


def port_index(table: pa.Table, ports: Sequence[tuple[str, str]]) -> Int64:
    """行のポートを**台帳の番号**にする。台帳に無ければ -1。

    鍵は `(system_id, station_id)` の組で、**`station_id` だけで引かない**（システムを跨いで
    2,608 件が衝突する。`baselines/climatology._key` と同じ理由）。600 万行を Python の
    文字列にしないよう、つなぐのも引くのも pyarrow の中で済ませる。
    """
    if not ports:
        return np.full(table.num_rows, -1, dtype=np.int64)
    names = pc.binary_join_element_wise(
        table.column("system_id"), table.column("station_id"), _PORT_SEPARATOR
    )
    wanted = pa.array(
        [f"{system_id}{_PORT_SEPARATOR}{station_id}" for system_id, station_id in ports],
        type=pa.string(),
    )
    index = pc.index_in(names, value_set=wanted)
    return np.asarray(index.fill_null(-1).to_numpy(), dtype=np.int64)


def _dow_index(table: pa.Table) -> Int64:
    """表の `dow_type` を `DOW_TYPE_ORDER` の番号にする（`dow_type_indices` と同じ）。"""
    return dow_indices(table.column("dow_type"))


def dow_indices(values: pa.ChunkedArray | pa.Array) -> Int64:
    """曜日種別の列（基準の日でも目標の日でも）を **`DOW_TYPE_ORDER` の番号**にする。

    **知らない値・NULL があれば止める**（別の曜日種別のセルを黙って引かない）。
    """
    order = pa.array(DOW_TYPE_ORDER, type=pa.string())
    index = pc.index_in(values, value_set=order)
    if index.null_count:
        raise CorruptProfileError("曜日種別に想定外の値が入っている")
    return np.asarray(index.to_numpy(zero_copy_only=False), dtype=np.int64)


def _refuse_duplicates(ordered: Int64) -> None:
    """**昇順で重複が無いこと。** 隣が同じなら同じセルが 2 行あり、減っていれば並んでいない。"""
    if ordered.size > 1 and bool(np.any(ordered[1:] == ordered[:-1])):
        raise CorruptProfileError("同じセルが 2 行ある")
    if ordered.size > 1 and bool(np.any(ordered[1:] < ordered[:-1])):
        raise CorruptProfileError("セルの鍵が昇順に並んでいない")


def _nothing() -> Lookup:
    """**渡されなかった**ときの表。引くと全部 NaN と 0 になる（J1 の推論はこちら）。"""
    return Lookup(
        day=None,
        keys=np.zeros(0, dtype=np.int64),
        values={name: np.zeros(0, dtype=np.float32) for name in VALUE_COLUMNS},
        n_days=np.zeros(0, dtype=np.int16),
    )


def _missing(count: int) -> Cells:
    return Cells(
        values={name: np.full(count, np.nan, dtype=np.float32) for name in VALUE_COLUMNS},
        n_days=np.zeros(count, dtype=np.int16),
    )


def _int64(table: pa.Table, name: str) -> Int64:
    return np.asarray(table.column(name).to_numpy(), dtype=np.int64)


def _float64(table: pa.Table, name: str) -> Float64:
    return np.asarray(table.column(name).to_numpy(), dtype=np.float64)
