"""B2 の材料（ポートプロファイル）を読む（W5 プラン §6.4 の PR D）。

**`harness.run` を呼ぶジョブが同じ読み方をする**ための 1 か所（`fit_baseline`・
`evaluate_baselines`・`fit_lightgbm`）。読むのは 2 種類だけ：

  * `profiles/date=D/profile.parquet` … **学習の最終日 D の版**（D 当日までの累計）
  * `profiles/date=E/daily.parquet` … 学習の各日 E ぶん（**自分の日を引く**ため）

**最終日の版を渡すのは呼ぶ側の責任である。** 検証期間まで含む版を渡すと、B2 が検証日の
観測を見た状態で測ることになる（`profile_climatology.FromProfile` の注記）。

**プロファイルが無ければ `None` を返す。** 従来どおり `features/` の行から気候値を
作る（`climatology.FromSamples`）——**初日と、収集を始めたばかりの日のため**である
（W5 プラン §6.4 の完了条件 7）。
"""

import io
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Protocol

import pyarrow as pa
import pyarrow.parquet as pq

from bikechance_ml.baselines import climatology, profile_climatology
from bikechance_ml.features import profile
from bikechance_ml.features.grid import profile_path
from bikechance_ml.io.supabase import PARQUET_BUCKET, SupabaseIo


def source_for(
    source: SupabaseIo | None,
    days: Sequence[date],
    local: Path | None,
    ports: Sequence[str],
    *,
    from_profiles: bool,
) -> climatology.Source:
    """**B2 をどう作るかを決める唯一の場所**（W5 プラン §12 の 166）。

    `harness.run` を呼ぶジョブは 2 つある（`fit_lightgbm` と `evaluate_baselines`）。
    **以前はここが無く、`harness.run` の既定値が決めていた**——`evaluate_baselines` は
    プロファイルを渡し、`fit_lightgbm` は渡し忘れ、**同じ `v3` の同じ日で違う B2 が
    出ていた**。学習 5 日の h=180 の改善は **+13.8% と +11.2%** に分かれ、学習 3 日では
    門を越えた水平が **2 と 0** に分かれた。

    **プロファイルが無ければ `FromSamples` に落ちる。** 収集を始めたばかりの日や、
    プロファイルをまだ作っていない日のためである（§6.4 の完了条件 7）。**落ちたことは
    `describe()` に出る**ので、報告書を読めば分かる。
    """
    if not from_profiles:
        return climatology.FromSamples()
    found = load(source, days, local, ports)
    return found if found is not None else climatology.FromSamples()


class Downloads(Protocol):
    """Storage から 1 つ取る口だけ（`SupabaseIo` も、合成器の口 `ComposePort` も満たす）。"""

    def download(self, bucket: str, path: str) -> bytes | None: ...


def read_bytes(source: Downloads | None, path: str, local: Path | None) -> bytes | None:
    """Storage か、`--local` のミラーから 1 つ読む。**無ければ `None`。**

    **学習サンプルも同じ規約で読む**（`evaluate_baselines._one_day`）。`--local` の下は
    Storage のパスをそのまま並べたものである（`.cache/features/date=…`、
    `.cache/profiles/date=…`）。
    """
    if local is not None:
        whole = local / path
        return whole.read_bytes() if whole.exists() else None
    if source is None:
        raise ValueError("Storage か --local のどちらかが要ります")
    return source.download(PARQUET_BUCKET, path)


def load(
    source: SupabaseIo | None,
    days: Sequence[date],
    local: Path | None,
    ports: Sequence[str],
) -> profile_climatology.FromProfile | None:
    """**学習の最終日の版**と、学習の各日ぶんを読む。無ければ `None`。"""
    if not days:
        return None
    body = read_bytes(source, profile_path(days[-1], profile.PROFILE_NAME), local)
    if body is None:
        return None
    kept = tuple(str(one) for one in ports)
    return profile_climatology.FromProfile(
        day=days[-1],
        profile=_read(body, profile.PROFILE_SCHEMA),
        dailies=_dailies(source, days, local, kept),
        ports=kept,
    )


def _dailies(
    source: SupabaseIo | None,
    days: Sequence[date],
    local: Path | None,
    ports: Sequence[str],
) -> profile_climatology.Dailies:
    """引ける日ぶんだけ集める。**無い日は入れない。**

    入れなかった日の行は**混合の当てはめから外れる**（`FromProfile.blend_rows`）。
    黙って引かずに混ぜると、B2 がその日の答えを見たまま係数に効く。
    """
    built: dict[int, profile_climatology.DayCells] = {}
    for day in days:
        body = read_bytes(source, profile_path(day, profile.DAILY_NAME), local)
        if body is not None:
            table = _read(body, profile.DAILY_SCHEMA)
            built[day.toordinal()] = profile_climatology.day_cells(table, ports)
    return profile_climatology.Dailies(by_day=built)


def _read(body: bytes, schema: pa.Schema) -> pa.Table:
    table = pq.read_table(io.BytesIO(body))
    profile.require_schema(table, schema)
    return table
