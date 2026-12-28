"""LightGBM v1 の候補を当てはめ、門の表を決め、選んだ 1 つを置いて登録する（W6 の PR F）。

**ここは副作用の置き場所。** 行列の作り方は `models/matrix.py`、成果物は
`models/artifact.py`、門の表は `models/gates.py`、候補の比べ方は `eval/candidates.py`、
報告書の §12 は `eval/candidate_report.py` にある（CLAUDE.md §3）。

**v1 は LightGBM 単体では配らない**（W6 の契約 33）。セルごとに、LightGBM が門の相手
（**本番と同じ作り方の B3**。W6-10、契約 36）を 2% 以上改善したところ（D-62）だけ LightGBM を
配る。**その門の表はここで決め、森の隣に置く**（契約 35）。合成器（PR H）がそれを読み、
1 つの成果物に焼き付ける。

**候補は本数と学習率の組で受ける**（契約 37）。同じ行列・同じ `Dataset` から候補を順に
育て、**同じ検証の行の上で**並べる（報告書の §12）。**置くのは `--choose` で選んだ 1 つ
だけ**で、選ぶのは人である（報告書の ⑩、D-32 の (c) を読んでから）。

使い方（環境変数は `.env` から読み込んでから）:

    set -a; . ./.env; set +a
    cd apps/ml
    # 候補を並べる（置かない）
    ./.venv/bin/python -m bikechance_ml.jobs.fit_lightgbm \\
        --to 2026-10-07 --train-days 27 --eval-days 2 \\
        --candidates 50:0.15,100:0.15,300:0.05 --report /tmp/fit.md
    # 選んだ 1 つを置いて登録する（**確認を取ってから**）
    ./.venv/bin/python -m bikechance_ml.jobs.fit_lightgbm \\
        --to 2026-10-08 --train-days 28 --eval-days 2 --candidates 100:0.15 \\
        --card ../../docs/model_cards/{version}.md --upload --register

**28 日ぶんは手元（8 GB）に載らない**ので、本番の当てはめは Actions の
`fit-lightgbm.yml` で回す（W6-18）。

**当てはめた木は numpy の形に平たくしてから配る**（W4 の PR E′）。配信のランタイムに
OpenMP が無く `import lightgbm` が落ちるため（W4 プラン §12 の 126）。**平たくした森が
`Booster.predict` と同じ値を出すことを、成果物を書く前に照合する**
（`refuse_if_different`）。1 つでも違えば書かない。

**天気の被覆が日によって違えば、当てはめる前に止まる**（W4 の PR I）。承知のうえで
混ぜるなら `--allow-mixed-weather` を付ける——**付けた事実は
`model_versions.metrics.weather` に残る。**

**道具が 2 つある**（W12 プランの W12-06 で測るだけの回に作り、**W13 の PR F で置く回・登録する
回でも使えるようにした**。開発プランの D-49）：

* `--extra-days`：**窓より古い日を学習に足す**（9 月の強い雨の夜など。W11 プランの所見 248）。
  足した日は学習の側に入り、検証とパージには入らない。版の名前（最後の学習日）も、門の相手の
  B3（学習の最後の 7 暦日）も変わらない。**足した日は、登録簿（`train_days` と
  `metrics.extra_days`、`note`）・モデルカード・報告書に残す**——学習期間を「最初〜最後」だけで
  書くと、離れた日の間もすべて学んだように読める
* `--compare-forests`：**置いてある森を読み、同じ検証の行で測る**。報告書の §3〜§11 に列が
  増え、§13 の「雨と到着の時間帯」で並ぶ（雨の夜で配信中の森を下回らないかを、置く前に見る。
  D-49）。**読むだけで何も書かない**——門の表は候補だけで決まる（`candidates.summarize`）

**早期終了は使わない。** 検証の行は門を決めるのに使う。本数の選択にまで使うと、その行で
B3 と比べる意味がさらに薄れる（同じ行で選んで測るほど良く見える。W6-14）。本数は候補
ごとに固定し、並べて人が選ぶ。

**学習の窓の調べのための道具**（`docs/261219_PLAN_memory.md` §5.3。森の作りを変えるものは
**測るだけの回**に限り、`--upload`・`--register` と一緒なら断る）：

* `--seed`：乱数の種を変える（雑音の大きさを見る腕 A0s）
* `--col-wise`：`force_col_wise` で作る（L6 の A/B）。`deterministic` のもとでは木が row-wise と
  ビット単位で同じだった（手元の小さな通しと合成データ。本物の大きさは C0 で確かめる）
* `--thin`・`--thin-keep`：学習の行を予算まで薄める（`models/thinning.py`）。**学習の最後の 7 日は
  言わなくても守る**（門の相手の B3 の日）
* `--predictions`：検証の行の予測を Parquet に書く（`eval/prediction_table.py`）。森は変えない
* **`--local` だけのときは Storage を開かない**（秘密が要らない。Colab で走らせるため）
* 環境変数 `BIKECHANCE_MEMORY_TRACE` で、段ごとの常駐を書き出す（`jobs/memory_trace.py`）
"""

import argparse
import hashlib
import importlib.metadata
import platform
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Final, Protocol

import lightgbm as lgb
import numpy as np
import pyarrow.parquet as pq

from bikechance_ml.baselines import climatology
from bikechance_ml.config import read_storage_config
from bikechance_ml.eval import (
    candidate_report,
    candidates,
    gates,
    harness,
    metrics,
    prediction_table,
    rain_bands,
    report,
)
from bikechance_ml.eval.candidates import (
    Candidate,
    CandidateError,
    EceSummary,
    ForestFacts,
    Importance,
    Summary,
)
from bikechance_ml.eval.dataset import TARGETS, Samples, Target
from bikechance_ml.eval.split import DaySplit, mask_of, runs_text, split_days
from bikechance_ml.features import coverage, feature_sets
from bikechance_ml.features.arrays import Bools, Features, Float64
from bikechance_ml.features.constants import HORIZONS_MIN
from bikechance_ml.features.fingerprint import Fingerprint
from bikechance_ml.io.supabase import SupabaseIo, open_storage
from bikechance_ml.jobs import climate, forest_scores, memory_trace, profile_days, provenance
from bikechance_ml.jobs.cards import LABEL_PATTERN, card_reference, expand
from bikechance_ml.jobs.fit_baseline import DEFAULT_TRAIN_DAYS
from bikechance_ml.jobs.window import (
    Added,
    Window,
    day_reader,
    days_between,
    fingerprints,
    matrix_of,
    read_window,
    samples_of,
)
from bikechance_ml.models import artifact as lightgbm_artifact
from bikechance_ml.models import forest, matrix, registration, registry, thinning
from bikechance_ml.models import gates as gate_tables
from bikechance_ml.models.registry import LIGHTGBM_KIND

#: 版の付け方。**最後の学習日**を入れる（いつまでのデータで作ったかが名前で分かる）。
VERSION_PREFIX: Final[str] = "lgbm-v1"

#: 既定の候補（設計どおりの 300 本・0.05。v0 と同じ森）。
DEFAULT_CANDIDATES: Final[str] = "300:0.05"

#: 葉の数の既定（開発プラン §7.2。段 G の G3 は 255 を測って採らなかった）。
DEFAULT_LEAVES: Final[int] = 127

#: ハイパーパラメータ（開発プラン §7.2 の初期値）。**学習率は候補が持つ**（契約 37）。
#: **乱数の種を固定する**（§7.5）。
PARAMS: Final[Mapping[str, object]] = {
    "objective": "binary",
    "num_leaves": DEFAULT_LEAVES,
    "min_data_in_leaf": 1000,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 10.0,
    "seed": 20260910,
    "deterministic": True,
    "force_row_wise": True,
    "verbose": -1,
}


#: 平たくした森と `Booster.predict` が「同じ」とみなせる幅（確率の絶対差）。
#:
#: **倍精度の足し算の順が違うぶん**（300 本の葉の値を numpy は対で、LightGBM は順に
#: 足す）は 1e-13 くらい。**枝を 1 つ間違えたときの差**は 1e-1 くらい。その間に取る。
MAX_DISAGREEMENT: Final[float] = 1e-9

#: 照合に足す「実データが踏まない枝」の行数（全欠損・全 0・未知のカテゴリを各この数）。
STRESS_ROWS: Final[int] = 2_000

#: 葉の数の下限（LightGBM が受け付ける最小。`--num-leaves`）。
MIN_LEAVES: Final[int] = 2

#: 未知のカテゴリとして渡す値。**語彙のどれよりも大きい**（ビット集合の外に落ちる）。
UNSEEN_CATEGORY: Final[float] = 9.0e4

#: ⑦ 1 行 1 木の秒を測る行（系統ごとの上限）と回数。**最小を取る**——機械のぶれは
#: 遅い側にしか出ない（`models/forest.py` の `BLOCK_ROWS` を決めたときと同じ作法）。
TIMING_ROWS: Final[int] = 50_000
TIMING_REPEATS: Final[int] = 3

#: 比べる森（`--compare-forests`）の、報告書の列の名前の前に付ける語（候補は「LGBM 70×0.15」）。
COMPARED_PREFIX: Final[str] = "森"

#: 雨を見る列（§13。W12-06）。**到着の時刻の降水の予報**（発行時の値）で、森が見たのと同じ値。
RAIN_COLUMN: Final[str] = "precip_mm_target"

#: §13 の基準（比べる森が無いとき）。**門の相手と同じ B3**。
GATE_BASELINE: Final[str] = "B3"

#: 足した日の説明（カードと報告書で同じ文にする。D-49）。
EXTRA_DAYS_NOTE: Final[str] = (
    "窓より古い日を学習の側にだけ足した。検証・パージ・門の相手の B3（学習の最後の 7 暦日）には"
    "入らない。開発プランの D-49"
)


class ForestMismatchError(RuntimeError):
    """平たくした森が `Booster.predict` と違う値を出した。**成果物を書かない。**"""


class OptionError(ValueError):
    """引数の組み合わせが通らない。**当てはめる前に止める**（28 日を回してから捨てない）。"""


class MissingLastDayError(RuntimeError):
    """`--to` の日の学習サンプルが無い。**検証日が 1 日ずれた窓で、黙って当てはめない。**"""


class MissingExtraDayError(RuntimeError):
    """`--extra-days` の日の学習サンプルが無い。**頼まれた日を黙って落とさない。**"""


class CompareForestError(RuntimeError):
    """比べる森を読めない（森でない・成果物が無い・知らない特徴量の版）。**別の森で測らない。**"""


# ── 測るだけの回の作りの差（`docs/261219_PLAN_memory.md` §4.2）─────────
@dataclass(frozen=True)
class Tuning:
    """森の作りを変える指定。**既定（何も変えない）以外は、測るだけの回に限る**（`request_of`）。"""

    #: 乱数の種（A0s）。`None` なら `PARAMS` のまま
    seed: int | None = None
    #: `force_col_wise` で作る（L6 の A/B）
    col_wise: bool = False
    #: 学習の行の薄め方（T19・T38）
    thin: thinning.ThinSpec | None = None
    #: 版で足す列の単調制約を入れるか（`matrix.ADDED_MONOTONE_COLUMNS`）。**`None` は版の決まり**
    #: （`FeatureSet.added_monotone`。v5 は付けない）。明示する（段 F の FLG・FLG− を測り直す）のは
    #: 測るだけの回
    added_monotone: bool | None = None
    #: 新しさの重みの半減期（日。段 G の G2）。**行の重みに掛けるだけ**で、行は減らさない
    #: （`recency_scales`）。`None` なら掛けない
    recency_half_life_days: float | None = None
    #: 葉の数（段 G の G3）。`None` なら `PARAMS` のまま
    num_leaves: int | None = None

    @property
    def is_default(self) -> bool:
        return (
            self.seed is None
            and not self.col_wise
            and self.thin is None
            and self.added_monotone is None
            and self.recency_half_life_days is None
            and self.num_leaves is None
        )

    def overrides(self) -> dict[str, object]:
        """`PARAMS` に重ねる値。**薄め方と新しさの重みはパラメータではない**（行と重みを変える
        だけ）ので入らない。"""
        seed: dict[str, object] = {} if self.seed is None else {"seed": self.seed}
        wise: dict[str, object] = (
            {"force_row_wise": False, "force_col_wise": True} if self.col_wise else {}
        )
        leaves: dict[str, object] = (
            {} if self.num_leaves is None else {"num_leaves": self.num_leaves}
        )
        return {**seed, **wise, **leaves}

    def describe(self) -> str:
        half = self.recency_half_life_days
        parts = [
            *([f"種 {self.seed}"] if self.seed is not None else []),
            *(["force_col_wise"] if self.col_wise else []),
            *([self.thin.describe()] if self.thin is not None else []),
            *([_MONOTONE_NAMES[self.added_monotone]] if self.added_monotone is not None else []),
            *([f"新しさの重み（半減期 {half:g} 日）"] if half is not None else []),
            *([f"葉 {self.num_leaves}"] if self.num_leaves is not None else []),
        ]
        return "・".join(parts) if parts else "既定"

    def monotone_for(self, chosen: feature_sets.FeatureSet) -> bool | None:
        """**この版で効く**足した列の単調制約（明示が無ければ版の決まり）。

        FL の族の無い版（v4・`v5-lg`）には、付ける列が無い。
        """
        return chosen.added_monotone if self.added_monotone is None else self.added_monotone

    def resolved(self, chosen: feature_sets.FeatureSet) -> "Tuning":
        """**当てはめに渡す形**：足した列の単調制約を版で解いたもの（`params_for` が読む）。"""
        return replace(self, added_monotone=self.monotone_for(chosen))


#: 足した列の単調制約を明示したときの書き方（報告書・カード）。
_MONOTONE_NAMES: Final[Mapping[bool, str]] = {
    True: "足した列の単調制約あり",
    False: "足した列の単調制約なし",
}

#: 何も変えない作り（置く回・週次の当てはめはいつもこれ）。
DEFAULT_TUNING: Final[Tuning] = Tuning()

#: 成果物の `params` に残す、足した列の単調制約の鍵（FL の族のある版だけ。`build_artifact`）。
ADDED_MONOTONE_PARAM: Final[str] = "added_monotone"


# ── 指定 ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class Outputs:
    """手元に書くもの（`{version}` は版の名前に置き換える）。"""

    out: str | None
    gates: str | None
    report: str | None
    card: str | None
    #: 検証の行の予測（Parquet。学習の窓の調べ。森は変えないので、置く回でも書ける）
    predictions: str | None = None
    #: 登録の本文の封筒（Colab の置く回。手元の Mac が照らしてから登録する。E3・D-56）
    registration: str | None = None


@dataclass(frozen=True)
class Request:
    """コマンドの指定。**組み合わせを確かめ終えたもの**（`request_of`）。"""

    days: tuple[date, ...]
    eval_days: int
    purge_days: int
    candidates: tuple[Candidate, ...]
    #: 置く・登録する・カードと門の表を書く候補。**候補が 1 つなら、それ**
    chosen: Candidate | None
    label: str | None
    local: Path | None
    outputs: Outputs
    upload: bool
    register: bool
    from_profiles: bool
    allow_mixed_weather: bool
    #: 窓より古い、学習に足す日（W12-06・D-49）。置く回でも使える
    extra_days: tuple[date, ...] = ()
    #: 同じ検証の行で測る、置いてある森の版（W12-06・D-49）。**読むだけ**で、置く回でも使える
    compare_forests: tuple[str, ...] = ()
    #: 森の作りの差（学習の窓の調べ）。**測るだけの回だけ**
    tuning: Tuning = DEFAULT_TUNING
    #: 特徴量の版（`features/feature_sets.py`）。**置けるのは v4 と v5**（推論が列を作れる版）
    feature_set: feature_sets.FeatureSet = feature_sets.V4
    #: 当てはめずに、比べる森と B0〜B3 を測るだけ（`--score-only`。Actions の照らし。E3）
    score_only: bool = False
    #: 測り直す回で、**登録簿と照らせなければ失敗にする森の版**（`--verify`。比べる森の 1 つ）
    verify: str | None = None

    @property
    def needs_storage(self) -> bool:
        """**Storage を開くか。** `--local` で置かないなら開かない（秘密が要らない。Colab）。
        比べる森も、`--local` の回は写しから読む（E3）。"""
        return self.local is None or self.upload


def request_of(options: argparse.Namespace) -> Request:
    """指定を確かめて `Request` にする。**通らない組み合わせは、ここで止める。**"""
    wanted = candidates.parse_candidates(options.candidates)
    chosen = chosen_of(wanted, options.choose)
    refuse_unwritable(options, chosen)
    extra = parse_extra_days(options.extra_days)
    compared = parse_compare_forests(options.compare_forests)
    chosen_set = feature_set_of(options)
    tuning = tuning_of(options)
    refuse_combinations(options, compared, chosen_set, tuning)
    return Request(
        days=with_extra_days(_days_of(options), extra),
        eval_days=options.eval_days,
        purge_days=options.purge_days,
        candidates=wanted,
        chosen=chosen,
        label=options.label,
        local=Path(options.local) if options.local else None,
        outputs=outputs_of(options),
        upload=options.upload,
        register=options.register,
        from_profiles=not options.no_profile,
        allow_mixed_weather=options.allow_mixed_weather,
        extra_days=extra,
        compare_forests=compared,
        tuning=tuning,
        feature_set=chosen_set,
        score_only=options.score_only,
        verify=options.verify,
    )


def outputs_of(options: argparse.Namespace) -> Outputs:
    """書き出し先（`{version}` は版の名前に置き換わる）。"""
    return Outputs(
        options.out,
        options.gates,
        options.report,
        options.card,
        options.predictions,
        options.registration,
    )


def refuse_combinations(
    options: argparse.Namespace,
    compared: Sequence[str],
    chosen_set: feature_sets.FeatureSet,
    tuning: Tuning,
) -> None:
    """作り・特徴量の版・測り直しの組み合わせ。**通らなければ `OptionError`。**"""
    refuse_tuning_when_placing(options, tuning)
    refuse_added_monotone_without_flow(chosen_set, tuning)
    refuse_writing_when_scoring(options, compared, tuning)
    refuse_unverifiable(options, compared)


def refuse_unverifiable(options: argparse.Namespace, compared: Sequence[str]) -> None:
    """`--verify` は**測り直す回で、比べる森の 1 つを、登録簿と**照らす（手元の回は読まない）。"""
    if options.verify is None:
        return
    if not options.score_only:
        raise OptionError("--verify は --score-only と一緒に使います（測り直す回の照らし）")
    if options.verify not in compared:
        raise OptionError(f"--verify の森は --compare-forests の中から選びます: {options.verify}")
    if options.local:
        raise OptionError("--verify は登録簿と照らします（--local の回は登録簿を読まない）")


def refuse_writing_when_scoring(
    options: argparse.Namespace, compared: Sequence[str], tuning: Tuning
) -> None:
    """**`--score-only` は測るだけ**：比べる森が要り、森を書く・置く・作りを変える指定は断る。"""
    if not options.score_only:
        return
    if not compared:
        raise OptionError("--score-only には --compare-forests が要ります（測り直す森）")
    used = _writing_flags(options)
    if used or not tuning.is_default:
        named = "・".join(used) if used else tuning.describe()
        raise OptionError(
            f"--score-only は当てはめません（森を書く・作りを変える指定は断る）: {named}"
        )


def _writing_flags(options: argparse.Namespace) -> list[str]:
    """森を書く・置く・選ぶ指定のうち、渡されたもの（`--score-only` と一緒には使わない）。"""
    flags = {
        "--out": options.out,
        "--gates": options.gates,
        "--card": options.card,
        "--registration": options.registration,
        "--predictions": options.predictions,
        "--choose": options.choose,
        "--upload": options.upload,
        "--register": options.register,
    }
    return [flag for flag, value in flags.items() if value]


def feature_set_of(options: argparse.Namespace) -> feature_sets.FeatureSet:
    """特徴量の版を読む。**置けない版（測るだけの v5-fl・v5-lg）は、置く回で止める。**"""
    try:
        chosen = feature_sets.feature_set(options.feature_set)
    except feature_sets.UnknownFeatureSetError as error:
        raise OptionError(str(error)) from error
    if not chosen.placeable and (options.upload or options.register):
        raise OptionError(
            f"特徴量の版 {chosen.name} は置けません（測るだけの回で使う。"
            "--upload・--register と一緒に使わない）"
        )
    return chosen


def refuse_added_monotone_without_flow(chosen: feature_sets.FeatureSet, tuning: Tuning) -> None:
    """**足した列の単調制約の明示は FL の族のある版だけ**（無い版では何も変わらない）。"""
    if tuning.added_monotone is not None and chosen.added_monotone is None:
        raise OptionError(
            "--added-monotone・--no-added-monotone は FL の族のある版（v5・v5-fl）で使います: "
            f"{chosen.name}"
        )


def tuning_of(options: argparse.Namespace) -> Tuning:
    """森の作りの差を読む。**`--thin-keep` だけでは何も薄めない**ので、書き間違いとして止める。"""
    keep = parse_day_list(options.thin_keep, "--thin-keep")
    if keep and not options.thin:
        raise OptionError("--thin-keep は --thin と一緒に使います")
    try:
        thin = None if not options.thin else thinning.parse_spec(options.thin, keep)
    except thinning.ThinError as error:
        raise OptionError(str(error)) from error
    return Tuning(
        seed=options.seed,
        col_wise=options.col_wise,
        thin=thin,
        added_monotone=options.added_monotone,
        recency_half_life_days=positive_or_none(options.recency_half_life, "--recency-half-life"),
        num_leaves=leaves_or_none(options.num_leaves),
    )


def positive_or_none(value: float | None, flag: str) -> float | None:
    """正の数か、渡されなければ `None`。**0 以下は止める**（重みが 0 や無限大になる）。"""
    if value is not None and not value > 0:
        raise OptionError(f"{flag} は正の数です: {value}")
    return value


def leaves_or_none(value: int | None) -> int | None:
    """葉の数。**2 以上**（LightGBM の下限）。渡されなければ `None`。"""
    if value is not None and value < MIN_LEAVES:
        raise OptionError(f"--num-leaves は {MIN_LEAVES} 以上です: {value}")
    return value


def refuse_tuning_when_placing(options: argparse.Namespace, tuning: Tuning) -> None:
    """**森の作りを変える指定は、測るだけの回に限る**（§5.3 の 3・7）。

    **採ると決めた作りは、指定ではなく既定にする**（段 F で外すと決めた足した単調制約は v5 の
    決まり。`FeatureSet.added_monotone`）。置く回が通るのは既定の作りだけで、決まりと違う作りを
    明示した回は、測るだけの回である。
    """
    if not tuning.is_default and (options.upload or options.register or options.registration):
        raise OptionError(
            "--seed・--col-wise・--thin・--added-monotone・--no-added-monotone・--recency-half-life・"
            "--num-leaves は測るだけの回で使います"
            f"（--upload・--register・--registration と一緒に使わない）: {tuning.describe()}"
        )


def _days_of(options: argparse.Namespace) -> tuple[date, ...]:
    return window_days(
        options.start, options.end, options.train_days, options.eval_days, options.purge_days
    )


def chosen_of(wanted: Sequence[Candidate], choose: str | None) -> Candidate | None:
    """置く候補。**`--choose` が無ければ、候補が 1 つのときだけそれ**（2 つ以上は人が選ぶ）。"""
    if choose is None:
        return wanted[0] if len(wanted) == 1 else None
    one = candidates.parse_one(choose)
    if one not in wanted:
        raise OptionError(f"--choose {choose} が --candidates の中にありません")
    return one


def refuse_unwritable(options: argparse.Namespace, chosen: Candidate | None) -> None:
    """**置く・登録するときの決まり。** 置いていない成果物と、カードの無い版は登録しない。"""
    if options.register and not options.upload:
        raise OptionError(
            "--register は --upload と一緒に使います（置いていない成果物を登録しない）"
        )
    if options.register and not options.card:
        raise OptionError("--register にはモデルカード（--card）が要ります（CLAUDE.md §6）")
    if (options.upload or options.registration) and chosen is None:
        raise OptionError("候補が 2 つ以上あるときは、置く候補を --choose で選びます")
    refuse_registration_without_files(options)
    if options.label is not None and LABEL_PATTERN.match(options.label) is None:
        raise OptionError(
            f"--label は英小文字で始まる英小文字と数字（20 字まで）です: {options.label!r}"
        )


def refuse_registration_without_files(options: argparse.Namespace) -> None:
    """**登録の本文は、照らすファイルと一緒に書く**（森・門の表・カード。E3）。

    封筒はファイルの SHA-256 を持ち、手元の Mac がそれと照らしてから置く。ファイルの無い封筒は
    登録できない。
    """
    lacking = [
        flag
        for flag, value in (
            ("--out", options.out),
            ("--gates", options.gates),
            ("--card", options.card),
        )
        if options.registration and not value
    ]
    if lacking:
        raise OptionError(f"--registration には {'・'.join(lacking)} が要ります（照らすファイル）")


def parse_extra_days(text: str | None) -> tuple[date, ...]:
    """`--extra-days` を日の並びにする。**同じ日を 2 度書いたら止める**（書き間違いの見込み）。"""
    return parse_day_list(text, "--extra-days")


def parse_day_list(text: str | None, flag: str) -> tuple[date, ...]:
    """カンマで並べた日を、昇順の並びにする。**同じ日を 2 度書いたら止める。**"""
    if not text:
        return ()
    days = tuple(_day(one.strip()) for one in text.split(","))
    if len(set(days)) != len(days):
        raise OptionError(f"{flag} に同じ日が 2 度あります: {text!r}")
    return tuple(sorted(days))


def with_extra_days(window: Sequence[date], extra: Sequence[date]) -> tuple[date, ...]:
    """窓の前に、足す日を並べる。**窓の最初の日より前の日だけ**を受ける。

    `split_days` は**新しい順に**検証とパージを取るので、窓の中や後の日を足すと、
    その日が検証やパージに入りうる（学習のつもりの日で測ることになる）。前の日だけなら、
    足した日はかならず学習の側に入る。
    """
    late = [day for day in extra if day >= window[0]]
    if late:
        listed = "、".join(day.isoformat() for day in late)
        raise OptionError(f"--extra-days は窓の最初の日（{window[0]}）より前の日だけです: {listed}")
    return (*sorted(extra), *window)


def parse_compare_forests(text: str | None) -> tuple[str, ...]:
    """`--compare-forests` を版の並びにする。**森の版（`lgbm-v1-…`）だけ、同じ版は 1 度だけ。**"""
    if not text:
        return ()
    names = tuple(one.strip() for one in text.split(","))
    wrong = [name for name in names if not name.startswith(f"{VERSION_PREFIX}-")]
    if wrong or len(set(names)) != len(names):
        raise OptionError(
            f"--compare-forests は {VERSION_PREFIX}- で始まる森の版をカンマで並べます"
            f"（同じ版は 1 度）: {text!r}"
        )
    return names


def window_days(
    start: str | None, end: str, train_days: int | None, eval_days: int, purge_days: int
) -> tuple[date, ...]:
    """読む暦日。**始まりは `--from` か `--train-days` のどちらか 1 つで決める。**

    `--train-days N` は「学習 N 日・パージ・検証」がちょうど `--to` で終わる窓
    （W6-14 は学習 28 日・パージ 1 日・検証 2 日）。両方あると片方が黙って無視される。
    """
    last = _day(end)
    first = _start(start, last, train_days, eval_days + purge_days)
    if first > last:
        raise OptionError(f"始まり（{first}）が終わり（{last}）より後です")
    return days_between(first, last)


def _start(start: str | None, last: date, train_days: int | None, rest: int) -> date:
    if start is not None and train_days is None:
        return _day(start)
    if start is None and train_days is not None and train_days >= 1:
        return last - timedelta(days=train_days + rest - 1)
    raise OptionError("窓の始まりは --from か --train-days（1 以上）のどちらか 1 つで決めます")


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise OptionError(f"日付は YYYY-MM-DD で書きます: {text!r}") from error


def model_version_for(days: Sequence[date], label: str | None = None) -> str:
    """版の名前。**最後の学習日**を入れ、印があれば間に挟む（`lgbm-v1-rehearsal-20261005`）。"""
    marked = f"-{label}" if label else ""
    return f"{VERSION_PREFIX}{marked}-{days[-1]:%Y%m%d}"


def baseline_days(fit_days: Sequence[date]) -> tuple[date, ...]:
    """**門の相手の B3 を当てはめる日**（W6-10、契約 36）：学習窓の最後の 7 暦日。

    本番の B3（`fit_baseline`）は「昨日までの `DEFAULT_TRAIN_DAYS` 日」で当てはめる。
    **暦日で数えるのも同じ**で、読めなかった日はそのまま抜ける（日を足して埋めない）。
    """
    last = fit_days[-1]
    return tuple(day for day in fit_days if (last - day).days < DEFAULT_TRAIN_DAYS)


# ── 当てはめる ────────────────────────────────────────────────
@dataclass(frozen=True)
class TrainRows:
    """LightGBM に渡す学習の行。**薄めなければ、学習の日の行ぜんぶ**（いまの作りと同じ）。"""

    #: サンプルの行の上の真偽
    mask: Bools
    #: 日 → その日の行の上の真偽。**薄めた日だけ**（載っていない日は全部使う）
    keep: Mapping[date, Bools] = field(default_factory=dict)
    #: 重みに掛ける数（**`u` で薄めたときと、新しさの重み（G2）のときだけ**。並びは `mask` で
    #: 選んだ行）
    scale: Float64 | None = None
    plan: thinning.ThinPlan | None = None

    @property
    def count(self) -> int:
        return int(self.mask.sum())


def train_rows(
    window: Window,
    samples: Samples,
    split: DaySplit,
    spec: thinning.ThinSpec | None,
    recency_half_life_days: float | None = None,
) -> TrainRows:
    """学習の行と重みの倍率。**何も指定しなければ `mask_of(samples, split.fit)` そのもの。**

    新しさの重み（G2）は、薄めた後の行に掛ける（薄めの `u` の倍率とも掛け合わせる）。
    """
    rows = thinned_rows(window, samples, split, spec)
    if recency_half_life_days is None:
        return rows
    factors = recency_scales(window, split.fit, rows.keep, recency_half_life_days)
    return replace(rows, scale=factors if rows.scale is None else rows.scale * factors)


def thinned_rows(
    window: Window, samples: Samples, split: DaySplit, spec: thinning.ThinSpec | None
) -> TrainRows:
    """学習の行を決める。**薄めなければ `mask_of(samples, split.fit)` そのもの。**

    **守る日は、学習の最後の 7 日（門の相手の B3 の日）と `--thin-keep` の日**（§4.3）。
    """
    fit_mask = mask_of(samples, split.fit)
    if spec is None:
        return TrainRows(fit_mask)
    rows = {day: window.rows[day] for day in split.fit}
    made = thinning.plan(spec, rows, split.fit, baseline_days(split.fit))
    keep = thinning.keep_masks(made)
    mask = np.asarray(fit_mask & positional_keep(window, keep), dtype=np.bool_)
    scale = None if spec.mode != thinning.UNIFORM else row_scales(window, made, keep)
    return TrainRows(mask, keep, scale, made)


def positional_keep(window: Window, keep: Mapping[date, Bools]) -> Bools:
    """日ごとの真偽を、**サンプルの行の並び**（窓の日の順）につなぐ。薄めない日は全部 True。"""
    pieces = [keep.get(day, np.ones(window.rows[day], dtype=np.bool_)) for day in window.days]
    return np.asarray(np.concatenate(pieces), dtype=np.bool_)


def row_scales(window: Window, made: thinning.ThinPlan, keep: Mapping[date, Bools]) -> Float64:
    """残した行ごとの重みの倍率（`u`）。**並びは学習の行（窓の日の順）。**"""
    planned = {one.day: one for one in made.days}
    pieces = [
        np.full(
            int(keep[day].sum()) if day in keep else window.rows[day], planned[day].weight_scale
        )
        for day in window.days
        if day in planned
    ]
    return np.asarray(np.concatenate(pieces), dtype=np.float64)


def recency_scales(
    window: Window, fit_days: Sequence[date], keep: Mapping[date, Bools], half_life_days: float
) -> Float64:
    """新しさの重み（段 G の G2。`docs/261219_PLAN_memory.md` §17.2）。**並びは学習の行。**

    学習の最終日から a 日前の日の行に min(1, 2^(−(a − 7) / h)) を掛ける。最後の 7 日は 1 で、
    そこから半減期 h で減る（段 2 の `e` と同じ形。`thinning.recent_rate`）。行は減らさない。
    """
    last = max(fit_days)
    chosen = frozenset(fit_days)
    pieces = [
        np.full(
            int(keep[day].sum()) if day in keep else window.rows[day],
            thinning.recent_rate((last - day).days, 1.0, half_life_days),
        )
        for day in window.days
        if day in chosen
    ]
    return np.asarray(np.concatenate(pieces), dtype=np.float64)


def dataset_for(
    built: matrix.Matrix, samples: Samples, rows: TrainRows, target: Target
) -> lgb.Dataset:
    """学習の `Dataset`。**候補の間でも、2 つのターゲットの間でも使い回す**（L1）。

    重みは §6.2 の逆抽出確率（`samples.weight`）。**使い回しても作り直しても同じ森が出る**
    （2026-09-27 に 3 組の本数と学習率で確かめた：モデルの文字列が完全に一致）。候補ごとに
    作り直すと、28 日ぶんのビン分けを候補の数だけ払う。

    **ターゲットで違うのはラベルだけ**なので、ラベルを付け替えて使い回す（`_grow_target`。
    `docs/261219_PLAN_memory.md` §6.1 の L1）。ビン分けはラベルに依らず、単調制約は当てはめの
    パラメータなので、別々に作ったときとモデルの文字列が同じになる（`tests/test_fit_dataset.py`）。

    **行列は作った後に捨てる**（`free_raw_data=True`）。最初の当てはめでビン分けが済むと、
    LightGBM は行列への参照を手放す。呼ぶ側が行列を持ち続けなければ（`fit_candidates`）、
    学習の行列（1 行 274 B）が当てはめの最中に残らない。

    **`u` で薄めた行は重みを n/k 倍する**（`models/thinning.py`）。新しさの重み（G2）も同じ所で
    掛ける（`recency_scales`）。どちらも無ければ、いまの作りと同じ値を渡す。
    """
    weight = samples.weight[rows.mask].astype(np.float64)
    return lgb.Dataset(
        built.values,
        label=labels_for(samples, rows, target),
        weight=weight if rows.scale is None else weight * rows.scale,
        feature_name=list(built.columns),
        categorical_feature=list(matrix.categorical_indices(built.columns)),
        free_raw_data=True,
    )


def labels_for(samples: Samples, rows: TrainRows, target: Target) -> Float64:
    """1 ターゲットの答え（学習の行だけ）。**行はターゲットで変わらない**（マスクは 1 つ）。"""
    return np.asarray(samples.y(target)[rows.mask], dtype=np.float64)


def params_for(
    candidate: Candidate,
    target: Target,
    tuning: Tuning = DEFAULT_TUNING,
    columns: Sequence[str] = matrix.MODEL_COLUMNS,
) -> dict[str, object]:
    """候補とターゲットのパラメータ。**単調制約**は当てる側の台数に対して非減少（§7.2）。

    `tuning` は測るだけの回の差（種・列ごとの作り・足した列の制約）。既定なら `PARAMS` のまま。
    `columns` は行列の列の並び（版で足す列の制約の位置が決まる。`matrix.monotone_constraints`）。
    **足した列の制約は版で解いてから渡す**（`Tuning.resolved`）。解いていないまま足した列が
    行列に在れば止める（`UnresolvedMonotoneError`）——黙って付けも外しもしない。
    """
    added = added_monotone_of(tuning, columns)
    constraints = matrix.monotone_constraints(target.name, columns, added=added)
    return {
        **PARAMS,
        **tuning.overrides(),
        "learning_rate": candidate.learning_rate,
        "monotone_constraints": list(constraints),
    }


class UnresolvedMonotoneError(ValueError):
    """足した列が行列に在るのに、その単調制約を版で解いていない。**当てはめない。**"""


def added_monotone_of(tuning: Tuning, columns: Sequence[str]) -> bool:
    """足した列の単調制約を入れるか。**足した列が無い行列では、どちらでも同じ**（False）。"""
    if tuning.added_monotone is not None:
        return tuning.added_monotone
    if any(name in columns for name in matrix.ADDED_MONOTONE_COLUMNS.values()):
        raise UnresolvedMonotoneError("足した列の単調制約を版で解いてから当てはめます")
    return False


def train_one(
    dataset: lgb.Dataset,
    target: Target,
    candidate: Candidate,
    tuning: Tuning = DEFAULT_TUNING,
    columns: Sequence[str] = matrix.MODEL_COLUMNS,
) -> lgb.Booster:
    """1 ターゲット × 1 候補を当てはめる。**本数は固定**（早期終了を使わない理由は冒頭）。"""
    params = params_for(candidate, target, tuning, columns)
    return lgb.train(params, dataset, num_boost_round=candidate.trees)


@dataclass(frozen=True)
class Checked:
    """照合の結果。**モデルカードと `model_versions.metrics` に残す。**"""

    n_rows: int
    max_gap: float


@dataclass(frozen=True)
class Grown:
    """1 ターゲット × 1 候補の森。**木（`Booster`）は捨て、要るものだけ持って帰る。**"""

    flat: forest.Forest
    check: Checked
    importance: tuple[Importance, ...]


def grow(
    dataset: lgb.Dataset,
    target: Target,
    candidate: Candidate,
    blocks: Sequence[Features],
    tuning: Tuning = DEFAULT_TUNING,
    columns: Sequence[str] = matrix.MODEL_COLUMNS,
) -> Grown:
    """育てて平たくし、**`Booster.predict` と照合してから**返す。重要度も木を捨てる前に取る。"""
    booster = train_one(dataset, target, candidate, tuning, columns)
    flat, check = flatten_and_verify(booster, f"{candidate.name} / {target.name}", blocks)
    gains = np.asarray(booster.feature_importance(importance_type="gain"), dtype=np.float64)
    return Grown(flat, check, candidates.top_importance(booster.feature_name(), gains))


def fit_candidates(
    window: Window,
    samples: Samples,
    split: DaySplit,
    wanted: Sequence[Candidate],
    blocks: Sequence[Features],
    rows: TrainRows | None = None,
    tuning: Tuning = DEFAULT_TUNING,
    added: Added | None = None,
) -> dict[str, dict[Candidate, Grown]]:
    """ターゲット → 候補 → 森。**学習の行列も `Dataset` も 1 度だけ作る**（§12 の 168・L1）。

    ターゲットで違うのはラベルだけで、候補で違うのは本数と学習率だけである。`Dataset` は
    1 つ作り、ターゲットごとにラベルを付け替えて使い回す（`dataset_for`）。

    **行列は `Dataset` にだけ持たせる。** ここで名前を付けて持つと、ビン分けが済んだ後も
    行列が残る（L1 で削りたい 1 行 274 B）。

    `rows` は学習の行（薄めたときは残す行。`train_rows`）。無ければ学習の日の行ぜんぶ。
    `added` は版で足す族（v5）。学習の行にも、検証の行と同じ作り方で付く（`matrix_of`）。
    """
    chosen = rows if rows is not None else TrainRows(mask_of(samples, split.fit))
    columns = matrix.columns_with(() if added is None else added.families)
    dataset = dataset_for(
        matrix_of(window, split.fit, chosen.keep, added), samples, chosen, TARGETS[0]
    )
    memory_trace.mark("fit_matrix")
    return {
        target.name: _grow_target(dataset, samples, chosen, target, wanted, blocks, tuning, columns)
        for target in TARGETS
    }


def _grow_target(
    dataset: lgb.Dataset,
    samples: Samples,
    rows: TrainRows,
    target: Target,
    wanted: Sequence[Candidate],
    blocks: Sequence[Features],
    tuning: Tuning,
    columns: Sequence[str] = matrix.MODEL_COLUMNS,
) -> dict[Candidate, Grown]:
    """1 ターゲットの候補を育てる。**ラベルを付け替えてから**（最初のターゲットでは同じ値）。"""
    dataset.set_label(labels_for(samples, rows, target))
    grown: dict[Candidate, Grown] = {}
    for one in wanted:
        grown[one] = grow(dataset, target, one, blocks, tuning, columns)
        memory_trace.mark(f"grown:{target.name}:{one.spec}")
    return grown


# ── 平たくして照合する ────────────────────────────────────────
def flatten_and_verify(
    booster: lgb.Booster, name: str, blocks: Sequence[Features]
) -> tuple[forest.Forest, Checked]:
    """木を平たくし、**`Booster.predict` と同じ値が出ることを確かめてから**返す。"""
    built = forest.flatten(booster.dump_model())
    return built, refuse_if_different(booster, built, name, blocks)


def refuse_if_different(
    booster: lgb.Booster, built: forest.Forest, name: str, blocks: Sequence[Features]
) -> Checked:
    """**1 行でも違えば止める。** 「同じはず」を宣言で済ませない（W4-19）。

    ここを通らなかった森は成果物にならないので、**配信側と学習側がずれた状態の
    成果物は生まれ得ない**。差は必ず残す（0 でも記録する）。

    **ブロックのまま受け取って 1 つずつ照合する。** つなげてから渡すと
    `np.vstack` が**検証行ぶんの写し**を作る——28 日ぶんの当てはめでは、それだけで
    0.55 GB が増える（W5 プラン §12 の 168）。**見ている行は同じ**で、
    最大の差はブロックごとの最大の最大である。
    """
    gap = 0.0
    counted = 0
    for values in blocks:
        theirs = np.asarray(booster.predict(values), dtype=np.float64)
        ours = forest.probability(built, values)
        gap = max(gap, float(np.abs(theirs - ours).max()))
        counted += len(values)
    print(f"{name}: {counted:,} 行で照合、最大の差 {gap:.3e}", file=sys.stderr)
    if gap > MAX_DISAGREEMENT:
        raise ForestMismatchError(
            f"{name}: 平たくした森が Booster.predict と最大 {gap:.3e} 違います"
            f"（許容 {MAX_DISAGREEMENT:.0e}）。成果物は書きません"
        )
    return Checked(n_rows=counted, max_gap=gap)


def verification_blocks(values: Features) -> tuple[Features, ...]:
    """照合に使う行。**実データに、実データが踏まない枝を足す。**

    検証日の行だけでは「未知のカテゴリ」「全部欠損」「ちょうど 0」に当たる枝を
    一度も通らないことがある。**配信で最初に踏むのがその枝**では困るので、
    ここで作って足す。

    ~~1 つにつなげて返す~~ → **並びのまま返す**（2026-09-19）。つなげると実データぶんの
    写しができ、**削りたいものをそこで作ってしまう**（§12 の 168）。
    """
    sample = values[:STRESS_ROWS]
    return (values, _all_missing(sample), _all_zero(sample), _unseen(sample))


def _all_missing(sample: Features) -> Features:
    """全列が欠損。**`default_left` の枝**をすべて通す。"""
    return np.full_like(sample, np.nan)


def _all_zero(sample: Features) -> Features:
    """全列が 0。**`missing_type = Zero` の枝**を通す。"""
    return np.zeros_like(sample)


def _unseen(sample: Features) -> Features:
    """カテゴリ列だけ知らない値に差し替える。**ビット集合の外**へ落とす。"""
    changed = sample.copy()
    changed[:, list(matrix.categorical_indices())] = UNSEEN_CATEGORY
    return changed


def predict_on(forests: Mapping[str, forest.Forest], built: matrix.Matrix) -> dict[str, Float64]:
    """検証期間の行に予測を付ける。**行の並びは `samples.take(mask)` と同じ。**

    **配る側と同じ経路**（`models/forest.py`）で出す。`Booster.predict` の値ではない
    ので、表に載る数字は**実際に配信で出る数字**である。
    """
    return {name: lightgbm_artifact.predict(one, built) for name, one in forests.items()}


# ── ⑦ 1 行 1 木の秒 ──────────────────────────────────────────
def row_tree_seconds(
    forests: Mapping[str, forest.Forest], values: Features, evaluated: Samples
) -> dict[str, float]:
    """**当てはめた機械で** 1 行 1 木を歩く秒（系統ごと）。検証の行が無い系統は出さない。

    2 ターゲットの森をまとめて歩いた最小を、行 × 木（2 ターゲットの和）で割る。
    """
    trees = sum(len(one) for one in forests.values())
    picked = {
        name: np.flatnonzero(evaluated.system == index)[:TIMING_ROWS]
        for index, name in enumerate(evaluated.systems)
    }
    return {
        name: _fastest(forests, values[rows]) / (rows.size * trees)
        for name, rows in picked.items()
        if rows.size > 0 and trees > 0
    }


def _fastest(forests: Mapping[str, forest.Forest], block: Features) -> float:
    return min(_walk_seconds(forests, block) for _ in range(TIMING_REPEATS))


def _walk_seconds(forests: Mapping[str, forest.Forest], block: Features) -> float:
    started = time.perf_counter()
    for one in forests.values():
        forest.probability(one, block)
    return time.perf_counter() - started


# ── まとめる ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Profiles:
    """版で足す列の指定：**候補の版**と、その源の日次の表を取る口（`jobs/profile_days.py`）。"""

    feature_set: feature_sets.FeatureSet
    read_daily: profile_days.ReadDaily


@dataclass(frozen=True)
class ComparedForest:
    """比べる森（W12-06）。**森が見る列の並び**も持つ——版が違えば、同じ行列から選ぶ列が違う。

    **成果物のバイト列の SHA-256** も持つ（`--score-only` が門の表を作り直すとき、表に焼き付ける）。
    """

    forests: Mapping[str, forest.Forest]
    feature_set: feature_sets.FeatureSet
    model_version: str = ""
    artifact_sha256: str = ""


@dataclass(frozen=True)
class CandidateFit:
    """1 つの候補の当てはめ。**森・照合・素性を一緒に運ぶ。**"""

    candidate: Candidate
    forests: Mapping[str, forest.Forest]
    checks: Mapping[str, Checked]
    facts: ForestFacts


def assemble(
    candidate: Candidate,
    grown: Mapping[str, Mapping[Candidate, Grown]],
    values: Features,
    evaluated: Samples,
) -> CandidateFit:
    """ターゲット → 候補 → 森 から、1 つの候補ぶんを取り出して素性を足す。"""
    mine = {name: by_candidate[candidate] for name, by_candidate in grown.items()}
    forests = {name: one.flat for name, one in mine.items()}
    facts = ForestFacts(
        trees={name: len(one) for name, one in forests.items()},
        nodes={name: one.n_nodes for name, one in forests.items()},
        depth={name: one.max_depth for name, one in forests.items()},
        row_tree_seconds=row_tree_seconds(forests, values, evaluated),
        importance={name: one.importance for name, one in mine.items()},
    )
    return CandidateFit(candidate, forests, {name: one.check for name, one in mine.items()}, facts)


@dataclass(frozen=True)
class Validation:
    """検証の行（`samples.take(evaluate)`）と、その行の雨（森が見た `precip_mm_target`）。"""

    evaluated: Samples
    precip_mm: Float64


@dataclass(frozen=True)
class Fitted:
    """当てはめの結果ひとそろい。**一緒に旅するものを 1 つにまとめる。**

    指標（`outcome`・`summaries`）・森の照合（`fits`）・入力の素性（`weather`・`data`）は、
    **登録簿にもモデルカードにも評価の表にも**入る。別々の引数で配ると、足したときに
    片方だけに入る——`inference_log` で実際にそうなった（W4 プラン §8.5.8）。
    """

    #: 候補 → 当てはめ。**並びは `--candidates` に書いた順**
    fits: Mapping[Candidate, CandidateFit]
    outcome: harness.Outcome
    summaries: tuple[Summary, ...]
    #: 読んだ日ごとの天気の被覆（**パージ日も含む**。役割は `outcome.split` が持つ）
    weather: Mapping[date, coverage.Coverage]
    #: 読んだ日ごとのバイト列の素性（W6-17。**パージ日も含む**）
    data: Mapping[date, Fingerprint]
    #: 雨と到着の時間帯の切り口（報告書の §13。W12-06）
    rain: tuple[rain_bands.Cell, ...] = ()
    #: 同じ検証の行で測った、置いてある森の列の名前（`--compare-forests`。W12-06）
    compared: tuple[str, ...] = ()
    #: 窓より古い、学習に足した日（`--extra-days`。D-49）。**指定から決まる**ので `make` が載せる
    #: （当てはめは日を区別しない。登録簿・カード・報告書に、どの日を足したかを残すためにある）
    extra_days: tuple[date, ...] = ()
    #: 森の作りの差（学習の窓の調べ。**測るだけの回だけ**）
    tuning: Tuning = DEFAULT_TUNING
    #: 薄め方の日ごとの表（`--thin`。薄めなければ `None`）
    thin_plan: thinning.ThinPlan | None = None
    #: 検証の行と、その行の雨（`--predictions` が書く）
    validation: Validation | None = None
    #: 候補の森の特徴量の版（成果物・登録簿・報告書・予測の表に残す）
    feature_set: feature_sets.FeatureSet = feature_sets.V4

    def summary_of(self, candidate: Candidate) -> Summary:
        return next(one for one in self.summaries if one.candidate == candidate)


def fit_and_score(
    window: Window,
    samples: Samples,
    split: DaySplit,
    climate_source: climatology.Source,
    wanted: Sequence[Candidate],
    compared: Mapping[str, ComparedForest] | None = None,
    tuning: Tuning = DEFAULT_TUNING,
    profiles: Profiles | None = None,
) -> Fitted:
    """候補を当てはめて平たくし、**B3 と同じ検証行の上で**測り、候補ごとに門を当てる。

    `climate_source` は **B2 の作り方**で、**既定値を置かない**（W5 プラン §12 の 166）。
    門の相手の B3 は学習窓の最後の 7 暦日で当てはめる（W6-10、契約 36。`baseline_days`）。

    `compared` は**置いてある森**（列の名前 → ターゲット → 森。W12-06）。同じ行で予測を作り、
    表の列に足す。**門を当てるのは候補だけ**（`candidates.summarize` は候補を名指しで測る）。

    `tuning` は測るだけの回の差（学習の窓の調べ）。**薄めても B0〜B3 と検証の行は変わらない**
    ——薄めるのは LightGBM に渡す学習の行だけで、`samples` はそのまま `harness` に渡る。

    `profiles` は**版で足す列**の指定（候補の版と、日次の表を取る口。v5。D-54）。検証の行列は、
    候補と比べる森が見る族をすべて付けて 1 度だけ作り、森ごとに列を選ぶ（`matrix.select`）。
    """
    chosen_set = feature_sets.V4 if profiles is None else profiles.feature_set
    others_in = compared or {}
    built = matrix_of(window, split.evaluate, added=_added(profiles, others_in.values()))
    memory_trace.mark("validation_matrix")
    mine = matrix.select(built, matrix.columns_for(chosen_set.name))
    rows = train_rows(window, samples, split, tuning.thin, tuning.recency_half_life_days)
    blocks = verification_blocks(mine.values)
    resolved = tuning.resolved(chosen_set)
    grown = fit_candidates(
        window, samples, split, wanted, blocks, rows, resolved, _added(profiles, ())
    )
    memory_trace.mark("fitted")
    evaluated = samples.take(mask_of(samples, split.evaluate))
    fits = {one: assemble(one, grown, mine.values, evaluated) for one in wanted}
    extra = {one.name: predict_on(fit.forests, mine) for one, fit in fits.items()}
    others = {
        name: predict_on(
            one.forests, matrix.select(built, matrix.columns_for(one.feature_set.name))
        )
        for name, one in others_in.items()
    }
    outcome = _with_trained_rows(
        harness.run(
            samples,
            split,
            {**extra, **others},
            climate=climate_source,
            baseline_days=baseline_days(split.fit),
        ),
        rows,
    )
    memory_trace.mark("scored")
    summaries = tuple(
        candidates.summarize(one, outcome, evaluated, split.evaluate) for one in wanted
    )
    precip = rain_of(built)
    return Fitted(
        fits,
        outcome,
        summaries,
        window.weather,
        fingerprints(window),
        rain=rain_cells(evaluated, precip, outcome),
        compared=tuple(others),
        tuning=tuning,
        thin_plan=rows.plan,
        validation=Validation(evaluated, precip),
        feature_set=chosen_set,
    )


def _added(profiles: Profiles | None, compared: Iterable[ComparedForest]) -> Added | None:
    """行列に足す族：**候補の版と、比べる森の版の族を合わせたもの**（無ければ足さない）。

    比べる森が v5 なら、候補が v4 でも日次の表が要る——その口が無ければ止める。
    """
    own = () if profiles is None else (profiles.feature_set,)
    families = feature_sets.families_of([*own, *(one.feature_set for one in compared)])
    if not families:
        return None
    if profiles is None:
        raise CompareForestError(
            "比べる森が版で足す列を見ます（v5）。日次の表を取る口を渡してください"
        )
    return Added(families=families, read_daily=profiles.read_daily)


def _with_trained_rows(outcome: harness.Outcome, rows: TrainRows) -> harness.Outcome:
    """**薄めたときは、学習の行の数を LightGBM に渡した行の数にする**（報告書の「学習」）。"""
    return outcome if rows.plan is None else replace(outcome, n_fit=rows.count)


def rain_of(built: matrix.Matrix) -> Float64:
    """検証の行の雨。**行列の `precip_mm_target`**——森が見たのと同じ値（W12-06）。"""
    return np.asarray(built.values[:, built.columns.index(RAIN_COLUMN)], dtype=np.float64)


def rain_cells(
    evaluated: Samples, precip: Float64, outcome: harness.Outcome
) -> tuple[rain_bands.Cell, ...]:
    """§13 の切り口（W12-06）。**雨は行列の `precip_mm_target`**——森が見たのと同じ値で切る。"""
    labels = {one.target.name: evaluated.y(one.target) for one in outcome.fits}
    probability = {one.target.name: one.probability for one in outcome.fits}
    return rain_bands.cells(evaluated, precip, labels, probability)


# ── 選んだ候補を書き出せる形にする ─────────────────────────────
@dataclass(frozen=True)
class Chosen:
    """置く候補の書き出すものひとそろい。**成果物と門の表は組**（表が森の SHA-256 を持つ）。"""

    candidate: Candidate
    artifact: lightgbm_artifact.LightGbmArtifact
    body: bytes
    gates: gate_tables.GateTable
    gates_body: bytes


def choose(fitted: Fitted, candidate: Candidate, version: str) -> Chosen:
    """選んだ候補の成果物と門の表。**表は、この森のバイト列の SHA-256 を焼き付ける。**"""
    split = fitted.outcome.split
    artifact = build_artifact(
        fitted.fits[candidate], split.fit, version, fitted.tuning, fitted.feature_set
    )
    body = lightgbm_artifact.to_bytes(artifact)
    table = gate_tables.from_judged(
        fitted.summary_of(candidate).judged,
        version,
        hashlib.sha256(body).hexdigest(),
        [day.isoformat() for day in split.evaluate],
    )
    return Chosen(candidate, artifact, body, table, gate_tables.to_bytes(table))


def build_artifact(
    fit: CandidateFit,
    days: Sequence[date],
    version: str,
    tuning: Tuning = DEFAULT_TUNING,
    chosen_set: feature_sets.FeatureSet = feature_sets.V4,
) -> lightgbm_artifact.LightGbmArtifact:
    """成果物。**パラメータは当てはめに渡したもの**（測るだけの回の種・列ごとの作りも入る）。

    列の並びは**特徴量の版で決まる**（`matrix.columns_for`。v5 なら v4 の後ろに 14 列）。
    **足した列の単調制約も残す**（FL の族のある版だけ。版で解いた値）——単調制約はターゲット
    ごとに `params_for` が組むので `PARAMS` に無く、残さないと成果物から作りが言えない（E3）。
    """
    one = fit.candidate
    monotone = tuning.monotone_for(chosen_set)
    added = {} if monotone is None else {ADDED_MONOTONE_PARAM: monotone}
    params = {**PARAMS, **tuning.overrides(), **added}
    return lightgbm_artifact.build(
        forests=fit.forests,
        model_version=version,
        feature_set=chosen_set.name,
        created_at=datetime.now(UTC).isoformat(),
        train_days=[day.isoformat() for day in days],
        horizons_min=HORIZONS_MIN,
        params={**params, "learning_rate": one.learning_rate, "num_boost_round": one.trees},
    )


# ── 登録簿に残すもの ──────────────────────────────────────────
def to_metrics(fitted: Fitted, chosen: Chosen) -> dict[str, object]:
    """`model_versions.metrics` に入れる要約（v1）。**門・配る形・校正・意思決定・素性。**

    **照合の結果も残す**（W4-19）。配信は木を numpy で歩くので、「その森が
    `Booster.predict` と同じ値を出すことを何行で確かめたか」は登録簿に残すべき事実である。
    **気候値の作り方・天気の被覆・データの SHA-256 も残す**——`feature_set` は列が在る
    ことしか語らない（W5 プラン §12 の 166、W4 プラン §8.5.3、W6-17）。
    """
    summary = fitted.summary_of(chosen.candidate)
    return {
        **_basics(fitted, chosen.candidate),
        "gates": _to_gate_rows(summary, chosen),
        "served": _to_served_rows(summary.judged),
        "ece": _to_ece_rows(summary.ece),
        "decision": _to_decision_rows(summary.decisions),
        "forest_check": _to_check_rows(fitted.fits[chosen.candidate].checks),
        "weather": _to_weather_rows(fitted),
        "data": _to_data_rows(fitted),
    }


def _basics(fitted: Fitted, candidate: Candidate) -> dict[str, object]:
    outcome = fitted.outcome
    return {
        "split": outcome.split.describe(),
        # **足した日は別に持つ**（D-49）。`train_days` だけでは、窓の欠けと足した日を見分けられない
        "extra_days": [day.isoformat() for day in fitted.extra_days],
        "n_fit": outcome.n_fit,
        "n_eval": outcome.n_eval,
        "feature_set": fitted.feature_set.name,
        "candidate": {"trees": candidate.trees, "learning_rate": candidate.learning_rate},
        "num_boost_round": candidate.trees,
        "brier_weighted": _to_brier_rows(outcome, candidate.name),
        # **何を相手に測ったかを残す**（W5 プラン §12 の 166、W6-10）
        "climate": outcome.climate,
        "baseline": {
            "days": [day.isoformat() for day in outcome.baseline_days],
            "n_fit": outcome.n_baseline_fit,
        },
    }


def _to_brier_rows(outcome: harness.Outcome, model: str) -> dict[str, object]:
    """system × ターゲットの重み付き Brier を、**B3 と並べて**残す（門を当てる前の単体）。"""
    return {
        f"{one.slice.system}/{one.slice.target}": {
            "n": one.n,
            "b3": round(one.weighted[gates.REFERENCE].brier, 6),
            "lgbm": round(one.weighted[model].brier, 6),
        }
        for one in outcome.overall
    }


def _to_gate_rows(summary: Summary, chosen: Chosen) -> dict[str, object]:
    """門の表の場所と要約。**表の SHA-256 と、組になる森の SHA-256 も残す。**"""
    judged = summary.judged
    return {
        "path": gate_tables.gates_path(chosen.gates.model_version),
        "sha256": hashlib.sha256(chosen.gates_body).hexdigest(),
        "artifact_sha256": chosen.gates.artifact_sha256,
        "rule": dict(chosen.gates.rule),
        "cells": _counts(judged, gates.CELL_GATE),
        "horizons": _counts(judged, gates.HORIZON_GATE),
        "exceptions": len(judged.exceptions()),
    }


def _counts(judged: gates.Judged, unit: str) -> dict[str, int]:
    scored = judged.cells if unit == gates.CELL_GATE else judged.horizons
    return {
        "passed": len(judged.passing(unit)),
        "judgeable": len(judged.judgeable(unit)),
        "total": len(scored),
    }


def _to_served_rows(judged: gates.Judged) -> dict[str, object]:
    """配る形の改善と森を歩く割合。**検証日ぜんぶ**と**1 日目で選び残りで測る**を並べる。"""
    return {
        "whole": {unit: _served_json(one) for unit, one in judged.served.items()},
        "holdout": {unit: _served_json(one) for unit, one in judged.holdout.items()},
    }


def _served_json(one: gates.Served) -> dict[str, float]:
    return {"improvement": round(one.improvement, 6), "forest_share": round(one.forest_share, 6)}


def _to_ece_rows(ece: EceSummary) -> dict[str, object]:
    return {
        "max_allowed": candidates.MAX_ECE,
        "passes": ece.passes,
        "horizon_max": round(ece.horizon, 6),
        "horizon_where": ece.horizon_where,
        "bucket": {label: round(value, 6) for label, value in ece.bucket.items()},
        "dow_type_max": round(ece.dow_type, 6),
        "dow_type_where": ece.dow_type_where,
    }


def _to_decision_rows(decisions: Sequence[candidates.GroupDecision]) -> dict[str, object]:
    """意思決定の指標（W6-16）。**いまの B3 と、配る単位の門で配る形**を並べる。"""
    return {
        f"{one.system}/{one.target}": {
            "b3": _decision_json(one.reference),
            "served": _decision_json(one.served),
        }
        for one in decisions
    }


def _decision_json(one: metrics.Decision) -> dict[str, object]:
    return {
        "threshold": metrics.PROMISE_MIN,
        "precision": _rounded(one.precision),
        "coverage": round(one.coverage, 6),
        "bands": [
            {
                "name": band.name,
                "low": band.low,
                "share": round(band.share, 6),
                "realized": _rounded(band.realized),
            }
            for band in one.bands
        ],
    }


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def _to_check_rows(checks: Mapping[str, Checked]) -> dict[str, object]:
    """照合の結果を JSON にする。**許容も一緒に残す**（後から読む人が判断できるように）。"""
    return {
        "tolerance": MAX_DISAGREEMENT,
        "targets": {
            name: {"n_rows": one.n_rows, "max_gap": one.max_gap} for name, one in checks.items()
        },
    }


def _to_weather_rows(fitted: Fitted) -> dict[str, object]:
    """天気の被覆を JSON にする。**許容も一緒に残す**（`_to_check_rows` と同じ作法）。

    **「明示して通したか」という別の印は持たない。** `spread_pp` が `max_spread_pp`
    を超えていれば、それが「通した」ということである。**印を別に持つと、印だけ
    書き換えられる**（値そのものが証拠であるほうがよい）。
    """
    used = coverage.restrict(fitted.weather, fitted.outcome.split.used())
    return {
        "max_spread_pp": coverage.MAX_SPREAD_PP,
        "spread_pp": round(coverage.spread_pp(used.values()), 4),
        "by_day": {day.isoformat(): one.as_dict() for day, one in sorted(fitted.weather.items())},
    }


def _to_data_rows(fitted: Fitted) -> dict[str, object]:
    """読んだ日ごとのバイト列の SHA-256 と行数（W6-17）。**パージ日も含む**（読んだものぜんぶ）。"""
    return {
        "by_day": {
            day.isoformat(): {"rows": one.rows, "sha256": one.sha256}
            for day, one in sorted(fitted.data.items())
        }
    }


def to_registration(fitted: Fitted, chosen: Chosen, card_path: str | None) -> dict[str, object]:
    """`register_model_version` に渡す形。**`candidate` としてしか登録できない。**"""
    artifact = chosen.artifact
    return {
        "model_version": artifact.model_version,
        "kind": LIGHTGBM_KIND,
        "status": "candidate",
        "feature_set": artifact.feature_set,
        "artifact_path": lightgbm_artifact.artifact_path(artifact.model_version),
        "train_days": list(artifact.train_days),
        "metrics": to_metrics(fitted, chosen),
        "card_path": card_reference(card_path),
        "note": registration_note(fitted, chosen),
    }


def registration_note(fitted: Fitted, chosen: Chosen) -> str:
    """登録簿の `note`。**足した日があれば、ここにも書く**（一覧で離れた日に気づける。D-49）。"""
    note = f"W6 の PR F。候補 {chosen.candidate.spec}。単体では配らない（契約 33）"
    if not fitted.extra_days:
        return note
    return f"{note}。窓より古い日を足した：{runs_text(fitted.extra_days)}（D-49）"


# ── 実行 ──────────────────────────────────────────────────────
def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LightGBM v1 の候補を当てはめる（W6 の PR F）")
    _add_window(parser)
    _add_candidates(parser)
    _add_outputs(parser)
    _add_escapes(parser)
    _add_scoring(parser)
    _add_study(parser)
    return parser.parse_args(argv)


def _add_window(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--from", dest="start", default=None, help="窓の最初の日（JST。含む）")
    parser.add_argument("--to", dest="end", required=True, help="窓の最後の日（JST。検証の最後）")
    parser.add_argument(
        "--train-days",
        type=int,
        default=None,
        help="学習の日数（--to から逆に数える。--from とはどちらか一方。W6-14 は 28）",
    )
    parser.add_argument("--eval-days", type=int, default=1, help="検証に使う日数（W6-14 は 2）")
    parser.add_argument("--purge-days", type=int, default=1, help="学習と検証の間に空ける日数")
    parser.add_argument(
        "--extra-days",
        default=None,
        help="窓より古い、学習に足す日（YYYY-MM-DD をカンマで並べる。測るだけの回だけ。W12-06）",
    )
    parser.add_argument("--local", default=None, help="Storage の代わりに読む場所")
    parser.add_argument(
        "--feature-set",
        default=feature_sets.V4.name,
        choices=tuple(feature_sets.FEATURE_SETS),
        help="特徴量の版（v5 は日次の表から列を足す。置けるのは v4 と v5。開発プランの D-54）",
    )


def _add_candidates(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--candidates",
        default=DEFAULT_CANDIDATES,
        help="本数:学習率 をカンマで並べる（例 50:0.15,100:0.15,300:0.05。契約 37）",
    )
    parser.add_argument(
        "--choose", default=None, help="置く候補（本数:学習率）。候補が 2 つ以上なら置くのに要る"
    )
    parser.add_argument("--label", default=None, help="版の名前に挟む印（予行演習は rehearsal）")
    parser.add_argument(
        "--compare-forests",
        default=None,
        help="同じ検証の行で測る、置いてある森の版（カンマで並べる。測るだけの回だけ。W12-06）",
    )


def _add_outputs(parser: argparse.ArgumentParser) -> None:
    hint = "（{version} は版の名前に置き換わる）"
    parser.add_argument("--out", default=None, help=f"成果物の書き出し先{hint}")
    parser.add_argument("--gates", default=None, help=f"門の表の書き出し先{hint}")
    parser.add_argument("--report", default=None, help=f"報告書（Markdown）の出力先{hint}")
    parser.add_argument("--card", default=None, help=f"モデルカードの出力先{hint}")
    parser.add_argument(
        "--registration",
        default=None,
        help=f"登録の本文の封筒（Colab の置く回。手元の register_forest が照らして登録する）{hint}",
    )
    parser.add_argument("--upload", action="store_true", help=registry.UPLOAD_HELP)
    parser.add_argument(
        "--register",
        action="store_true",
        help="model_versions に candidate で登録する（--upload と --card が要る。昇格はしない）",
    )


def _add_escapes(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--no-profile",
        action="store_true",
        help="気候値を学習サンプルの行から作る（**2026-09-19 より前の記録と比べるとき**だけ）",
    )
    parser.add_argument(
        "--allow-mixed-weather",
        action="store_true",
        help="天気の被覆が日で違っても当てはめる（**登録簿に残る**。W4 プラン §8.5.3）",
    )


def _add_scoring(parser: argparse.ArgumentParser) -> None:
    """当てはめずに測り直す回（E3。`forest_scores`）。"""
    parser.add_argument(
        "--score-only",
        action="store_true",
        help="当てはめない。--compare-forests の森と B0〜B3 を検証の行で測り、検証日が同じ森は"
        "登録簿の Brier・門の表と照らす（違えば終了コード 1。E3）",
    )
    parser.add_argument(
        "--verify",
        default=None,
        help="--score-only で、登録簿と照らせなければ終了コード 1 にする森の版"
        "（--compare-forests の 1 つ。検証日の取り違えで、照らさずに通らないように）",
    )


def _add_study(parser: argparse.ArgumentParser) -> None:
    """学習の窓の調べ（`docs/261219_PLAN_memory.md` §5.3）。**森を変える旗は測るだけの回だけ。**"""
    only = "（測るだけの回だけ。--upload・--register と一緒に使わない）"
    parser.add_argument("--seed", type=int, default=None, help=f"乱数の種を変える{only}")
    parser.add_argument(
        "--col-wise", action="store_true", help=f"force_col_wise で作る（L6 の A/B）{only}"
    )
    parser.add_argument(
        "--thin",
        default=None,
        help=f"学習の行を予算まで薄める。u:予算 か e:予算[:半減期] {only}",
    )
    parser.add_argument(
        "--thin-keep",
        default=None,
        help="薄めない日（YYYY-MM-DD をカンマで並べる。学習の最後の 7 日は言わなくても守る）",
    )
    _add_monotone(parser, only)
    parser.add_argument(
        "--recency-half-life",
        type=float,
        default=None,
        help=f"学習の行の重みに新しさの重み min(1, 2^(−(a−7)/h)) を掛ける（日。段 G の G2）{only}",
    )
    parser.add_argument(
        "--num-leaves", type=int, default=None, help=f"葉の数を変える（段 G の G3）{only}"
    )
    parser.add_argument(
        "--predictions",
        default=None,
        help="検証の行の予測を Parquet に書く（{version} は版の名前に置き換わる。森は変えない）",
    )


def _add_monotone(parser: argparse.ArgumentParser, only: str) -> None:
    """版で足す列の単調制約（**指定しなければ版の既定**。`Tuning.added_monotone`）。"""
    monotone = parser.add_mutually_exclusive_group()
    monotone.add_argument(
        "--added-monotone",
        dest="added_monotone",
        action="store_const",
        const=True,
        default=None,
        help=f"版で足す列（fl_exp_*）に単調制約を付ける（段 F の FLG・段 G を測り直す）{only}",
    )
    monotone.add_argument(
        "--no-added-monotone",
        dest="added_monotone",
        action="store_const",
        const=False,
        help=f"版で足す列（fl_exp_*）の単調制約を外す（段 F の FLG−。v5 の既定と同じ作り）{only}",
    )


def refuse_mixed_weather(
    weather: Mapping[date, coverage.Coverage], split: DaySplit, *, allowed: bool
) -> None:
    """**被覆の違う日が混ざっていたら、当てはめる前に止める。**

    止めるのは当てはめの**前**である（5 分かけてから捨てない）。数えるのは学習日と
    検証日だけで、**パージ日は読むが捨てる**ので入れない（`DaySplit.used`）。

    `--allow-mixed-weather` で通せるが、**通した事実は消えない**：
    `model_versions.metrics.weather` に `spread_pp` と `max_spread_pp` が並ぶ。
    """
    used = coverage.restrict(weather, split.used())
    if not allowed:
        coverage.refuse_if_mixed(used)
        return
    print(f"天気の被覆が違うまま当てはめます: {coverage.describe(used)}", file=sys.stderr)


def prepare(
    window: Window, *, eval_days: int, purge_days: int, allow_mixed_weather: bool
) -> tuple[Samples, DaySplit]:
    """分割を決め、**当てはめの前に天気の門を通す**（PR I）。

    門を `run` の中に直書きしないのは、**呼び出し側が呼ぶのをやめても気づけない**
    からである（PR E′ で 1 度そうなった）。ここを通す限り、検査は本物の経路を見る。

    **開く順も意味を持つ。** 分割 → 門 → サンプルの順にするのは、止めるなら
    行を整数に直す前に止めたいため。**窓は表を持たない**ので、ここで止まるときは
    **表を 1 つも開いていない**。
    """
    split = split_days(window.days, eval_days, purge_days)
    print(f"天気の被覆: {coverage.describe(window.weather)}", file=sys.stderr)
    refuse_mixed_weather(window.weather, split, allowed=allow_mixed_weather)
    samples = samples_of(window)
    memory_trace.mark("samples")
    print(f"{split.describe()} / 全 {len(samples):,} 行", file=sys.stderr)
    return samples, split


@dataclass(frozen=True)
class Made:
    """1 回の当てはめで作ったもの。**選んでいなければ `chosen` は None**（並べるだけ）。"""

    fitted: Fitted
    version: str
    chosen: Chosen | None


def run(argv: Sequence[str] | None = None) -> int:
    try:
        request = request_of(_arguments(argv))
    # **黙って既定に落ちない。** 通らない指定のまま 28 日を回してから捨てない
    except (OptionError, CandidateError) as error:
        print(f"指定が違います: {error}", file=sys.stderr)
        return 2
    memory_trace.mark("start")
    with storage_for(request) as source:
        if request.score_only:
            return run_score_only(source, request)
        made = make(source, request)
        # **登録より先に手元へ書く**——カードの無い版を登録しない（CLAUDE.md §6）
        write_outputs(request.outputs, made, request.local)
        publish(source, request, made)
    memory_trace.mark("done")
    print(_describe(made))
    return 0


def storage_for(request: Request) -> AbstractContextManager[SupabaseIo | None]:
    """**要るときだけ Storage を開く。** `--local` だけの回は秘密を読まない（Colab で走らせる）。"""
    if not request.needs_storage:
        return nullcontext(None)
    return open_storage(read_storage_config())


class StorageRequiredError(RuntimeError):
    """Storage が要るのに開いていない。**`storage_for` と指定の確かめが食い違った印。**"""


def _required(source: SupabaseIo | None, why: str) -> SupabaseIo:
    if source is None:
        raise StorageRequiredError(f"{why}には Storage が要ります")
    return source


def make(source: SupabaseIo | None, request: Request) -> Made:
    """読んで、門を通し、当てはめ、選んだ候補を書き出せる形にする。"""
    # **比べる森を先に読む**——読めない森のために 28 日を当てはめてから止まらない
    compared = load_compared(source, request.compare_forests, request.local)
    window = _load(source, request)
    memory_trace.mark("window")
    samples, split = prepare(
        window,
        eval_days=request.eval_days,
        purge_days=request.purge_days,
        allow_mixed_weather=request.allow_mixed_weather,
    )
    version = model_version_for(split.fit, request.label)
    if request.upload:
        # **置けない名前なら当てはめる前に止める**（W6-19、契約 38）。名前は学習日と印で決まる
        registry.refuse_serving(_required(source, "置く回"), version)
    chosen_climate = _climate(source, request, split, samples)
    memory_trace.mark("climate")
    fitted = replace(
        fit_and_score(
            window,
            samples,
            split,
            chosen_climate,
            request.candidates,
            compared,
            request.tuning,
            Profiles(
                request.feature_set,
                profile_days.daily_reader(None if request.local else source, request.local),
            ),
        ),
        extra_days=request.extra_days,
    )
    picked = None if request.chosen is None else choose(fitted, request.chosen, version)
    return Made(fitted=fitted, version=version, chosen=picked)


# ── 当てはめずに測る（`--score-only`。Actions の照らし。E3）─────────────
@dataclass(frozen=True)
class Scored:
    """**当てはめずに測った**結果：比べる森と B0〜B3 を、同じ検証の行で（`forest_scores`）。"""

    outcome: harness.Outcome
    #: 列の名前 → その森に門を当てた判定（表を作り直し、登録簿の表と照らす）
    judged: Mapping[str, gates.Judged]
    compared: Mapping[str, ComparedForest]
    rain: tuple[rain_bands.Cell, ...]


def score_forests(
    window: Window,
    samples: Samples,
    split: DaySplit,
    climate_source: climatology.Source,
    compared: Mapping[str, ComparedForest],
    read_daily: profile_days.ReadDaily,
) -> Scored:
    """**当てはめる回と同じ関数で**、比べる森と B0〜B3 を測り、森ごとに門を当てる。

    行列（`matrix_of`）・予測（`predict_on`。配る側と同じ経路）・B3（学習の最後の 7 暦日）・
    門（`gates.judge`）は `fit_and_score` と同じなので、**同じ森・同じデータなら同じ数字**になる。
    """
    added = _added(Profiles(feature_sets.V4, read_daily), compared.values())
    built = matrix_of(window, split.evaluate, added=added)
    predicted = {
        name: predict_on(
            one.forests, matrix.select(built, matrix.columns_for(one.feature_set.name))
        )
        for name, one in compared.items()
    }
    outcome = harness.run(
        samples, split, predicted, climate=climate_source, baseline_days=baseline_days(split.fit)
    )
    evaluated = samples.take(mask_of(samples, split.evaluate))
    probability = candidates.probabilities_of(outcome)
    judged = {name: gates.judge(evaluated, probability, name, split.evaluate) for name in compared}
    return Scored(outcome, judged, compared, rain_cells(evaluated, rain_of(built), outcome))


def make_scored(source: SupabaseIo | None, request: Request) -> Scored:
    """読んで測る（**当てはめない**）。読むのは窓だけ——B3 の 7 日・パージ・検証日で足りる。"""
    compared = load_compared(source, request.compare_forests, request.local)
    window = _load(source, request)
    memory_trace.mark("window")
    samples, split = prepare(
        window,
        eval_days=request.eval_days,
        purge_days=request.purge_days,
        allow_mixed_weather=request.allow_mixed_weather,
    )
    climate_source = _climate(source, request, split, samples)
    read = profile_days.daily_reader(None if request.local else source, request.local)
    scored = score_forests(window, samples, split, climate_source, compared, read)
    memory_trace.mark("scored")
    return scored


def compared_tables(scored: Scored) -> list[forest_scores.Compared]:
    """森ごとに**門の判定から表を作り直す**（`choose` と同じ。森の SHA-256 を焼き付ける）。"""
    days = [day.isoformat() for day in scored.outcome.split.evaluate]
    return [
        forest_scores.Compared(
            name,
            one.model_version,
            gate_tables.from_judged(
                scored.judged[name], one.model_version, one.artifact_sha256, days
            ),
        )
        for name, one in scored.compared.items()
    ]


class ReadsRecords(Protocol):
    """測り直しが登録簿から読む口（`metrics` と、置いた門の表）。`SupabaseIo` が満たす。"""

    def model_metrics(self, model_version: str) -> dict[str, object] | None: ...
    def download(self, bucket: str, path: str) -> bytes | None: ...


def recorded_of(source: ReadsRecords, version: str) -> forest_scores.Recorded | None:
    """登録簿の `metrics` と、置いた門の表のバイト列。**登録が無ければ `None`。**"""
    metrics = source.model_metrics(version)
    if metrics is None:
        return None
    body = source.download(registry.MODEL_BUCKET, gate_tables.gates_path(version))
    return forest_scores.Recorded(metrics, body)


def run_score_only(source: SupabaseIo | None, request: Request) -> int:
    """測って報告書を書く。**照らした値が 1 つでも違う・照らすはずの森（`--verify`）を照らせ
    なければ 1**（手元の回は登録簿を読まない）。"""
    return report_scores(source, request, make_scored(source, request))


def report_scores(source: ReadsRecords | None, request: Request, scored: Scored) -> int:
    """登録簿と照らして報告書を書き、終了コードを返す（**登録簿が無い回は照らさない**）。"""
    tables = compared_tables(scored)
    found = (
        {} if source is None else {one.version: recorded_of(source, one.version) for one in tables}
    )
    examined = forest_scores.examine_all(tables, found, scored.outcome, request.verify)
    text = forest_scores.render(scored.outcome, list(scored.compared), examined, scored.rain)
    if request.outputs.report is None:
        print(text)
    _write_text(expand(request.outputs.report, tables[0].version), text, "報告書")
    memory_trace.mark("done")
    print(_score_summary(len(tables), examined))
    return 1 if examined.failed else 0


def _score_summary(forests: int, examined: forest_scores.Examined) -> str:
    """最後の 1 行。**照らすはずの森を照らせなければ、そう書く**（0 件を一致と読ませない）。"""
    counts = f"照らした {len(examined.checks)} 件・食い違い {len(examined.wrong)} 件"
    missed = f"・照らすはずの森 {examined.verify} を照らせなかった" if examined.missed else ""
    return f"測り直した森 {forests}・{counts}{missed}"


def _load(source: SupabaseIo | None, request: Request) -> Window:
    """窓を開く。**表は作らない**——日ごとの中身と素性だけを持つ（`jobs/window.py`）。"""
    opened = read_window(day_reader(None if request.local else source, request.local), request.days)
    refuse_missing_end(opened, request.days)
    refuse_missing_extra(opened, request.extra_days)
    return opened


def refuse_missing_extra(opened: Window, extra: Sequence[date]) -> None:
    """**足す日が読めなければ止める。**

    頼まれた日を黙って落とすと、比べたつもりの作りにならない。
    """
    missing = sorted(set(extra) - set(opened.days))
    if missing:
        listed = "、".join(day.isoformat() for day in missing)
        raise MissingExtraDayError(f"--extra-days の日の学習サンプルがありません: {listed}")


def load_compared(
    source: registry.ReadsModels | None, versions: Sequence[str], local: Path | None = None
) -> dict[str, ComparedForest]:
    """比べる森（列の名前 → 森と版。W12-06）。**無ければ空**。`--local` なら写しから（E3）。"""
    return {
        f"{COMPARED_PREFIX} {version}": compared_forests(source, version, local)
        for version in versions
    }


def compared_forests(
    source: registry.ReadsModels | None, version: str, local: Path | None = None
) -> ComparedForest:
    """**配る側と同じ決まりで読む**：成果物の列と語彙（`from_bytes`。版の列の並びと同じか）・
    知っている版か・**中身の版の名前**を照合する。**読むだけで、何も書かない。**

    Storage の回は登録簿で引き、森であることも確かめる。**`--local` の回は写しの成果物を読む**
    （`models/lightgbm/<版>.json.gz`。Colab に Storage は無い。E3）——登録簿が無いので、中身の版の
    名前が頼んだ版と同じことで、別の森と比べていないことを確かめる。

    **版は候補と違ってよい**（v5 の候補を、いまの v4 の森と同じ行で比べる。D-54）。検証の
    行列は両方の族を付けて作り、森ごとに列を選ぶ（`fit_and_score`）。
    """
    body = _compared_body(source, version, local)
    try:
        artifact = lightgbm_artifact.from_bytes(body)
        chosen = feature_sets.feature_set(artifact.feature_set)
    except (lightgbm_artifact.ArtifactMismatchError, feature_sets.UnknownFeatureSetError) as error:
        raise CompareForestError(f"{version} の成果物を読めません: {error}") from error
    if artifact.model_version != version:
        raise CompareForestError(f"{version} の成果物の中身は {artifact.model_version} です")
    sha = hashlib.sha256(body).hexdigest()
    return ComparedForest(artifact.forests, chosen, artifact.model_version, sha)


def _compared_body(source: registry.ReadsModels | None, version: str, local: Path | None) -> bytes:
    """比べる森のバイト列。**写し（`--local`）か、登録簿で引いた Storage の成果物。**"""
    if local is not None:
        whole = local / registry.local_artifact(version)
        if not whole.exists():
            raise CompareForestError(f"{version} の成果物が写しにありません（{whole.name}）")
        return whole.read_bytes()
    if source is None:
        raise StorageRequiredError("比べる森には Storage か --local の写しが要ります")
    registered = registry.named(source, version)
    if registered.kind != LIGHTGBM_KIND:
        raise CompareForestError(f"{version} は森ではありません（kind = {registered.kind}）")
    body = source.download(registry.MODEL_BUCKET, registered.artifact_path)
    if body is None:
        raise CompareForestError(f"{version} の成果物が Storage にありません")
    return body


def refuse_missing_end(opened: Window, days: Sequence[date]) -> None:
    """**`--to` の日が無ければ止める。** 無い日を飛ばすと、検証日が 1 日前にずれる。

    ずれたまま当てはめると、学習の最終日も版の名前も 1 日ずれ、**短い窓の v1 が本物の
    名前で置かれる**（10/9 の朝は、10-08 の学習サンプルができてから回す。W6 プラン §8.7）。
    途中の日が無いのは飛ばす（収集の欠損は補わない。CLAUDE.md §6）が、言う。
    """
    missing = sorted(set(days) - set(opened.days))
    if missing:
        listed = "、".join(day.isoformat() for day in missing)
        print(f"学習サンプルが無い日（飛ばす。補わない）: {listed}", file=sys.stderr)
    if days[-1] not in opened.days:
        raise MissingLastDayError(
            f"--to の日（{days[-1]}）の学習サンプルがありません。検証日がずれるので当てはめません"
        )


def _climate(
    source: SupabaseIo | None, request: Request, split: DaySplit, samples: Samples
) -> climatology.Source:
    """**B2 は本番と同じ作り方**（`jobs/climate.py` の 1 か所を通す）。

    読むのは**門の相手の B3 を当てはめる日だけ**（W6-10）：学習の最終日の版の
    プロファイルと、その日たちの日次。検証日の版を渡すと、B2 が検証日の観測を見た
    状態で測ることになる（`jobs/climate.py`）。
    """
    chosen = climate.source_for(
        None if request.local else source,
        baseline_days(split.fit),
        request.local,
        samples.ports,
        from_profiles=request.from_profiles,
    )
    print(f"気候値（B2）の作り方: {chosen.describe()}", file=sys.stderr)
    return chosen


def write_outputs(outputs: Outputs, made: Made, local: Path | None = None) -> None:
    """手元に書く。**選んでいなければ、報告書だけ**（成果物・門の表・カードは候補ごとのもの）。

    検証の行の予測（`--predictions`）は、選んだかどうかに依らず書く（候補ぜんぶの列が入る）。
    **登録の本文の封筒は最後に書く**——照らすファイルを書き終えてから（E3）。
    """
    _write_text(expand(outputs.report, made.version), render_report(made), "報告書")
    write_predictions(expand(outputs.predictions, made.version), made)
    if made.chosen is None:
        if any((outputs.out, outputs.gates, outputs.card, outputs.registration)):
            print("置く候補を選んでいないので、成果物・門の表・カードは書きません", file=sys.stderr)
        return
    _write_bytes(expand(outputs.out, made.version), made.chosen.body, "成果物")
    _write_bytes(expand(outputs.gates, made.version), made.chosen.gates_body, "門の表")
    card = render_card(made.fitted, made.chosen)
    _write_text(expand(outputs.card, made.version), card, "モデルカード")
    if outputs.registration is not None:
        envelope = envelope_of(made.fitted, made.chosen, card, local)
        path = expand(outputs.registration, made.version)
        _write_text(path, registration.to_json(envelope), "登録の本文")


def envelope_of(
    fitted: Fitted, chosen: Chosen, card: str, local: Path | None
) -> registration.Envelope:
    """登録の本文の封筒（E3・D-56）。**カードの場所は、手元の Mac が写すリポジトリの中。**"""
    version = chosen.artifact.model_version
    body = {
        **to_registration(fitted, chosen, None),
        "card_path": registration.card_path_of(version),
    }
    code = provenance.code_state()
    return registration.Envelope(
        model_version=version,
        body=body,
        files=placing_files(chosen, card),
        code_sha=code.sha,
        code_dirty=code.dirty,
        manifest_sha256=provenance.manifest_sha256(local),
        software=software_versions(),
        written_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def publish(source: SupabaseIo | None, request: Request, made: Made) -> None:
    """置いて登録する。**置く直前にもう 1 度登録簿を引く**（`registry.upload_artifact`）。

    **森 → 門の表 → 登録の順。** 門の表で落ちても、前の表は前の森の SHA-256 を持つので、
    **新しい森と組にはならない**（`models/gates.refuse_other_forest`）。登録は両方を
    置けてから。DB の側も配信中の版を登録し直させない（0038）。
    """
    chosen = made.chosen
    if chosen is None or not request.upload:
        return
    storage = _required(source, "置く回")
    _put(storage, made.version, chosen)
    if request.register:
        card = expand(request.outputs.card, made.version)
        storage.register_model_version(to_registration(made.fitted, chosen, card))


def _put(source: SupabaseIo, version: str, chosen: Chosen) -> None:
    """森、門の表の順に置く。**どちらも置く直前に登録簿を引く**（配信中の名前では置かない）。"""
    pieces = (
        (lightgbm_artifact.artifact_path(version), chosen.body, lightgbm_artifact.CONTENT_TYPE),
        (gate_tables.gates_path(version), chosen.gates_body, gate_tables.CONTENT_TYPE),
    )
    for path, body, content_type in pieces:
        registry.upload_artifact(source, version, path, body, content_type)


# ── 検証の行の予測（学習の窓の調べ。`docs/261219_PLAN_memory.md` §5.3 の 2）──────
def placing_files(chosen: Chosen, card: str) -> dict[str, registration.FileFacts]:
    """封筒の `files`：**書いたバイト列そのもの**の素性（手元の Mac が Drive の写しと照らす）。"""
    return {
        "artifact": registration.facts_of(chosen.body),
        "gates": registration.facts_of(chosen.gates_body),
        "card": registration.facts_of(card.encode()),
    }


def write_predictions(path: str | None, made: Made) -> None:
    """検証の行の予測を Parquet に書く（`--predictions`）。**森は変えない。**"""
    validation = made.fitted.validation
    if path is None or validation is None:
        return
    table = prediction_table.build(
        validation.evaluated,
        validation.precip_mm,
        {one.target.name: one.probability for one in made.fitted.outcome.fits},
        prediction_roles(made.fitted),
        prediction_facts(made.fitted, made.version),
    )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, target, compression="zstd")
    print(f"検証の行の予測を書き出しました: {path}（{table.num_rows:,} 行）", file=sys.stderr)


def prediction_roles(fitted: Fitted) -> dict[str, str]:
    """表に入れるモデルと役割。**門の相手（B3）・候補・比べる森**（B0〜B2 は腕で変わらない）。"""
    return {
        gates.REFERENCE: prediction_table.REFERENCE,
        **{one.name: prediction_table.CANDIDATE for one in fitted.fits},
        **dict.fromkeys(fitted.compared, prediction_table.COMPARED),
    }


def prediction_facts(fitted: Fitted, version: str) -> dict[str, object]:
    """予測の表の素性。**どの作りで、どの行から当てはめたか**を、表といっしょに運ぶ。"""
    outcome = fitted.outcome
    return {
        "version": version,
        "feature_set": fitted.feature_set.name,
        "split": _split_rows(outcome.split),
        "extra_days": [day.isoformat() for day in fitted.extra_days],
        "n_fit": outcome.n_fit,
        "n_eval": outcome.n_eval,
        "tuning": _tuning_rows(fitted.tuning, fitted.feature_set),
        "thinning": None if fitted.thin_plan is None else thinning.as_rows(fitted.thin_plan),
        "params": {**PARAMS, **fitted.tuning.overrides()},
        "climate": outcome.climate,
        "baseline": [day.isoformat() for day in outcome.baseline_days],
        "weather": _to_weather_rows(fitted),
        "data": _to_data_rows(fitted),
        "candidates": {one.candidate.spec: _summary_rows(fitted, one) for one in fitted.summaries},
        "software": software_versions(),
    }


def _split_rows(split: DaySplit) -> dict[str, list[str]]:
    roles = (("fit", split.fit), ("purge", split.purge), ("evaluate", split.evaluate))
    return {name: [day.isoformat() for day in days] for name, days in roles}


def _tuning_rows(tuning: Tuning, chosen: feature_sets.FeatureSet) -> dict[str, object]:
    """作りの差。**足した列の単調制約は、効いた値**（版の決まりで解いた値。FL の族が無ければ
    `None`）と、**明示したか**を並べる——明示した回だけが測るだけの回の作りである。"""
    thin = tuning.thin
    return {
        "seed": PARAMS["seed"] if tuning.seed is None else tuning.seed,
        "col_wise": tuning.col_wise,
        "added_monotone": tuning.monotone_for(chosen),
        "added_monotone_explicit": tuning.added_monotone is not None,
        "recency_half_life_days": tuning.recency_half_life_days,
        "num_leaves": tuning.num_leaves,
        "thin": None
        if thin is None
        else {
            "mode": thin.mode,
            "budget_rows": thin.budget_rows,
            "half_life_days": thin.half_life_days,
            "keep_days": [day.isoformat() for day in thin.keep_days],
        },
    }


def _summary_rows(fitted: Fitted, summary: Summary) -> dict[str, object]:
    """候補の要約（門・配る形・ECE・単体の Brier）。**登録簿と同じ形で書く。**"""
    judged = summary.judged
    return {
        "ece": _to_ece_rows(summary.ece),
        "served": _to_served_rows(judged),
        "horizons": _counts(judged, gates.HORIZON_GATE),
        "cells": _counts(judged, gates.CELL_GATE),
        "brier_weighted": _to_brier_rows(fitted.outcome, summary.candidate.name),
        "timing": _timing_rows(fitted, summary.candidate),
    }


def _timing_rows(fitted: Fitted, candidate: Candidate) -> dict[str, object]:
    """予測の時間（段 G の G3。§17.2）。**検証の行すべてを歩く秒**を、1 行 1 木の秒 × 行 × 木で
    見積もる（系統ごとに足す。`row_tree_seconds` は当てはめた機械で測った値）。
    """
    facts = fitted.fits[candidate].facts
    trees = sum(facts.trees.values())
    rows = eval_rows_by_system(fitted.validation)
    seconds = sum(
        rows.get(name, 0) * trees * value for name, value in facts.row_tree_seconds.items()
    )
    return {
        "row_tree_seconds": dict(facts.row_tree_seconds),
        "trees": trees,
        "eval_rows": rows,
        "predict_seconds": seconds if rows else None,
    }


def eval_rows_by_system(validation: Validation | None) -> dict[str, int]:
    """検証の行の数（系統ごと）。**検証の行を持たなければ空。**"""
    if validation is None:
        return {}
    evaluated = validation.evaluated
    counts = np.bincount(evaluated.system, minlength=len(evaluated.systems))
    return {name: int(counts[index]) for index, name in enumerate(evaluated.systems)}


def software_versions() -> dict[str, str]:
    """当てはめた環境の版。**Colab と Actions で森が違ったときに、まず見るところ**（§4.7）。"""
    packages = {name: importlib.metadata.version(name) for name in ("lightgbm", "numpy", "pyarrow")}
    return {"python": platform.python_version(), "machine": platform.machine(), **packages}


def _write_text(path: str | None, text: str, label: str) -> None:
    if path is not None:
        _write_bytes(path, text.encode(), label)


def _write_bytes(path: str | None, body: bytes, label: str) -> None:
    if path is None:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    print(f"{label}を書き出しました: {path}", file=sys.stderr)


def _describe(made: Made) -> str:
    if made.chosen is None:
        return (
            f"{made.version}：候補 {len(made.fitted.fits)} 個を並べました（置く候補は選んでいない）"
        )
    chosen = made.chosen
    passed = len(chosen.gates.lightgbm_cells())
    return (
        f"{chosen.artifact.describe()} / {len(chosen.body):,} バイト"
        f" / 門の表 {len(chosen.gates_body):,} バイト（LightGBM に回すセル {passed}）"
    )


# ── 報告書 ────────────────────────────────────────────────────
def render_report(made: Made) -> str:
    """§1〜§11（`eval/report.py`）の後ろに、**候補の比較の §12** を足す。"""
    fitted = made.fitted
    head = report.render_markdown(
        fitted.outcome,
        _title(made.version),
        report_note(fitted),
        "fit_lightgbm",
        weather=fitted.weather,
        feature_set=fitted.feature_set.name,
    )
    facts = {one: fit.facts for one, fit in fitted.fits.items()}
    chosen = None if made.chosen is None else made.chosen.candidate
    tail = candidate_report.render(
        fitted.summaries, facts, chosen, fitted.data, fitted.outcome.split
    )
    return head + "\n".join([*tail, *rain_section(fitted)]) + "\n"


def rain_section(fitted: Fitted) -> list[str]:
    """§13（W12-06）。**比べる森があれば最初の森を基準に**、無ければ門の相手の B3 を基準にする。"""
    if not fitted.rain:
        return []
    models = [GATE_BASELINE, *(one.name for one in fitted.fits), *fitted.compared]
    reference = fitted.compared[0] if fitted.compared else GATE_BASELINE
    return rain_bands.render(fitted.rain, models, reference)


def _title(version: str) -> str:
    return f"LightGBM v1 の候補（{version}）と B0〜B3"


def report_note(fitted: Fitted) -> str:
    """報告書の冒頭の注記。**足した日・作りの差があれば、その段を足す**（D-49・学習の窓の調べ）。"""
    parts = [_NOTE]
    if fitted.extra_days:
        parts.append(f"> **足した日**：{runs_text(fitted.extra_days)}（{EXTRA_DAYS_NOTE}）。")
    if not fitted.tuning.is_default:
        parts.append(tuning_note(fitted))
    return "\n>\n".join(parts)


def tuning_note(fitted: Fitted) -> str:
    """**測るだけの回の作りの差**（`docs/261219_PLAN_memory.md`）。置く回の森とは作りが違う。"""
    text = f"> **測るだけの回の作り**：{fitted.tuning.describe()}。置く回の森とは作りが違う"
    plan = fitted.thin_plan
    if plan is None:
        return f"{text}。"
    return (
        f"{text}。学習の日の行 {plan.rows:,} のうち {plan.kept:,} 行を LightGBM に渡した"
        f"（薄めた日 {len(plan.thinned())}、守った日 {sum(one.protected for one in plan.days)}。"
        "上の「学習」の行数はこの数）。"
    )


_NOTE: Final[str] = (
    "> **v1 は LightGBM 単体では配らない**（契約 33）。配るのは門を当てた形（合成器。PR H）"
    "で、**候補の比較は §12 にある**。§3〜§11 の LightGBM の列は、**門を当てる前の単体**の"
    "成績である。\n>\n"
    "> **門の相手の B3 は本番と同じ作り方**（学習窓の最後の 7 暦日・学習の最終日の版の"
    "プロファイル。W6-10、契約 36）。学習窓が 7 日より長ければ、冒頭の「B0〜B3 の当てはめ」"
    "の行にその日が出る。\n>\n"
    "> **早期終了を使っていない**（本数は候補ごとに固定）。検証の行は門を決めるのに使うので、"
    "本数の選択にまで使わない。"
)


# ── モデルカード ──────────────────────────────────────────────
def render_card(fitted: Fitted, chosen: Chosen) -> str:
    """モデルカード（開発プラン §7.3）。**登録の前提**なので、登録する回は必ず作る。"""
    summary = fitted.summary_of(chosen.candidate)
    lines = [
        *_card_header(fitted, chosen),
        *_card_data(fitted),
        *_verification_lines(fitted.fits[chosen.candidate].checks),
        *_card_gates(summary, chosen),
        *_card_calibration(summary.ece),
        *_card_decisions(summary),
        *_card_overall(fitted.outcome, chosen.candidate.name),
        *_card_limits(fitted),
        *_card_usage(chosen.artifact.model_version),
    ]
    return "\n".join(lines) + "\n"


def _card_header(fitted: Fitted, chosen: Chosen) -> list[str]:
    artifact, outcome, one = chosen.artifact, fitted.outcome, chosen.candidate
    nodes = ", ".join(f"{name} {tree.n_nodes:,}" for name, tree in artifact.forests.items())
    return [
        f"# モデルカード：{artifact.model_version}",
        "",
        "| | |",
        "|---|---|",
        "| 種類 | LightGBM（`binary`、ターゲット別に 2 モデル） |",
        "| 状態 | `candidate`。**単体では配らない**（配るのは門を当てた合成器。W6-08、契約 33） |",
        f"| 候補 | {one.name}（本数 {one.trees}・学習率 {one.learning_rate:g}。早期終了なし） |",
        f"| 特徴量の版 | `{artifact.feature_set}` |",
        _build_row(fitted),
        f"| 学習期間 | {_span(outcome.split.fit)}（{len(artifact.train_days)} 日） |",
        *_extra_days_row(fitted.extra_days),
        f"| 分割 | {outcome.split.describe()} |",
        f"| 件数 | 学習 {outcome.n_fit:,} 行 / 検証 {outcome.n_eval:,} 行 |",
        f"| 門の相手 | B3（{_span(outcome.baseline_days)}・{outcome.n_baseline_fit:,} 行。"
        "**本番と同じ作り方**。W6-10） |",
        f"| 列 | {len(artifact.columns)}（カテゴリ {len(artifact.categorical)}） |",
        f"| 成果物 | 木の構造そのもの（書式の版 {artifact.format_version}）。節 {nodes} |",
        f"| 門の表 | `{gate_tables.gates_path(artifact.model_version)}`"
        f"（森の SHA-256 `{chosen.gates.artifact_sha256[:12]}…` と組） |",
        f"| 作成 | {artifact.created_at} |",
        "",
    ]


def _build_row(fitted: Fitted) -> str:
    """カードの「作り」の行。**葉の数と、版の決まりで効いた足した列の単調制約**（E3）。

    測るだけの回の作りの差（`Tuning`）も書く。置く回は既定の作りしか通らない
    （`refuse_tuning_when_placing`）。
    """
    tuning = fitted.tuning
    monotone = tuning.monotone_for(fitted.feature_set)
    parts = [
        f"葉 {tuning.num_leaves or DEFAULT_LEAVES}",
        *([] if monotone is None else [_MONOTONE_NAMES[monotone]]),
        *([] if tuning.is_default else [f"測るだけの作り：{tuning.describe()}"]),
    ]
    return f"| 作り | {'・'.join(parts)} |"


def _span(days: Sequence[date]) -> str:
    """**続いている所ごとに**書く（足した日が離れていても「最初〜最後」で全部を使ったと読ませない）。"""
    return "—" if not days else runs_text(days)


def _extra_days_row(extra: Sequence[date]) -> list[str]:
    """カードの「足した日」の行（D-49）。**足していなければ出さない。**"""
    if not extra:
        return []
    return [f"| 足した日 | {runs_text(extra)}（{EXTRA_DAYS_NOTE}） |"]


def _card_data(fitted: Fitted) -> list[str]:
    split = fitted.outcome.split
    return [
        "## 学習に使ったデータ",
        "",
        "**`feature_set` は「列が在る」しか語らない**（W4 プラン §8.5.3）。何割の行に"
        "天気が入っていたかを日ごとに出す。",
        "",
        *report.weather_block(fitted.weather, split),
        "",
        "**読んだバイト列の SHA-256**（W6-17）。`features/` は同じパスで作り直すことが"
        "あるので、パスだけでは何から当てはめたかが残らない。",
        "",
        *report.fingerprint_block(fitted.data, split),
        "",
    ]


def _verification_lines(checks: Mapping[str, Checked]) -> list[str]:
    """**配信の実装が学習と同じ値を出すことの確認**（W4-19）。カードに必ず載せる。

    配信は `lightgbm` を使わず木を numpy で歩くので（`models/forest.py`）、
    **「同じはず」ではなく「何行で確かめて、差がいくつだったか」**を残す。
    ここを通らなかった森は成果物にならない。
    """
    lines = [
        "## 配信の実装との一致（W4-19）",
        "",
        "**配信は `lightgbm` を読み込まない**（Vercel の Python ランタイムに OpenMP が無いため。"
        "W4 プラン §12 の 126）。木を numpy で歩くので、**当てはめた直後に "
        "`Booster.predict` と突き合わせている**。検証日の全行に、実データが踏まない枝"
        f"（全欠損・全 0・未知のカテゴリを各 {STRESS_ROWS:,} 行）を足した集合で測った。",
        "",
        "| ターゲット | 照合した行 | 最大の差 | 許容 |",
        "|---|---:|---:|---:|",
    ]
    lines.extend(
        f"| {name} | {one.n_rows:,} | {one.max_gap:.3e} | {MAX_DISAGREEMENT:.0e} |"
        for name, one in checks.items()
    )
    lines.extend(["", "**超えていれば成果物を書かない。** このカードがある＝通っている。", ""])
    return lines


def _card_gates(summary: Summary, chosen: Chosen) -> list[str]:
    judged = summary.judged
    whole = judged.served[gates.SERVED_GATE]
    held = judged.holdout.get(gates.SERVED_GATE)
    return [
        f"## 門（{gates.UNIT_NAMES[gates.SERVED_GATE]}。開発プラン §7.1・D-33、契約 35）",
        "",
        f"**LightGBM を配るのは、門の相手（B3）を {gates.MIN_IMPROVEMENT:.0%} 以上改善した"
        "水平だけ**で、判定の対象外（B0 の Brier が 0.001 未満）と届かない水平は B3 を配る。"
        "**門を越えた水平でも、LightGBM が B3 より悪いセル（台数バケツ）は B3**"
        "（D-33。いまの台数だけの判断が外れた行が"
        f" {gates.MIN_MISSES} 以上あるセルだけで決める。D-62）。門は検証日ぜんぶで決め、"
        "表は森の隣に置いた（合成器がそのまま焼き付ける）。",
        "",
        *_crossed_lines(judged),
        f"- **配る形の改善**（B3 比、4 組の平均）：検証日ぜんぶで {whole.improvement:+.2%}"
        f"・1 日目で選び残りで測ると {'—' if held is None else f'{held.improvement:+.2%}'}",
        f"- **森を歩く行**（費用の重み付き）：{whole.forest_share:.1%}",
        f"- **門の表**：`{gate_tables.gates_path(chosen.gates.model_version)}`"
        f"（LightGBM に回すセル {len(chosen.gates.lightgbm_cells())}）",
        "",
    ]


def _crossed_lines(judged: gates.Judged) -> list[str]:
    """越えた数。**配る単位（水平）と例外のセル**、比べるためのセル単位の数も並べる。"""
    exceptions = "・".join(
        f"{one.system} {one.target} {one.h_min} 分 {one.bucket}（{one.improvement:+.2%}）"
        if one.improvement is not None
        else f"{one.system} {one.target} {one.h_min} 分 {one.bucket}"
        for one in judged.exceptions()
    )
    return [
        f"- **越えた水平**：{len(judged.passing(gates.HORIZON_GATE))}"
        f"（判定の対象 {len(judged.judgeable(gates.HORIZON_GATE))} / 全 {len(judged.horizons)}）",
        f"- **例外のセル**（門を越えた水平で B3 に回す）：{len(judged.exceptions())}"
        + (f"——{exceptions}" if exceptions else ""),
        f"- セル単位で越えたセル（比べるため）：{len(judged.passing(gates.CELL_GATE))}"
        f"（判定の対象 {len(judged.judgeable(gates.CELL_GATE))} / 全 {len(judged.cells)}）",
    ]


def _card_calibration(ece: EceSummary) -> list[str]:
    buckets = "・".join(f"{label} は {value:.4f}" for label, value in ece.bucket.items())
    verdict = "すべて基準未満" if ece.passes else "**基準を超えるところがある**（配る前に諮る）"
    return [
        "## 校正（W6-15）",
        "",
        f"**校正器は入れていない。** LightGBM そのものの ECE（等頻度 15、重み付き）が、"
        f"すべて {candidates.MAX_ECE} 未満なら配る。",
        "",
        f"- 水平別の最大：{ece.horizon:.4f}（{ece.horizon_where}）",
        f"- バケツ別（水平をまとめ、system × ターゲットのうち最大）：{buckets}",
        f"- 曜日種別の最大：{ece.dow_type:.4f}（{ece.dow_type_where}）",
        f"- **判定**：{verdict}",
        "",
    ]


def _card_decisions(summary: Summary) -> list[str]:
    return [
        "## 意思決定の指標（W6-16、開発プラン §7.3）",
        "",
        "**アプリの約束がどれだけ実現するか。** いまの B3 と、配る単位の門で配る形を並べる"
        "（3 段階は**割合 / 実現率**、重み付き）。",
        "",
        *candidate_report.decision_table(summary),
    ]


def _card_overall(outcome: harness.Outcome, model: str) -> list[str]:
    """**門を当てる前の単体**の全体の Brier。配る形の成績は「門」の節。"""
    lines = [
        "## 指標（全体、重み付き Brier。門を当てる前の LightGBM 単体）",
        "",
        "| system / ターゲット | n | B3 | LightGBM | 差 |",
        "|---|---:|---:|---:|---:|",
    ]
    for one in outcome.overall:
        b3 = one.weighted[gates.REFERENCE].brier
        lgbm = one.weighted[model].brier
        change = "—" if b3 == 0 else f"{(b3 - lgbm) / b3:+.1%}"
        lines.append(
            f"| {one.slice.system} / {one.slice.target} | {one.n:,} "
            f"| {b3:.5f} | {lgbm:.5f} | {change} |"
        )
    return [*lines, ""]


def _weather_limit(fitted: Fitted) -> str:
    """カードの「限界」に**測った数字**を書く。**日付を決め打ちにしない。**"""
    used = coverage.restrict(fitted.weather, fitted.outcome.split.used())
    spread = coverage.spread_pp(used.values())
    if spread > coverage.MAX_SPREAD_PP:
        return (
            f"- **天気の被覆が学習日と検証日で {spread:.2f} ポイント違う**"
            f"（許容 {coverage.MAX_SPREAD_PP}）。`--allow-mixed-weather` で通してある"
        )
    return f"- **天気の被覆は揃っている**（学習日と検証日の差 {spread:.2f} ポイント）"


#: 曜日種別の呼び名（カード）。
_DOW_TYPE_NAMES: Final[Mapping[str, str]] = {"weekday": "平日", "sat": "土", "sun_holiday": "日祝"}


def _eval_days_limit(outcome: harness.Outcome) -> str:
    """カードの「限界」の検証日の行。**検証の行に在る曜日種別から書く**（決め打ちにしない）。

    検証 2 日（W6-14）は平日だけだったが、7 日の窓（入賞の森。D-56）は土日祝を含む。
    """
    present = [one.slice.cut for one in outcome.by_dow_type if one.n > 0 and one.slice.cut]
    kinds = [name for name in _DOW_TYPE_NAMES if name in present]
    days = len(outcome.split.evaluate)
    if kinds == ["weekday"]:
        return f"- **検証日は平日だけ**（{days} 日）。土日祝の当たり方は shadow の日で見る（W6-12）"
    named = "・".join(_DOW_TYPE_NAMES[name] for name in kinds)
    return f"- **検証日は {days} 日**（{named}）。曜日種別ごとの当たり方は報告書の表で見る"


def _card_limits(fitted: Fitted) -> list[str]:
    return [
        "## 既知の限界",
        "",
        _weather_limit(fitted),
        _eval_days_limit(fitted.outcome),
        "- **門は検証日で決めている**。同じ日で選んで測った改善は甘いので、"
        "「1 日目で選び残りで測る」を並べてある",
        "- **早期終了を使っていない**（本数は候補で固定。検証の行を門の決定に使うため）",
        "- **校正していない**（W6-15）。テスト期間が取れる W8 以降に確かめる",
        "- **3 折の時系列検証をしていない**（W6-14。W8 の週次で行う）",
        "- **`station_id` をカテゴリに入れていない**（21,000 カテゴリ。開発プラン §7.2）",
        "",
    ]


def _card_usage(version: str) -> list[str]:
    return [
        "## 使い方",
        "",
        "```bash",
        "# 試し打ち（**どこにも書かない**。LightGBM 単体は全行を歩く）",
        'curl -H "Authorization: Bearer $CRON_SECRET" \\',
        f"  'https://bike-chance.vercel.app/ml/infer/hellocycling?model={version}'",
        "```",
        "",
        "**LightGBM 単体を active にしない**（契約 33）。配るのは門を当てた合成器（PR H）。"
        "shadow に上げるのも、切り替えるのも**人が psql から** `promote_model_version()` を"
        "呼ぶ（CLAUDE.md §6、契約 39）。",
    ]


if __name__ == "__main__":
    raise SystemExit(run())
