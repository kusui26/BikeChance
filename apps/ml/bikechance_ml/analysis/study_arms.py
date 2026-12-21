"""学習の窓の調べの折りと腕（`docs/261219_PLAN_memory.md` §4.1・§4.2・§16.3・§17.2）。

**走らせる前に固定する**（MEM-05）。段 F・G の腕（v0.4）も同じ作法で、ここに足した。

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
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Final

from bikechance_ml.features import feature_sets, profile
from bikechance_ml.features.grid import features_path, profile_path
from bikechance_ml.jobs import profile_days
from bikechance_ml.jobs.fit_baseline import DEFAULT_TRAIN_DAYS
from bikechance_ml.jobs.window import days_between
from bikechance_ml.models import registry
from bikechance_ml.models.registration import (
    ARTIFACT_FILE,
    CARD_FILE,
    GATES_FILE,
    REGISTRATION_FILE,
)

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

#: 段 G のつまみ（§17.2）：G2 の新しさの重みの半減期（日。段 2 の e と同じ 4 週）、G3 の葉、
#: G4 の本数 × 学習率。
RECENCY_HALF_LIFE_DAYS: Final[int] = HALF_LIFE_DAYS
G3_LEAVES: Final[int] = 255
G4_CANDIDATE: Final[str] = "100:0.15"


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


#: 入賞の森を置く回の窓（§15.1・§18.1）：学習 〜12-20、パージ 12-21、検証 12-22〜12-28。
PLACING_FOLD: Final[str] = "P"

#: 置く回の腕（段 F・G の規則で決めた作り。計画の §13・§18.1、2026-12-22）。**置く窓（P）の
#: ほかの回は、同じ検証の行で測る比べ**（層 2。§21.7）で、門の表・カード・登録の本文を書かない。
PLACING_ARM: Final[str] = "G4-"

#: 折り（§4.1）。**R は R0 専用**（いまの森と同じ引数。検証 2 日）。**P は置く回**で、比べには
#: 使わない（`window_study` の比べは、A0 の済んだ折りだけを読む）。
FOLDS: Final[Mapping[str, Fold]] = {
    "R": Fold("R", date(2026, 12, 5), eval_days=2, note=f"いまの森 {PRODUCTION_FOREST} と同じ引数"),
    "F1": Fold("F1", date(2026, 12, 10), note="主"),
    "F2": Fold("F2", date(2026, 12, 3), note="主（F1 と検証が重ならない）"),
    "F3": Fold("F3", date(2026, 11, 19), note="段 3。雨の夜と祝日（11-23）を見る"),
    PLACING_FOLD: Fold(PLACING_FOLD, date(2026, 12, 20), note="入賞の森を置く回（§18.1）"),
}

#: 比べる基準の腕（§4.5）と、雑音の腕。
REFERENCE_ARM: Final[str] = "A0"
NOISE_ARM: Final[str] = "A0s"

#: 段 F の前の確かめ（§5.6）：いまのコードで A0 を当てはめ直す腕と、その折り。
RERUN_ARM: Final[str] = "A0e"
RERUN_FOLD: Final[str] = "F1"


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
    #: 特徴量の版（段 F・G。`features/feature_sets.py`）
    feature_set: str = feature_sets.V4.name
    #: 版で足す列の単調制約。**`None` は版の決まり**（v5 は付けない。段 F の判定、D-54 の追記）。
    #: 段 F・G で測った腕は、**測ったときの作りを明示する**（FLG・G1〜G5 は付け、FLG− は外した）
    #: ——版の決まりが変わっても、同じ引数で同じ森が出るように
    added_monotone: bool | None = None
    #: 新しさの重みの半減期（日。段 G の G2）
    recency_half_life_days: int | None = None
    #: 葉の数（段 G の G3）
    num_leaves: int | None = None
    #: 本数 × 学習率（段 G の G4 だけ 100 本）
    candidate: str = CANDIDATE

    @property
    def families(self) -> tuple[str, ...]:
        """足す族（v4 なら無い）。"""
        return feature_sets.feature_set(self.feature_set).families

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


#: 段 F の行（A0：直近 28 日と強い雨の夜 3 日）と、段 G の行（A1：09-08 からの全日・全濃度）。
_A0_ROWS: Final[Arm] = _recent_arm("A0", "", 28)
_A1_ROWS: Final[Arm] = Arm("A1", "", start=FIRST_DAY)


def _feature_arm(
    name: str, description: str, feature_set: str, *, added: bool | None = None
) -> Arm:
    """段 F の腕（§16.3）：**行は A0 のまま**、列だけを足す。"""
    return replace(
        _A0_ROWS,
        name=name,
        description=description,
        feature_set=feature_set,
        added_monotone=added,
    )


def _measured_monotone(feature_set: str) -> bool | None:
    """段 G を測ったときの足した単調制約：**FL の族があれば付けた**（無ければ付ける列が無い）。"""
    return True if "fl" in feature_sets.feature_set(feature_set).families else None


def _knob_arm(
    name: str,
    description: str,
    *,
    feature_set: str = "v5",
    seed: int | None = None,
    recency: int | None = None,
    leaves: int | None = None,
    candidate: str = CANDIDATE,
    decided: bool = False,
) -> Arm:
    """段 G の腕（§17.2）：**行は A1**、列は v5。つまみを 1 つずつ変える（G5 は組み合わせ）。

    `decided` なら、足した単調制約は**版の決まり**（段 F・G の後に足した腕）。そうでなければ
    段 G を測ったときのまま明示する（`_measured_monotone`）。
    """
    return replace(
        _A1_ROWS,
        name=name,
        description=description,
        feature_set=feature_set,
        seed=seed,
        recency_half_life_days=recency,
        num_leaves=leaves,
        candidate=candidate,
        added_monotone=None if decided else _measured_monotone(feature_set),
    )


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
        # ── 段 F（§16.3）。B・Bs は段 1 の A0・A0s を使い回す ──
        _recent_arm(
            RERUN_ARM, "A0 と同じ引数（E1・E2 のコードで段 1 の A0 と同じ森か確かめる）", 28
        ),
        _feature_arm("FL", "A0 + FL（流れ）", "v5-fl", added=True),
        _feature_arm("LG", "A0 + LG（84 日のプロファイル）", "v5-lg"),
        _feature_arm("FLG", "A0 + FL + LG（v5。本命）", "v5", added=True),
        _feature_arm("FLG-", "FLG から、足した単調制約を外す（制約の確かめ）", "v5", added=False),
        # ── 段 G（§17.2）。Q7（§15.2）は G1 と FLG を比べる ──
        _knob_arm("G1", "A1 + v5。70 本 × 0.15・葉 127（本命。ほかの腕の基準）"),
        _knob_arm("G1s", "G1 と同じで種だけ変える（雑音 noise_G）", seed=NOISE_SEED),
        _knob_arm("G2", "G1 + 新しさの重み（半減期 28 日）", recency=RECENCY_HALF_LIFE_DAYS),
        _knob_arm("G3", "G1 + 葉 255", leaves=G3_LEAVES),
        _knob_arm("G4", "G1 + 100 本 × 0.15", candidate=G4_CANDIDATE),
        # ── 結果しだいで足す回（事前登録。段 FG には入らない）──
        # 段 F が FLG 以外の族を選んだら、G1 をその族で走らせ直し、Q7 はそれで見る（§15.2）
        _knob_arm("G1-FL", "A1 + v5-fl（段 F が FL を選んだときの Q7）", feature_set="v5-fl"),
        _knob_arm("G1-LG", "A1 + v5-lg（段 F が LG を選んだときの Q7）", feature_set="v5-lg"),
        # 段 G で 2 つ以上のつまみが通ったら、組み合わせた G5 を走らせる（§17.2。12/24）
        _knob_arm(
            "G5-23",
            "G1 + 新しさの重み + 葉 255",
            recency=RECENCY_HALF_LIFE_DAYS,
            leaves=G3_LEAVES,
        ),
        _knob_arm(
            "G5-24",
            "G1 + 新しさの重み + 100 本",
            recency=RECENCY_HALF_LIFE_DAYS,
            candidate=G4_CANDIDATE,
        ),
        _knob_arm("G5-34", "G1 + 葉 255 + 100 本", leaves=G3_LEAVES, candidate=G4_CANDIDATE),
        _knob_arm(
            "G5-234",
            "G1 + 新しさの重み + 葉 255 + 100 本",
            recency=RECENCY_HALF_LIFE_DAYS,
            leaves=G3_LEAVES,
            candidate=G4_CANDIDATE,
        ),
        # ── 段 F・G の規則で決めた作り（計画の §13・§18.1。2026-12-22）──
        # 列は v5（FLG）、足した単調制約は外す（版の決まり）、100 本 × 0.15、行は全日
        _knob_arm(
            PLACING_ARM,
            "A1 + v5（足した単調制約なし）+ 100 本 × 0.15（段 F・G の規則どおりの作り。入賞の森）",
            candidate=G4_CANDIDATE,
            decided=True,
        ),
        # 層 2（§21.7）で、100 本の効きを分けるための腕（置かない）
        _knob_arm(
            "G1-",
            "A1 + v5（足した単調制約なし）。70 本 × 0.15（層 2：100 本の効きを分ける）",
            decided=True,
        ),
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


#: 段 F・G の 1 つの折りの回（§5.6）。**並びは走らせる順**：まず確かめ（A0e。F1 だけ）、
#: 次に軽い段 F、最後に重い段 G。G は基準（G1）と雑音（G1s）を先にする。
_FG_ARMS: Final[tuple[str, ...]] = ("FL", "LG", "FLG", "FLG-", "G1", "G1s", "G2", "G3", "G4")

#: 段ごとの回（§5.5）。**並びは走らせる順**——重い A1 を最後にして、時間が足りなくなっても
#: 両方の折りの A0・A0s・A5 が先にそろうようにする。
#:
#: 段 3 の F3 には、ここの 4 腕のほかに**段 2 で選んだ形を 1 つ**足す（`--only F3/<腕>`）。
#: どの形になるかは段 2 の結果で決まるので、ここには書けない（計画 §5.5）。
#:
#: 段 F・G（`FG`。§5.6）は F1 と F2 を 2 つのセッションに分けて並べられる（`--fold`）。
#: G1-FL・G1-LG・G5-* は結果しだいで足す回なので、ここには入れない（`--only` で走らせる）。
STAGES: Final[Mapping[str, tuple[str, ...]]] = {
    "1": ("R/A0", "F1/A0", "F1/A0s", "F2/A0", "F2/A0s", "F1/A5", "F2/A5", "F1/A1", "F2/A1"),
    "2": (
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
    "3": ("F3/A0", "F3/A0s", "F3/A5", "F3/A1", "F1/A3", "F2/A3", "F1/A1+"),
    "FG": (
        f"{RERUN_FOLD}/{RERUN_ARM}",
        *(f"F1/{arm}" for arm in _FG_ARMS),
        *(f"F2/{arm}" for arm in _FG_ARMS),
    ),
}


def runs_of(stage: str, fold: str | None = None) -> tuple[Run, ...]:
    """段の回。`fold` を渡せば、その折りの回だけ（段 F・G を 2 つのセッションに分ける）。"""
    if fold is not None and fold not in FOLDS:
        raise KeyError(f"知らない折りです: {fold!r}")
    chosen = (run_of(label) for label in STAGES[stage])
    return tuple(one for one in chosen if fold is None or one.fold.name == fold)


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
        return self.root / ARTIFACT_FILE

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

    @property
    def gates(self) -> Path:
        """門の表（**置く回だけ**）。"""
        return self.root / GATES_FILE

    @property
    def card(self) -> Path:
        """モデルカード（**置く回だけ**）。"""
        return self.root / CARD_FILE

    @property
    def registration(self) -> Path:
        """登録の本文（**置く回だけ**。手元の Mac が照らしてから登録する。E3）。"""
        return self.root / REGISTRATION_FILE


#: どの回にも要る書き出し（無ければ落ちた回にする）。
REQUIRED_OUTPUTS: Final[tuple[str, ...]] = ("report.md", "predictions.parquet", ARTIFACT_FILE)
#: 置く回に足して要る書き出し（§18.1：門の表・モデルカード・登録の本文。E3）。**名前は手元の
#: 登録の口（`jobs/register_forest.py`）と同じ 1 つ**（`models/registration.py`）。
PLACING_OUTPUTS: Final[tuple[str, ...]] = (GATES_FILE, CARD_FILE, REGISTRATION_FILE)


def required_outputs(run: Run) -> tuple[str, ...]:
    return (*REQUIRED_OUTPUTS, *(PLACING_OUTPUTS if placing(run) else ()))


def placing(run: Run) -> bool:
    """**置く回か**（成果物に門の表・カード・登録の本文を添える。§18.1）。置く窓の腕だけ。"""
    return on_placing_rows(run) and run.arm.name == PLACING_ARM


def on_placing_rows(run: Run) -> bool:
    """**置く窓（P）の回か**。どれも、いまの森を同じ検証の行で測る（D-51・層 2。§21.7）。"""
    return run.fold.name == PLACING_FOLD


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
        *("--candidates", run.arm.candidate, "--local", str(local), "--allow-mixed-weather"),
        *("--report", str(paths.report), "--predictions", str(paths.predictions)),
        *("--out", str(paths.artifact)),
        *_placing_argv(run, paths),
    )


def _placing_argv(run: Run, paths: RunPaths) -> list[str]:
    """置く窓の回：**いまの森を同じ検証の行で測る**（写しの成果物から。D-51・層 2）。置く回は
    門の表・カード・登録の本文も書く（E3）。"""
    compared = ["--compare-forests", PRODUCTION_FOREST] if on_placing_rows(run) else []
    if not placing(run):
        return compared
    written = ["--gates", str(paths.gates), "--card", str(paths.card)]
    return [*compared, *written, "--registration", str(paths.registration)]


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
    return [*seed, *wise, *thin, *keep, *_feature_argv(arm), *_knob_argv(arm)]


def _feature_argv(arm: Arm) -> list[str]:
    """段 F・G の列。**v4 の腕には何も足さない**（段 1〜3 の引数は変えない）。足した単調制約は
    **明示した腕だけ**旗を付ける（版の決まりの腕には付けない。置ける作りのまま）。"""
    if arm.feature_set == feature_sets.V4.name:
        return []
    return ["--feature-set", arm.feature_set, *_MONOTONE_FLAGS[arm.added_monotone]]


#: 足した単調制約の旗（`None` は版の決まりで、旗を付けない）。
_MONOTONE_FLAGS: Final[Mapping[bool | None, tuple[str, ...]]] = {
    True: ("--added-monotone",),
    False: ("--no-added-monotone",),
    None: (),
}


def _knob_argv(arm: Arm) -> list[str]:
    half = arm.recency_half_life_days
    recency = [] if half is None else ["--recency-half-life", str(half)]
    leaves = [] if arm.num_leaves is None else ["--num-leaves", str(arm.num_leaves)]
    return [*recency, *leaves]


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
    v5 の列の日次の表も同じで、無い日は**黙って**窓から抜ける（`jobs/profile_days.py`）。
    """
    samples = [features_path(day) for day in window_days(run)]
    version = [profile_path(run.fold.last_fit, profile.PROFILE_NAME)]
    days = sorted({*run.fold.recent, *added_days(run)})
    dailies = [profile_path(day, profile.DAILY_NAME) for day in days]
    forests = [registry.local_artifact(PRODUCTION_FOREST)] if on_placing_rows(run) else []
    return (*samples, *version, *dailies, *forests)


def added_days(run: Run) -> tuple[date, ...]:
    """v5 の列が読む日次の日（無い腕は空）。**データの始まり（09-07）より前は数えない**——
    そこは本当に無い日で、どの腕でも同じく窓から抜ける（`lg_n_days` に出る）。
    """
    needed = profile_days.needed_days(window_days(run), run.arm.families)
    return tuple(day for day in needed if day >= FIRST_SAMPLE_DAY)


def missing_inputs(run: Run, local: Path) -> tuple[str, ...]:
    return tuple(path for path in required_paths(run) if not (local / path).exists())
