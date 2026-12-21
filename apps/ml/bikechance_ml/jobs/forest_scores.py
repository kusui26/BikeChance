"""置いた森を**当てはめずに測り直し**、登録簿と照らす（`fit_lightgbm --score-only`。E3・D-56）。

Colab で当てはめ、手元の Mac が照らして登録した入賞の森を、Actions が同じ検証の日で測り直す。
**Brier と門の表が登録簿と一致すること**（計画 `docs/261219_PLAN_memory.md` §18.1）——別の森・
別のデータで登録していないこと、Actions の機械でも同じ数字が出ることの照らしである。

照らすのは、**登録簿の門の表と検証日が同じ森だけ**。いまの森を同じ行で測るのは比べるだけで
（D-51）、検証日の違う登録簿の数字とは照らさない。

  * 検証の行の数（`metrics.n_eval`）と、B3 を当てはめた日（`metrics.baseline.days`）
  * system × ターゲットの重み付き Brier（`metrics.brier_weighted`。6 桁。森と B3）
  * 置いた門の表：バイト列の SHA-256 が登録簿のものと同じで、**作り直した表と中身が同じ**
    （gzip のバイト列は zlib の版で変わりうるので、比べるのは読んだ中身。配る形も並べる）

**ここは純粋である**（数字を並べて比べ、報告書を書く）。測るのと読むのは `fit_lightgbm`。
"""

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from bikechance_ml.eval import gates, harness, rain_bands
from bikechance_ml.json_shape import ShapeError, as_dict, as_float, as_int, as_list, as_str
from bikechance_ml.models import gates as gate_tables

#: Brier を照らす桁（`fit_lightgbm._to_brier_rows` が登録簿に残す桁）。
BRIER_DIGITS: Final[int] = 6

#: 表の読めない欄の書き方。
UNREADABLE: Final[str] = "読めない"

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


# ── 照らす ────────────────────────────────────────────────────
def stored_table(recorded: Recorded) -> gate_tables.GateTable | None:
    """置いた門の表。**無い・読めなければ `None`**（照らしの行が「無い」になる）。"""
    if recorded.gates_body is None:
        return None
    try:
        return gate_tables.from_bytes(recorded.gates_body)
    except (gate_tables.GateTableError, OSError, EOFError, ValueError, KeyError):
        return None


def same_days(recorded: Recorded, evaluate: Sequence[date]) -> bool:
    """**登録簿の門の表と検証日が同じか**（違えば照らさない。比べるだけの森）。"""
    table = stored_table(recorded)
    return table is not None and table.evaluate_days == tuple(day.isoformat() for day in evaluate)


def checks_for(one: Compared, recorded: Recorded, outcome: harness.Outcome) -> tuple[Check, ...]:
    """1 つの森の照らしをすべて（**最初の食い違いで止めない**）。"""
    return (
        *_count_checks(one.version, recorded.metrics, outcome),
        *_brier_checks(one, recorded.metrics, outcome),
        *_table_checks(one, recorded),
    )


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


def _table_checks(one: Compared, recorded: Recorded) -> list[Check]:
    """置いた門の表：**SHA-256 が登録簿と同じ**で、作り直した表と中身・配る形が同じか。"""
    stored = stored_table(recorded)
    if recorded.gates_body is None or stored is None:
        return [Check(one.version, "置いた門の表", "有る", "無い・読めない")]
    sha = hashlib.sha256(recorded.gates_body).hexdigest()
    mine, theirs = one.table.lightgbm_cells(), stored.lightgbm_cells()
    return [
        Check(one.version, "門の表の SHA-256", _read(lambda: _gates_sha(recorded.metrics)), sha),
        Check(one.version, "LightGBM に回すセル", _cells(theirs), _cells(mine)),
        Check(one.version, "門の表の中身（8 桁）", "置いた表", _same(stored == one.table)),
    ]


def _gates_sha(metrics: Mapping[str, object]) -> str:
    return as_str(as_dict(metrics["gates"], "gates")["sha256"], "gates.sha256")


def _cells(keys: frozenset[gate_tables.CellKey]) -> str:
    """配る形の要約（数と、並べたものの SHA-256 の頭）。**同じ集合なら同じ文字列。**"""
    listed = ";".join(f"{a}/{b}/{c}/{d}" for a, b, c, d in sorted(keys))
    return f"{len(keys)} セル（{hashlib.sha256(listed.encode()).hexdigest()[:12]}）"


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
    checks: Sequence[Check],
    skipped: Sequence[str],
    rain: Sequence[rain_bands.Cell],
) -> str:
    """報告書。**測った数字 → 照らし → 雨と到着の時間帯**（基準は最初の森。配信中の森を先に）。"""
    lines = [
        "# 置いた森を測り直す（`fit_lightgbm --score-only`。E3）",
        "",
        *_window_lines(outcome),
        *_brier_table(outcome, columns),
        *_check_lines(checks, skipped),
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


def _check_lines(checks: Sequence[Check], skipped: Sequence[str]) -> list[str]:
    """照らし。**1 つでも違えば、そう書く**（終了コードも 1）。"""
    lines = ["## 照らし（登録簿 ↔ 測り直し）", ""]
    if skipped:
        listed = "・".join(skipped)
        lines += [f"検証日が登録簿の門の表と違うので照らさない（比べるだけ）：{listed}", ""]
    if not checks:
        return [*lines, "**照らした森は無い**（測るだけの回）。", ""]
    wrong = [one for one in checks if not one.matches]
    verdict = "**すべて一致**" if not wrong else f"**{len(wrong)} 件の食い違い**"
    lines += [verdict, "", "| 版 | 照らしたもの | 登録簿 | 測り直し | |", "|---|---|---|---|---|"]
    lines += [
        f"| {one.version} | {one.item} | {one.recorded} | {one.measured} "
        f"| {'一致' if one.matches else '**違う**'} |"
        for one in checks
    ]
    return [*lines, ""]
