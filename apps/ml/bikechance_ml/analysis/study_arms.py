"""学習の窓の調べの折りと腕（`docs/261219_PLAN_memory.md` §4.1・§4.2）。

**走らせる前に固定する**（MEM-05）。

**ここがコードの上の事前登録である。** 折り・腕・予算・種を、走らせる前にこの 1 か所で決める。
結果を見てから腕を足したり折りをずらしたりしない。足すなら計画の版を上げ、§13 に理由を書く。

**腕は `fit_lightgbm` の引数で表す。** 当てはめの道具は 1 本で、腕の違いは引数だけ。だから
どの腕も、置く回と同じコードの道を通る（違うのは測るだけの旗だけ）。

**すべての腕に `--allow-mixed-weather` を付ける。** どの腕の学習日にも 11-15（天気の被覆 96.9%）が
入り、ほかの日（約 100%）との差が許容の 3 ポイントを超えるからである。いまの森も同じ旗で
作った（モデルカードの「既知の限界」）。比べるのは腕どうしなので、扱いがそろっていればよい（§4.4）。
"""

import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Final

from bikechance_ml.features import profile
from bikechance_ml.features.grid import features_path, profile_path
from bikechance_ml.jobs.fit_baseline import DEFAULT_TRAIN_DAYS
from bikechance_ml.jobs.window import days_between

#: D-49 の強い雨の夜の日（いまの森が足している日）。**薄める腕でも守る。**
RAIN_NIGHT_DAYS: Final[tuple[date, ...]] = (date(2026, 9, 8), date(2026, 9, 20), date(2026, 9, 21))

#: 学習に使う最初の日（MEM-02）。09-06 は学習サンプルが無く、09-07 は天気が約 0%。
FIRST_DAY: Final[date] = date(2026, 9, 8)

#: プロファイルが 28 日そろう最初の日（A3。段 3）。
FIRST_FULL_PROFILE_DAY: Final[date] = date(2026, 10, 5)

#: 学習サンプルの最初の日（A1+。段 3。天気が約 0%）。
FIRST_SAMPLE_DAY: Final[date] = date(2026, 9, 7)

#: 森の容量（いまの森と同じ 70 本 × 0.15。§4.4）。**配信の費用を変えない。**
CANDIDATE: Final[str] = "70:0.15"

#: A0s の種。**いまの種（20260910）と違えば何でもよい**ので、計画の日にした。
NOISE_SEED: Final[int] = 20261219

#: 行の予算（§4.3）。小さい方はいまの作りの行数、大きい方は山を下げたら載る見込み。
SMALL_BUDGET_ROWS: Final[int] = 19_200_000
LARGE_BUDGET_ROWS: Final[int] = 38_000_000

#: `e` の半減期（日。§4.3 の 4 週）。
HALF_LIFE_DAYS: Final[int] = 28

#: いまの森（R0 で木の構造を突き合わせる相手）。
PRODUCTION_FOREST: Final[str] = "lgbm-v1-20261205"


@dataclass(frozen=True)
class Fold:
    """折り。**学習の最終日・パージ・検証の日**で決まる。"""

    name: str
    last_fit: date
    eval_days: int = 7
    purge_days: int = 1
    note: str = ""

    @property
    def end(self) -> date:
        """`--to`（検証の最後の日）。"""
        return self.last_fit + timedelta(days=self.purge_days + self.eval_days)

    @property
    def evaluate(self) -> tuple[date, ...]:
        return days_between(self.end - timedelta(days=self.eval_days - 1), self.end)

    @property
    def recent(self) -> tuple[date, ...]:
        """門の相手の B3 を当てはめる日（学習の最後の 7 暦日。`fit_lightgbm.baseline_days`）。"""
        return days_between(self.last_fit - timedelta(days=DEFAULT_TRAIN_DAYS - 1), self.last_fit)


#: 折り（§4.1）。**R は R0 専用**（いまの森と同じ引数。検証 2 日）。
FOLDS: Final[Mapping[str, Fold]] = {
    "R": Fold("R", date(2026, 12, 5), eval_days=2, note=f"いまの森 {PRODUCTION_FOREST} と同じ引数"),
    "F1": Fold("F1", date(2026, 12, 10), note="主"),
    "F2": Fold("F2", date(2026, 12, 3), note="主（F1 と検証が重ならない）"),
    "F3": Fold("F3", date(2026, 11, 19), note="段 3。雨の夜と祝日（11-23）を見る"),
}

#: 比べる基準の腕（§4.5）と、雑音の腕。
REFERENCE_ARM: Final[str] = "A0"
NOISE_ARM: Final[str] = "A0s"


@dataclass(frozen=True)
class Arm:
    """腕。**`fit_lightgbm` の引数の違い**だけを持つ。"""

    name: str
    description: str
    #: 直近の学習の日数（`--train-days`）。`None` なら `start` から（`--from`）
    train_days: int | None = None
    start: date | None = None
    extra_days: tuple[date, ...] = ()
    seed: int | None = None
    col_wise: bool = False
    #: `u:予算` か `e:予算:半減期`
    thin: str | None = None
    thin_keep: tuple[date, ...] = ()

    def first_day(self, fold: Fold) -> date:
        """窓の最初の日（足す日を除く）。"""
        if self.start is not None:
            return self.start
        span = (self.train_days or 0) + fold.purge_days + fold.eval_days
        return fold.end - timedelta(days=span - 1)


def _recent_arm(
    name: str, description: str, days: int, *, seed: int | None = None, col_wise: bool = False
) -> Arm:
    """直近 `days` 日と強い雨の夜の日の腕（いまの作りの形）。"""
    return Arm(
        name,
        description,
        train_days=days,
        extra_days=RAIN_NIGHT_DAYS,
        seed=seed,
        col_wise=col_wise,
    )


def _thin_arm(name: str, description: str, spec: str) -> Arm:
    """全日を予算まで薄める腕。**強い雨の夜の日を守る**（学習の最後の 7 日は道具が守る）。"""
    return Arm(name, description, start=FIRST_DAY, thin=spec, thin_keep=RAIN_NIGHT_DAYS)


#: 腕（§4.2）。
ARMS: Final[Mapping[str, Arm]] = {
    one.name: one
    for one in (
        _recent_arm("A0", "直近 28 日と強い雨の夜 3 日（いまの作り）", 28),
        _recent_arm("A0s", "A0 と同じで種だけ変える（雑音）", 28, seed=NOISE_SEED),
        _recent_arm("A5", "直近 56 日と強い雨の夜 3 日", 56),
        Arm("A1", "09-08 からの全日（全濃度）", start=FIRST_DAY),
        _thin_arm("T19u", "全日・予算 1,920 万行・一様（重みで戻す）", f"u:{SMALL_BUDGET_ROWS}"),
        _thin_arm(
            "T19e", "全日・予算 1,920 万行・古いほど薄く", f"e:{SMALL_BUDGET_ROWS}:{HALF_LIFE_DAYS}"
        ),
        _thin_arm("T38u", "全日・予算 3,800 万行・一様（重みで戻す）", f"u:{LARGE_BUDGET_ROWS}"),
        _thin_arm(
            "T38e", "全日・予算 3,800 万行・古いほど薄く", f"e:{LARGE_BUDGET_ROWS}:{HALF_LIFE_DAYS}"
        ),
        _recent_arm("C0", "A0 と同じで force_col_wise（L6）", 28, col_wise=True),
        Arm(
            "A3",
            "10-05 からの全日（プロファイルが 28 日そろう日だけ）",
            start=FIRST_FULL_PROFILE_DAY,
        ),
        Arm("A1+", "A1 に 09-07（天気 0%）を足す", start=FIRST_SAMPLE_DAY),
    )
}


@dataclass(frozen=True)
class Run:
    """1 回の当てはめ（折り × 腕）。"""

    fold: Fold
    arm: Arm

    @property
    def label(self) -> str:
        return f"{self.fold.name}/{self.arm.name}"


def run_of(label: str) -> Run:
    """`F1/A0` を `Run` にする。**知らない折り・腕は止める。**"""
    fold, _, arm = label.partition("/")
    if fold not in FOLDS or arm not in ARMS:
        raise KeyError(f"知らない折りか腕です: {label!r}")
    return Run(FOLDS[fold], ARMS[arm])


#: 段ごとの回（§5.5）。**並びは走らせる順**——重い A1 を最後にして、時間が足りなくなっても
#: 両方の折りの A0・A0s・A5 が先にそろうようにする。
#:
#: 段 3 の F3 には、ここの 4 腕のほかに**段 2 で選んだ形を 1 つ**足す（`--only F3/<腕>`）。
#: どの形になるかは段 2 の結果で決まるので、ここには書けない（計画 §5.5）。
STAGES: Final[Mapping[int, tuple[str, ...]]] = {
    1: ("R/A0", "F1/A0", "F1/A0s", "F2/A0", "F2/A0s", "F1/A5", "F2/A5", "F1/A1", "F2/A1"),
    2: (
        "F1/C0",
        "F2/C0",
        "F1/T19u",
        "F2/T19u",
        "F1/T19e",
        "F2/T19e",
        "F1/T38u",
        "F2/T38u",
        "F1/T38e",
        "F2/T38e",
    ),
    3: ("F3/A0", "F3/A0s", "F3/A5", "F3/A1", "F1/A3", "F2/A3", "F1/A1+"),
}


def runs_of(stage: int) -> tuple[Run, ...]:
    return tuple(run_of(label) for label in STAGES[stage])


# ── 引数 ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class RunPaths:
    """1 回の書き出し先（`runs/<折り>/<腕>/`）。"""

    root: Path

    @property
    def report(self) -> Path:
        return self.root / "report.md"

    @property
    def predictions(self) -> Path:
        return self.root / "predictions.parquet"

    @property
    def artifact(self) -> Path:
        return self.root / "artifact.json.gz"

    @property
    def log(self) -> Path:
        return self.root / "stderr.log"

    @property
    def memory(self) -> Path:
        return self.root / "memory.jsonl"

    @property
    def measure(self) -> Path:
        return self.root / "measure.json"

    @property
    def done(self) -> Path:
        return self.root / "done.json"

    @property
    def failed(self) -> Path:
        return self.root / "failed.json"


def paths_of(runs: Path, run: Run) -> RunPaths:
    return RunPaths(runs / run.fold.name / run.arm.name)


def fit_argv(run: Run, local: Path, paths: RunPaths) -> tuple[str, ...]:
    """当てはめの引数。**`--upload`・`--register` は入らない**（`measure_fit` も断る）。"""
    return (
        sys.executable,
        "-m",
        "bikechance_ml.jobs.fit_lightgbm",
        *_window_argv(run),
        *_tuning_argv(run.arm),
        *("--candidates", CANDIDATE, "--local", str(local), "--allow-mixed-weather"),
        *("--report", str(paths.report), "--predictions", str(paths.predictions)),
        *("--out", str(paths.artifact)),
    )


def _window_argv(run: Run) -> list[str]:
    fold, arm = run.fold, run.arm
    span = ["--to", fold.end.isoformat(), "--eval-days", str(fold.eval_days)]
    span += ["--purge-days", str(fold.purge_days)]
    if arm.train_days is not None:
        span += ["--train-days", str(arm.train_days)]
    else:
        span += ["--from", run.arm.first_day(fold).isoformat()]
    if arm.extra_days:
        span += ["--extra-days", _days_text(arm.extra_days)]
    return span


def _tuning_argv(arm: Arm) -> list[str]:
    seed = [] if arm.seed is None else ["--seed", str(arm.seed)]
    wise = ["--col-wise"] if arm.col_wise else []
    thin = [] if arm.thin is None else ["--thin", arm.thin]
    keep = ["--thin-keep", _days_text(arm.thin_keep)] if arm.thin and arm.thin_keep else []
    return [*seed, *wise, *thin, *keep]


def _days_text(days: Sequence[date]) -> str:
    return ",".join(day.isoformat() for day in days)


# ── 入力の前もっての確かめ ────────────────────────────────────
def window_days(run: Run) -> tuple[date, ...]:
    """読む日（足す日を含む）。"""
    return (*run.arm.extra_days, *days_between(run.arm.first_day(run.fold), run.fold.end))


def fit_days(run: Run) -> tuple[date, ...]:
    """学習の日（足す日を含む。パージと検証を除く）。"""
    return tuple(day for day in window_days(run) if day <= run.fold.last_fit)


def required_paths(run: Run) -> tuple[str, ...]:
    """**無ければ走らせない**入力（`--local` の根からのパス）。

    `fit_lightgbm` は途中の欠けた日を飛ばし、プロファイルが無ければ B2 を**黙って**サンプルから
    作る（`jobs/climate.source_for`）。どちらも腕どうしの比べを静かに崩すので、先に止める。
    """
    samples = [features_path(day) for day in window_days(run)]
    version = [profile_path(run.fold.last_fit, profile.PROFILE_NAME)]
    dailies = [profile_path(day, profile.DAILY_NAME) for day in run.fold.recent]
    return (*samples, *version, *dailies)


def missing_inputs(run: Run, local: Path) -> tuple[str, ...]:
    return tuple(path for path in required_paths(run) if not (local / path).exists())
