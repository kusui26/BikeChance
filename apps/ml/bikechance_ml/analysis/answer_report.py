"""答え合わせの期間を束ねて、資料の表と図の数にする（計画 §21.8）。純粋。

1 つの切り口（期間・ターゲット・水平・地域…）を選んで件数を足し、`analysis/answer_figures.py` に
渡すだけ。**どの切り口も同じ件数から出す**ので、内訳を足すと全体に戻る。
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import date
from typing import Final

import numpy as np

from bikechance_ml.analysis import answer_figures as figures
from bikechance_ml.analysis.answer_store import SERIES, Day
from bikechance_ml.analysis.answer_tally import (
    N_PROBABILITIES,
    SWITCH_HORIZONS_MIN,
    add_pairs,
)
from bikechance_ml.eval.dataset import BUCKET_LABELS, TARGETS
from bikechance_ml.eval.slices import ALL
from bikechance_ml.features.arrays import Int64
from bikechance_ml.features.calendar import is_new_year
from bikechance_ml.features.constants import HORIZONS_MIN

#: 期間の分け方（計画 §21.3）。12/29〜1/3 を年末年始とみなす（`features/calendar.py`）。
PERIODS: Final[tuple[tuple[str, Callable[[date], bool]], ...]] = (
    ("年末年始", is_new_year),
    ("ふだんの週", lambda day: not is_new_year(day)),
)

#: 朝の場面を数える日の種別（`features/calendar.py`）。
WEEKDAY: Final[str] = "weekday"

#: ターゲットの切り口：合わせて・自転車・返却。
SCOPES: Final[tuple[tuple[str, tuple[int, ...]], ...]] = (
    ("all", tuple(range(len(TARGETS)))),
    *((target.name, (index,)) for index, target in enumerate(TARGETS)),
)

type Json = dict[str, object]


def cell_score(cell: Int64, bucket: str) -> tuple[int, float]:
    """1 つの水平・1 つの段の、件数と Brier（日次の評価の 1 行と同じもの）。"""
    chosen = cell if bucket == ALL else cell[[BUCKET_LABELS.index(bucket)]]
    by_label = chosen.sum(axis=0)
    return int(by_label.sum()), figures.brier(by_label)


def _clean(value: object) -> object:
    """JSON に書けない NaN を null にする（割合の分母が 0 の所）。"""
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return [_clean(item) for item in value] if isinstance(value, list) else value


def _cut(counts: Int64) -> Json:
    """1 つの切り口の、成績・段階・知らせ。"""
    return {
        **asdict(figures.score(counts)),
        "bands": asdict(figures.bands(counts)),
        "failed": asdict(figures.failed(counts)),
        "warned": asdict(figures.warned(counts)),
    }


def _sum_counts(days: Sequence[Day], name: str) -> Int64:
    return np.asarray(np.sum([one.series[name].counts for one in days], axis=0), dtype=np.int64)


def _as_buckets(by_class: Int64) -> Int64:
    """`[…][いま 1 以上か][答え][確率]` を、段の軸（0 と 1 以上）にそろえる。

    `figures` は「0 番目が台数 0、1 番目からが 1 以上」とだけ決めているので、2 段でも使える。
    """
    return by_class.reshape(-1, 2, 2, N_PROBABILITIES)


def _reliability(counts: Int64) -> list[object]:
    total = float(counts.sum())
    return [
        {"p": one.mean_predicted, "y": one.mean_observed, "share": one.weight / total}
        for one in figures.reliability(counts)
    ]


def _split(days: Sequence[Day], name: str) -> Json:
    """分け方ごと（地域・駅からの距離）。配った予測と、比べる 2 つのモデルで同じ形。"""
    out: Json = {}
    for kind in days[0].series[name].by_class:
        total = np.sum([one.series[name].by_class[kind] for one in days], axis=0)
        out[kind] = [_cut(_as_buckets(total[:, index])) for index in range(total.shape[1])]
    return out


def _switch(days: Sequence[Day], name: str) -> Json:
    total = np.sum([one.series[name].switch for one in days], axis=0)
    return {
        f"{target.name}_{horizon}": asdict(figures.switched(total[t, pick]))
        for t, target in enumerate(TARGETS)
        for pick, horizon in enumerate(SWITCH_HORIZONS_MIN)
    }


def _parts(days: Sequence[Day], name: str) -> Json:
    """日・系統で分けた切り口（どれも、選んだ日の件数を足し直す）。"""
    systems, calendar = (sorted({one.system_id for one in days}), sorted({one.day for one in days}))
    return {
        "system": {
            one: _cut(_sum_counts([d for d in days if d.system_id == one], name)) for one in systems
        },
        "period": {
            label: _cut(_sum_counts(chosen, name))
            for label, inside in PERIODS
            if (chosen := [one for one in days if inside(one.day)])
        },
        "day_type": {
            kind: _cut(_sum_counts([one for one in days if one.day_type == kind], name))
            for kind in sorted({one.day_type for one in days})
        },
        "daily": [
            {"day": day.isoformat(), **_cut(_sum_counts([d for d in days if d.day == day], name))}
            for day in calendar
        ],
    }


def _morning(days: Sequence[Day], name: str) -> Json:
    """平日の朝 8 時台に着く場面（地域ごと・水平ごと）。**決めた表の外の、参考の数。**"""
    weekdays = [one for one in days if one.day_type == WEEKDAY]
    if not weekdays:
        return {"weekdays": 0, "region": []}
    total = np.sum([one.series[name].morning for one in weekdays], axis=0)
    cuts = [
        [
            {"h_min": h, **{s: _cut(_as_buckets(total[list(t), i, region])) for s, t in SCOPES}}
            for i, h in enumerate(HORIZONS_MIN)
        ]
        for region in range(total.shape[2])
    ]
    return {"weekdays": len({one.day for one in weekdays}), "region": cuts}


def _series(days: Sequence[Day], name: str) -> Json:
    """1 つの系列の、すべての切り口。"""
    counts = _sum_counts(days, name)
    issued = sum(one.series[name].issued for one in days)
    return {
        "issued": issued,
        "covered": figures.ratio(float(counts.sum()), issued),
        "morning": _morning(days, name),
        "scope": {scope: _cut(counts[list(index)]) for scope, index in SCOPES},
        "horizon": [{"h_min": h, **_cut(counts[:, i])} for i, h in enumerate(HORIZONS_MIN)],
        "bucket": {label: _cut(_only(counts, label)) for label in BUCKET_LABELS},
        **_parts(days, name),
        "reliability": _reliability(counts),
        "class": _split(days, name),
        "switch": _switch(days, name),
    }


def _only(counts: Int64, label: str) -> Int64:
    """いまの台数が 1 つの段の行だけ（ほかの段は 0 で埋める。段の並びは崩さない）。"""
    kept = np.zeros_like(counts)
    index = BUCKET_LABELS.index(label)
    kept[..., index, :, :] = counts[..., index, :, :]
    return kept


def _pair(days: Sequence[Day]) -> Json:
    """2 つのモデルの差。**ポートは系統ごとに引き直す**ので、系統ごとに足してから渡す。"""
    systems = sorted({one.system_id for one in days})
    merged = [add_pairs([one.pair for one in days if one.system_id == s]) for s in systems]
    daily = [
        {"day": day.isoformat(), "improvement": _one_day([d for d in days if d.day == day])}
        for day in sorted({one.day for one in days})
    ]
    return {
        **{scope: asdict(figures.improvement(merged, index)) for scope, index in SCOPES},
        "daily": daily,
    }


def _one_day(days: Sequence[Day]) -> float:
    """1 日の改善（区間は付けない）。**2 つがそろった行の無い日は、0 ではなく「無し」。**"""
    old, new = (sum(float(one.pair.squared[:, k].sum()) for one in days) for k in (0, 1))
    return 1 - figures.ratio(new, old)


def build(days: Sequence[Day]) -> Json:
    """期間ぶんの日・系統から、資料に載せる数をすべて出す。"""
    if not days:
        raise ValueError("束ねる日がありません")
    versions: Mapping[str, list[str]] = {
        key: sorted({one.versions[key] for one in days}) for key in ("old", "new")
    }
    body: Json = {
        "first": min(one.day for one in days).isoformat(),
        "last": max(one.day for one in days).isoformat(),
        "versions": dict(versions),
        "cycles": {key: sum(one.cycles[key] for one in days) for key in ("old", "new")},
        "series": {name: _series(days, name) for name in SERIES},
        "pair": _pair(days),
    }
    cleaned = _clean(body)
    assert isinstance(cleaned, dict)
    return cleaned
