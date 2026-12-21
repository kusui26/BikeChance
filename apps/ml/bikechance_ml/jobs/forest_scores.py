"""置いた森を**当てはめずに測り直し**、登録簿と照らす（`fit_lightgbm --score-only`。E3・D-56）。

Colab で当てはめ、手元の Mac が照らして登録した入賞の森を、Actions が同じ検証の日で測り直す。
**Brier と門の表が登録簿と一致すること**（計画 `docs/261219_PLAN_memory.md` §18.1）——別の森・
別のデータで登録していないこと、Actions の機械でも同じ数字が出ることの照らしである。

照らすのは、**登録簿の門の表と検証日が同じ森だけ**。いまの森を同じ行で測るのは比べるだけで
（D-51）、検証日の違う登録簿の数字とは照らさない。**照らさなかった森には訳を付ける**（検証日が
違う・登録簿に無い・門の表が無い）。

  * 検証の行の数（`metrics.n_eval`）と、B3 を当てはめた日（`metrics.baseline.days`）
  * system × ターゲットの重み付き Brier（`metrics.brier_weighted`。6 桁。森と B3）
  * 置いた門の表：バイト列の SHA-256 が登録簿のものと同じで、**作り直した表と中身が同じ**
    （gzip のバイト列は zlib の版で変わりうるので、比べるのは読んだ中身。配る形も並べる）

**照らすはずの森**（`--verify`）を照らせなければ、測り直しは通らない——検証日を取り違えると
どの森も照らさずに終わり、「照らした 0 件・食い違い 0 件」を一致と読み違えるからである。
`--verify` の無い回（森どうしを後の日で比べる回。計画の §21.11 の逆 shadow の代わり）は、
照らさなくても通る。

**ここは純粋である**（数字を並べて比べ、報告書を書く）。測るのと読むのは `fit_lightgbm`。
"""

import hashlib
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from bikechance_ml.eval import gates, harness, rain_bands
from bikechance_ml.json_shape import ShapeError, as_dict, as_float, as_int, as_list, as_str
from bikechance_ml.models import gates as gate_tables

#: Brier を照らす桁（`fit_lightgbm._to_brier_rows` が登録簿に残す桁）。
BRIER_DIGITS: Final[int] = 6

#: 配る形の要約に出す SHA-256 の頭の文字数（人が報告書で見比べる長さ）。
CELLS_DIGEST_CHARS: Final[int] = 12

#: 表の読めない欄の書き方。
UNREADABLE: Final[str] = "読めない"

#: 照らさなかった訳（報告書に森ごとに書く）。
OTHER_DAYS: Final[str] = "検証日が登録簿の門の表と違う（比べるだけ）"
NOT_REGISTERED: Final[str] = "登録簿に無い"
NO_TABLE: Final[str] = "置いた門の表が無い・読めない"

#: 置いた門の表を読めないときに出うる例外（gzip・文字・JSON・欄の欠けと形の違い・表の照合）。
_UNREADABLE_TABLE: Final = (
    gate_tables.GateTableError,
    OSError,
    EOFError,
    zlib.error,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
)

#: 登録簿の欄を読む関数（欠け・形の違いは `_read` が「読めない」にする）。
Reader = Callable[[], str]


@dataclass(frozen=True)
class Recorded:
    """登録簿に残っているもの：その版の `metrics` と、置いた門の表のバイト列（無ければ `None`）。"""

    metrics: Mapping[str, object]
    gates_body: bytes | None


@dataclass(frozen=True)
class Check:
    """照らした 1 つ。**登録簿の値と、測り直した値を文字にして**並べる。"""

    version: str
    item: str
    recorded: str
    measured: str

    @property
    def matches(self) -> bool:
        return self.recorded == self.measured


@dataclass(frozen=True)
class Compared:
    """測り直した 1 つの森：列の名前・版・門の判定から作り直した表。"""

    column: str
    version: str
    table: gate_tables.GateTable


@dataclass(frozen=True)
class Skipped:
    """照らさなかった森と、その訳（`OTHER_DAYS`・`NOT_REGISTERED`・`NO_TABLE`）。"""

    version: str
    reason: str


@dataclass(frozen=True)
class Examined:
    """照らした結果：照らした行・照らさなかった森・**照らすはずの森**（`--verify`。無い回もある）。"""

    checks: tuple[Check, ...]
    skipped: tuple[Skipped, ...]
    verify: str | None = None

    @property
    def wrong(self) -> tuple[Check, ...]:
        return tuple(one for one in self.checks if not one.matches)

    @property
    def missed(self) -> bool:
        """**照らすはずの森を照らせなかったか**（その森の照らしの行が 1 つも無い）。"""
        return self.verify is not None and all(one.version != self.verify for one in self.checks)

    @property
    def failed(self) -> bool:
        """終了コードを 1 にするか：**食い違いがある、または照らすはずの森を照らせなかった。**"""
        return bool(self.wrong) or self.missed


# ── 照らす ────────────────────────────────────────────────────
def examine_all(
    tables: Sequence[Compared],
    recorded: Mapping[str, Recorded | None],
    outcome: harness.Outcome,
    verify: str | None = None,
) -> Examined:
    """森ごとに照らす（**照らすのは登録簿の門の表と検証日が同じ森だけ**。ほかは訳を付ける）。"""
    examined = [examine(one, recorded.get(one.version), outcome) for one in tables]
    checks = [row for one in examined if not isinstance(one, Skipped) for row in one]
    skipped = [one for one in examined if isinstance(one, Skipped)]
    return Examined(tuple(checks), tuple(skipped), verify)


def examine(
    one: Compared, recorded: Recorded | None, outcome: harness.Outcome
) -> tuple[Check, ...] | Skipped:
    """1 つの森の照らしをすべて（**最初の食い違いで止めない**）。照らさないなら、その訳。"""
    if recorded is None:
        return Skipped(one.version, NOT_REGISTERED)
    body = recorded.gates_body
    stored = None if body is None else read_table(body)
    if body is None or stored is None:
        return Skipped(one.version, NO_TABLE)
    if stored.evaluate_days != tuple(day.isoformat() for day in outcome.split.evaluate):
        return Skipped(one.version, OTHER_DAYS)
    return (
        *_count_checks(one.version, recorded.metrics, outcome),
        *_brier_checks(one, recorded.metrics, outcome),
        *_table_checks(one, recorded.metrics, body, stored),
    )


def read_table(body: bytes) -> gate_tables.GateTable | None:
    """置いた門の表を読む。**読めなければ `None`**（照らさない訳の「無い・読めない」になる）。"""
    try:
        return gate_tables.from_bytes(body)
    except _UNREADABLE_TABLE:
        return None


def _count_checks(
    version: str, metrics: Mapping[str, object], outcome: harness.Outcome
) -> list[Check]:
    """検証の行の数と、**B3 を当てはめた日**（日が違えば B3 が違い、門も違う）。"""
    days = ",".join(day.isoformat() for day in outcome.baseline_days)
    recorded_n = _read(lambda: str(as_int(metrics["n_eval"], "n_eval")))
    return [
        Check(version, "検証の行の数", recorded_n, str(outcome.n_eval)),
        Check(version, "B3 を当てはめた日", _read(lambda: _baseline_days(metrics)), days),
    ]


def _baseline_days(metrics: Mapping[str, object]) -> str:
    days = as_list(as_dict(metrics["baseline"], "baseline")["days"], "baseline.days")
    return ",".join(as_str(day, "baseline.days") for day in days)


def _brier_checks(
    one: Compared, metrics: Mapping[str, object], outcome: harness.Outcome
) -> list[Check]:
    """system × ターゲットの n と重み付き Brier（**森と B3**。6 桁）。"""
    found: list[Check] = []
    for scores in outcome.overall:
        key = f"{scores.slice.system}/{scores.slice.target}"
        measured = {
            "n": str(scores.n),
            "B3": _brier(scores.weighted[gates.REFERENCE].brier),
            "森": _brier(scores.weighted[one.column].brier),
        }
        recorded = _recorded_brier(metrics, key)
        found.extend(
            Check(one.version, f"{key} の {name}", recorded.get(name, UNREADABLE), value)
            for name, value in measured.items()
        )
    return found


def _recorded_brier(metrics: Mapping[str, object], key: str) -> dict[str, str]:
    """登録簿の `brier_weighted` の 1 行（`{n, b3, lgbm}`）。**読めなければ空。**"""
    try:
        row = as_dict(as_dict(metrics["brier_weighted"], "brier_weighted")[key], key)
        return {
            "n": str(as_int(row["n"], "n")),
            "B3": _brier(as_float(row["b3"], "b3")),
            "森": _brier(as_float(row["lgbm"], "lgbm")),
        }
    except (KeyError, ShapeError):
        return {}


def _table_checks(
    one: Compared, metrics: Mapping[str, object], body: bytes, stored: gate_tables.GateTable
) -> list[Check]:
    """置いた門の表：**SHA-256 が登録簿と同じ**で、作り直した表と中身・配る形が同じか。"""
    sha = hashlib.sha256(body).hexdigest()
    mine, theirs = one.table.lightgbm_cells(), stored.lightgbm_cells()
    return [
        Check(one.version, "門の表の SHA-256", _read(lambda: _gates_sha(metrics)), sha),
        Check(one.version, "LightGBM に回すセル", _cells(theirs), _cells(mine)),
        Check(one.version, "門の表の中身（8 桁）", "置いた表", _same(stored == one.table)),
    ]


def _gates_sha(metrics: Mapping[str, object]) -> str:
    return as_str(as_dict(metrics["gates"], "gates")["sha256"], "gates.sha256")


def _cells(keys: frozenset[gate_tables.CellKey]) -> str:
    """配る形の要約（数と、並べたものの SHA-256 の頭）。**同じ集合なら同じ文字列。**"""
    listed = ";".join(f"{a}/{b}/{c}/{d}" for a, b, c, d in sorted(keys))
    digest = hashlib.sha256(listed.encode()).hexdigest()[:CELLS_DIGEST_CHARS]
    return f"{len(keys)} セル（{digest}）"


def _same(equal: bool) -> str:
    return "置いた表" if equal else "違う表"


def _brier(value: float) -> str:
    return f"{value:.{BRIER_DIGITS}f}"


def _read(value: Reader) -> str:
    """登録簿の欄を文字にする。**欠け・形の違いは「読めない」**（食い違いとして出る）。"""
    try:
        return value()
    except (KeyError, ShapeError):
        return UNREADABLE


# ── 報告書 ────────────────────────────────────────────────────
def render(
    outcome: harness.Outcome,
    columns: Sequence[str],
    examined: Examined,
    rain: Sequence[rain_bands.Cell],
) -> str:
    """報告書。**測った数字 → 照らし → 雨と到着の時間帯**（基準は最初の森。配信中の森を先に）。"""
    lines = [
        "# 置いた森を測り直す（`fit_lightgbm --score-only`。E3）",
        "",
        *_window_lines(outcome),
        *_brier_table(outcome, columns),
        *_check_lines(examined),
        *rain_bands.render(rain, [gates.REFERENCE, *columns], columns[0]),
    ]
    return "\n".join(lines) + "\n"


def _window_lines(outcome: harness.Outcome) -> list[str]:
    split = outcome.split
    evaluated = ", ".join(day.isoformat() for day in split.evaluate)
    baseline = ", ".join(day.isoformat() for day in outcome.baseline_days)
    return [
        "**当てはめていない。** 置いてある森と B0〜B3 を、同じ検証の行で測った（D-51・§18.1）。",
        "",
        f"- 検証日：{evaluated}（{outcome.n_eval:,} 行）",
        f"- 門の相手の B3 を当てはめた日：{baseline}",
        f"- 気候値（B2）の作り方：{outcome.climate}",
        "",
    ]


def _brier_table(outcome: harness.Outcome, columns: Sequence[str]) -> list[str]:
    """system × ターゲットの重み付き Brier。**改善は B3 に対して**（門の相手）。"""
    head = "".join(f" {name} | 改善 |" for name in columns)
    lines = [
        "## 指標（重み付き Brier。門を当てる前の森そのもの）",
        "",
        f"| system / ターゲット | n | B3 |{head}",
        f"|---|---:|---:|{'---:|---:|' * len(columns)}",
    ]
    for one in outcome.overall:
        b3 = one.weighted[gates.REFERENCE].brier
        cells = "".join(_forest_cells(b3, one.weighted[name].brier) for name in columns)
        lines.append(f"| {one.slice.system} / {one.slice.target} | {one.n:,} | {b3:.5f} |{cells}")
    return [*lines, ""]


def _forest_cells(b3: float, brier: float) -> str:
    change = "—" if b3 == 0 else f"{(b3 - brier) / b3:+.1%}"
    return f" {brier:.5f} | {change} |"


def _check_lines(examined: Examined) -> list[str]:
    """照らし。**1 つでも違う・照らすはずの森を照らせなければ、そう書く**（終了コードも 1）。"""
    lines = ["## 照らし（登録簿 ↔ 測り直し）", "", *_skipped_lines(examined.skipped)]
    if examined.missed:
        lines += [f"**照らすはずの森 {examined.verify} を照らせなかった**（`--verify`）", ""]
    if not examined.checks:
        return [*lines, "**照らした森は無い**。", ""]
    wrong = examined.wrong
    verdict = "**すべて一致**" if not wrong else f"**{len(wrong)} 件の食い違い**"
    lines += [verdict, "", "| 版 | 照らしたもの | 登録簿 | 測り直し | |", "|---|---|---|---|---|"]
    lines += [
        f"| {one.version} | {one.item} | {one.recorded} | {one.measured} "
        f"| {'一致' if one.matches else '**違う**'} |"
        for one in examined.checks
    ]
    return [*lines, ""]


def _skipped_lines(skipped: Sequence[Skipped]) -> list[str]:
    """照らさなかった森と、**その訳**（比べるだけの森も、照らせなかった森も並べる）。"""
    if not skipped:
        return []
    return [*(f"- 照らさない：{one.version}（{one.reason}）" for one in skipped), ""]
