"""所要を測る小さな道具（推論の段ごとの記録に使う）。"""

import time
from collections.abc import Callable
from typing import Final

NS_PER_MS: Final[int] = 1_000_000


def ms_since(started_ns: int) -> int:
    """`time.monotonic_ns()` で測り始めてからのミリ秒。"""
    return int((time.monotonic_ns() - started_ns) // NS_PER_MS)


def timed[T](work: Callable[[], T]) -> tuple[T, int]:
    """`work` を呼び、**掛かった時間（ミリ秒）**も返す。"""
    started = time.monotonic_ns()
    result = work()
    return result, ms_since(started)
