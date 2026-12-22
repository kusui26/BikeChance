"""当てはめの段ごとに、常駐の大きさを残す（`docs/261219_PLAN_memory.md` §5.3 の 4）。

**山の内訳を見立てではなく数で知るため。** 外から 1 秒ごとに測る曲線（`jobs/measure_fit.py`）は
「いつ山が立ったか」を教えるが、「どの段で立ったか」は教えない。ここは当てはめの内側から、
段の切れ目ごとに `/proc/self/status` の `VmRSS`（いまの常駐）と `VmHWM`（ここまでの最大）を読む。
**`VmHWM` がある段で増えたら、山はその段の中で立った。**

**環境変数で入れる**（`BIKECHANCE_MEMORY_TRACE` に書き出し先のパス）。無ければ何もしない——
置く回・週次の当てはめの振る舞いは変わらない。1 段 1 行の JSON を足していく（落ちても、
そこまでの行は残る）。

**最大を 0 に戻さない。** `/proc/self/clear_refs` に 5 を書けば段ごとの最大が取れるが、
そうすると外から見る山（`ru_maxrss`）まで小さくなり、OOM の判定に使えなくなる。

**`/proc` が無い機械（macOS）**では、いまの常駐は `None` にし、最大は `ru_maxrss` で代える。
macOS の `ru_maxrss` は圧縮メモリのぶん小さく出るので、**Linux の数と並べない**（§12 の 168）。
"""

import json
import os
import re
import resource
import sys
import time
from pathlib import Path
from typing import Final

#: 書き出し先のパスを入れる環境変数。**無ければ何もしない。**
TRACE_ENV: Final[str] = "BIKECHANCE_MEMORY_TRACE"

#: 自分の常駐を読む場所（Linux）。
STATUS_PATH: Final[str] = "/proc/self/status"

#: `ru_maxrss` の単位。**Linux は KiB、macOS はバイト**（`jobs/measure_fit.py` と同じ）。
_RUSAGE_IN_BYTES: Final[bool] = sys.platform == "darwin"

#: 経過秒の起点。**読み込んだ時刻**（当てはめの最初の段より前）。
_STARTED: Final[float] = time.monotonic()


def field_kib(text: str, name: str) -> int | None:
    """`/proc` の `名前:\\t   1234 kB` を数にする。**無ければ `None`**（0 と区別する）。"""
    found = re.search(rf"^{name}:\s+(\d+) kB$", text, re.MULTILINE)
    return int(found.group(1)) if found else None


def read_status() -> str | None:
    """自分の `/proc/self/status`。**読めない機械では `None`。**"""
    try:
        return Path(STATUS_PATH).read_text(encoding="utf-8")
    except OSError:
        return None


def own_peak_kib() -> int:
    """`ru_maxrss`（自分の最大）を KiB にする。"""
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return raw // 1024 if _RUSAGE_IN_BYTES else raw


def record(phase: str, status: str | None, at_s: float) -> dict[str, object]:
    """1 段ぶんの記録。**Linux では `VmRSS` と `VmHWM`、ほかでは最大だけ。**"""
    rss = None if status is None else field_kib(status, "VmRSS")
    hwm = None if status is None else field_kib(status, "VmHWM")
    return {
        "phase": phase,
        "at_s": round(at_s, 2),
        "rss_kib": rss,
        "hwm_kib": hwm if hwm is not None else own_peak_kib(),
        "source": "proc" if status is not None else "ru_maxrss",
    }


def mark(phase: str) -> None:
    """段の切れ目で呼ぶ。**環境変数が無ければ何もしない**（置く回の振る舞いを変えない）。"""
    where = os.environ.get(TRACE_ENV)
    if not where:
        return
    line = record(phase, read_status(), time.monotonic() - _STARTED)
    with Path(where).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(f"[memory] {phase}: {_describe(line)}", file=sys.stderr, flush=True)


def _describe(line: dict[str, object]) -> str:
    """人が読む 1 行（GiB）。"""
    parts = [
        f"{key} {_gib(line[key])} GiB" for key in ("rss_kib", "hwm_kib") if line[key] is not None
    ]
    return "・".join(parts)


def _gib(kib: object) -> str:
    return f"{int(str(kib)) / (1024 * 1024):.2f}"


def read_trace(path: Path) -> list[dict[str, object]]:
    """書き出した記録を読む（比べる側が使う）。**無ければ空。**"""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(one) for one in lines if one.strip()]
