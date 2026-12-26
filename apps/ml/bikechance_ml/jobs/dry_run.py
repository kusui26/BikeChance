"""候補の版を本番の口で試し打ちする（W8 の PR G、W8-02・W8-06）。

#4・#5 で手で回した `dryrun.sh` をパッケージに移したもの。`/ml/infer/{系統}?model=<版>` は、
**active でない版なら掴まず、どこにも書かずに要約だけ返す**（`jobs/infer.py` の `_dry_run`）。
確かめるのは「本番の関数のメモリと時間で、この成果物を開いて予測まで作れるか」である。

**本番の ML の仕事と重ねない。** 推論は HELLO が毎 5 分の 0 分（周期の頭）、ドコモが 2 分に
起動する（`vercel.json`。2026-11-17 まではドコモが 1 分だった。D-48・W11-01）。同じインスタンスで
重なると、成果物を 2 つ開いた山でメモリが足りなくなりうる。試し打ちはその合間に入れる：
**HELLO は 3 分 40 秒、ドコモは 4 分 15 秒**から。窓（`SLOT_WINDOW_S`）を過ぎたら次の周期まで
待ち、**系統ごとに 1 周期 1 回**にする。

  * ドコモの本番は、2 分の中のどの秒に呼ばれても最長 36 秒で 3 分 36 秒までに終わる——**分の
    中の起動の秒は、Cron のスケジュールを変えると変わる**ので、秒をあてにしない（W11 プランの
    所見 246）
  * 試し打ちは HELLO 25〜27 秒・ドコモ 15〜18 秒（11/9 の実測）。ドコモの試し打ちは周期の
    終わり（5 分）までに終わり、次の周期の HELLO の本番（5 分 45 秒ごろ）とも重ならない
  * **Parquet 化（毎時 9 分）・天気の取り込み（毎時 29 分）・参照（05:04 JST）の周期は飛ばす**
    （`HOURLY_BUSY_MINUTES`・`DAILY_BUSY_AT`）。3 つとも推論の合間の 4 分台にあり、ドコモの
    試し打ち（4 分 15 秒から）と同じ分になる（2026-11-26 から。W12 プランの W12-05）

**URL も秘密も記録に出さない**（CLAUDE.md §5）。HTTP の口は `io/infer_client.py` にあり、
失敗は系統・HTTP の状態・例外の種類に詰め替えてある。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Final, Protocol

from bikechance_ml.jobs.clock import Clock

#: 推論の周期（秒）。`vercel.json` の `*/5` と同じ。
CYCLE_S: Final[int] = 300

#: 1 周期の分の数。
CYCLE_MINUTES: Final[int] = CYCLE_S // 60

#: 周期の中の、試し打ちを始める位置（秒）。**ドコモの本番が最も遅く終わる 216 秒（3 分 36 秒）
#: の後**に HELLO、HELLO の試し打ちの後にドコモ。ドコモの試し打ちは周期の終わり（300 秒）までに
#: 終わる。
SLOT_OFFSETS_S: Final[Mapping[str, int]] = {"hellocycling": 220, "docomo-cycle": 255}

#: 窓の幅（秒）。**この中で始められなければ、次の周期まで待つ。**
SLOT_WINDOW_S: Final[int] = 15

#: ML のサービスの**毎時の仕事の分**（UTC。`vercel.json`）：Parquet 化（9 分）と天気の取り込み
#: （29 分。2026-11-26 までは 28 分）。**この分を含む周期は、両系統とも試し打ちをしない。**
HOURLY_BUSY_MINUTES: Final[frozenset[int]] = frozenset({9, 29})

#: ML のサービスの**毎日の仕事の時刻**（UTC の時と分。`vercel.json`）：参照スナップショット
#: （20:04 UTC ＝ 05:04 JST。2026-11-26 までは 05:03）。この分を含む周期も飛ばす。
DAILY_BUSY_AT: Final[frozenset[tuple[int, int]]] = frozenset({(20, 4)})

#: 系統ごとに叩く回数（2 回目は温まった成果物での所要を見る）。
CALLS_PER_SYSTEM: Final[int] = 2

#: 推論の合格線（W8 プラン §1.2：`rss_mb` の最大 < 1.6 GB）。
RSS_LIMIT_MB: Final[int] = 1_600

#: 記録に残す応答の欄（`jobs/infer.py` の要約）。
SUMMARY_KEYS: Final[tuple[str, ...]] = (
    "status",
    "model_version",
    "model_kind",
    "predicted",
    "unknown_ports",
    "duration_ms",
    "cpu_ms",
    "features_ms",
    "model_load_ms",
    "rss_mb",
    "profile_date",
    # 合成器の行き先（`gated`・`b3_only`）と、v5 の森のために足した列の記録（D-54）
    "composite",
    "added",
    "error",
)

#: 試し打ちの応答の `status`（`jobs/infer.py` が active でない版で返す値）。
DRY_RUN_STATUS: Final[str] = "dry_run"

HTTP_OK: Final[int] = 200


class CallsInfer(Protocol):
    """本番の `/ml/infer/{系統}?model=<版>` を 1 回叩く口（`io/infer_client.py`）。"""

    def call(self, system_id: str, model_version: str) -> tuple[int, Mapping[str, object]]: ...


@dataclass(frozen=True)
class DryRun:
    """1 回の試し打ち。**応答の要約だけ**を持つ（予測の値は持たない）。"""

    system_id: str
    attempt: int
    started_at: datetime
    http_status: int
    summary: Mapping[str, object]

    def problems(self, model_version: str) -> list[str]:
        """合格でない理由。**HTTP・状態・版・予測の数・メモリ・足す列**の 6 つを見る。"""
        found = [f"HTTP {self.http_status}"] if self.http_status != HTTP_OK else []
        if self.summary.get("status") != DRY_RUN_STATUS:
            found.append(f"status {self.summary.get('status')}")
        if self.summary.get("model_version") != model_version:
            found.append(f"版 {self.summary.get('model_version')}")
        found += _count_problems(self.summary) + _added_problems(self.summary)
        return [f"{self.system_id} の {self.attempt} 回目：{one}" for one in found]


def _count_problems(summary: Mapping[str, object]) -> list[str]:
    predicted, rss_mb = summary.get("predicted"), summary.get("rss_mb")
    found = [] if isinstance(predicted, int) and predicted > 0 else [f"予測 {predicted}"]
    if not isinstance(rss_mb, int) or rss_mb >= RSS_LIMIT_MB:
        found.append(f"rss_mb {rss_mb}（{RSS_LIMIT_MB} 未満が合格）")
    return found


def _added_problems(summary: Mapping[str, object]) -> list[str]:
    """**足す列（v5）を作れなかった試し打ちは、合格にしない。** 合成器は全セル B3 で応答するので、
    予測の数もメモリも合格に見える——森を 1 行も歩かずに「試した」ことになる。足す列の無い版には
    欄が無く、何も見ない。"""
    added = summary.get("added")
    reason = added.get("reason") if isinstance(added, Mapping) else None
    return [] if reason is None else [f"足す列を作れず、森を歩いていない（{reason}）"]


def position_s(now: datetime) -> float:
    """周期の中の位置（秒）。**周期は毎時 0 分から 5 分ごと**（本番の Cron と同じ）。"""
    return (now.minute % CYCLE_MINUTES) * 60 + now.second + now.microsecond / 1_000_000


def is_busy_cycle(at: datetime) -> bool:
    """`at` を含む周期に、ML のサービスの毎時・毎日の仕事があるか。**あれば試し打ちをしない。**"""
    utc = at.astimezone(UTC)
    first = utc.minute - utc.minute % CYCLE_MINUTES
    minutes = range(first, first + CYCLE_MINUTES)
    return any(one in HOURLY_BUSY_MINUTES or (utc.hour, one) in DAILY_BUSY_AT for one in minutes)


def seconds_until(offset_s: int, now: datetime) -> float:
    """次に枠が開くまでの秒。**いま窓の中なら 0。** ほかの ML の仕事がある周期は飛ばす。"""
    position = position_s(now)
    if offset_s <= position < offset_s + SLOT_WINDOW_S and not is_busy_cycle(now):
        return 0.0
    first = (offset_s - position) % CYCLE_S or float(CYCLE_S)
    waits = (first + CYCLE_S * cycles for cycles in count())
    return next(wait for wait in waits if not is_busy_cycle(now + timedelta(seconds=wait)))


def plan(systems: Sequence[str]) -> list[tuple[int, str]]:
    """叩く順：**1 周期に系統ごと 1 回**、それを `CALLS_PER_SYSTEM` 周期くり返す。"""
    ordered = sorted(systems, key=lambda system_id: SLOT_OFFSETS_S[system_id])
    return [(attempt, one) for attempt in range(1, CALLS_PER_SYSTEM + 1) for one in ordered]


def run(
    client: CallsInfer, clock: Clock, model_version: str, systems: Sequence[str]
) -> tuple[DryRun, ...]:
    """枠を待って叩く。**合否は呼ぶ側が `problems` で決める**（全部の結果を記録に残すため）。"""
    results: list[DryRun] = []
    for attempt, system_id in plan(systems):
        clock.sleep(seconds_until(SLOT_OFFSETS_S[system_id], clock.now()))
        started = clock.now()
        status, body = client.call(system_id, model_version)
        results.append(DryRun(system_id, attempt, started, status, _summary_of(body)))
    return tuple(results)


def _summary_of(body: Mapping[str, object]) -> dict[str, object]:
    return {key: body[key] for key in SUMMARY_KEYS if key in body}


def problems_of(results: Sequence[DryRun], model_version: str) -> list[str]:
    """全部の試し打ちの、合格でない理由。**空なら合格。**"""
    return [problem for one in results for problem in one.problems(model_version)]


def peak_rss_mb(results: Sequence[DryRun]) -> int | None:
    """試し打ちで見えたメモリの山（MB）。"""
    values = [one.summary.get("rss_mb") for one in results]
    numbers = [value for value in values if isinstance(value, int)]
    return max(numbers, default=None)
