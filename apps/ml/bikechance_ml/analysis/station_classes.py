"""ポートを、地域と「駅からの距離」に分ける表を作る（計画 §21.4 の内訳。E7）。**読むだけ。**

    python -m bikechance_ml.analysis.station_classes \\
        --boundaries <N03 の都道府県ごとの .geojson の場所> --stations <N02 の駅の .geojson> \\
        --out .cache/answer/classes.csv

- **地域**：ポートの座標を、国土数値情報「行政区域データ」（N03、2026-01-01、CC BY 4.0）に当てる。
  **どちらの事業者も同じやり方で決める**（住所のある HELLO だけ住所で決めると、2 つの基準になる）。
  どの区域にも入らないポート（海の上・座標なし）は「不明」にする
- **駅からの距離**：国土数値情報「鉄道データ」（N02、2024 年度、CC BY 4.0）の駅の線までの、
  いちばん近い直線の距離

元のデータは大きい（N03 は 474 MB）ので、リポジトリには入れない。国土数値情報のページから取る。
"""

import argparse
import csv
import json
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

from bikechance_ml.analysis.answer_check import DISTANCES, EARTH_RADIUS_M, REGIONS
from bikechance_ml.config import read_storage_config
from bikechance_ml.features.arrays import Bools, Float64
from bikechance_ml.io.supabase import open_storage
from bikechance_ml.jobs.build_features import SYSTEM_IDS
from bikechance_ml.json_shape import as_dict, as_list, as_str

#: 東京 23 区の行政区域コード。
TOKYO_WARDS: Final[range] = range(13_101, 13_124)

#: 地域に入る都道府県（計画 §21.4）。**どこにも無い都道府県は「そのほか」。**
PREFECTURES: Final[tuple[tuple[str, frozenset[int]], ...]] = (
    ("首都圏のほか", frozenset({11, 12, 13, 14})),
    ("関西", frozenset({25, 26, 27, 28, 29, 30})),
    ("東海", frozenset({21, 22, 23, 24})),
)
ELSEWHERE: Final[str] = "そのほか"

#: 駅からの距離の区切り（m）。`DISTANCES` の並びと同じ順。
DISTANCE_EDGES_M: Final[tuple[float, ...]] = (300.0, 800.0, 2_000.0)

#: 駅を探す広さ（度）。見つからなければ倍にして探し直す（最初は約 5 km）。
_FIRST_REACH_DEG: Final[float] = 0.05


@dataclass(frozen=True)
class Port:
    system_id: str
    station_id: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Area:
    """1 つの区域の、輪（外側と穴）。**偶奇の規則**で、穴も同じ数え方で外れる。"""

    code: int
    rings: tuple[Float64, ...]


# ── 区域に当てる ──────────────────────────────────────────────
def region_name(code: int) -> str:
    """行政区域コード（JIS X 0402）から、地域の名前を決める。"""
    if code in TOKYO_WARDS:
        return REGIONS[0]
    prefecture = code // 1_000
    return next((name for name, inside in PREFECTURES if prefecture in inside), ELSEWHERE)


def inside_ring(points: Float64, ring: Float64) -> Bools:
    """点（`[点][経度・緯度]`）が輪の中か。右へ引いた線が、辺と奇数回交わるか。"""
    x, y = points[:, 0:1], points[:, 1:2]
    x1, y1 = ring[:-1, 0], ring[:-1, 1]
    x2, y2 = ring[1:, 0], ring[1:, 1]
    crosses = (y1 > y) != (y2 > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        at = (x2 - x1) * (y - y1) / (y2 - y1) + x1
    return np.asarray((crosses & (x < at)).sum(axis=1) % 2 == 1, dtype=np.bool_)


def inside_area(points: Float64, area: Area) -> Bools:
    """外側と穴を合わせて、奇数回入っていれば中。**囲みの四角に入る点だけ**を調べる。"""
    hits = np.zeros(len(points), dtype=np.int64)
    for ring in area.rings:
        low, high = ring.min(axis=0), ring.max(axis=0)
        close = np.flatnonzero(((points >= low) & (points <= high)).all(axis=1))
        if close.size:
            hits[close] += inside_ring(points[close], ring)
    return np.asarray(hits % 2 == 1, dtype=np.bool_)


def regions_of(ports: Sequence[Port], areas: Iterator[Area]) -> list[str]:
    """ポートごとの地域。区域を 1 つずつ読み、当たったポートに名前を付ける。"""
    points = np.array([(one.lon, one.lat) for one in ports], dtype=np.float64)
    names = [REGIONS[-1]] * len(ports)
    for area in areas:
        for index in np.flatnonzero(inside_area(points, area)):
            names[int(index)] = region_name(area.code)
    return names


# ── 駅からの距離 ──────────────────────────────────────────────
def segment_distance_m(lat: float, lon: float, segments: Float64) -> float:
    """1 点から、線分の並び（`[本][始・終][経度・緯度]`）までの最短（m）。近いので平面で測る。"""
    scale = np.radians(np.array([np.cos(np.radians(lat)), 1.0])) * EARTH_RADIUS_M
    start = (segments[:, 0] - (lon, lat)) * scale
    along = (segments[:, 1] - segments[:, 0]) * scale
    length = (along**2).sum(axis=1)
    part = np.clip(-(start * along).sum(axis=1) / np.where(length > 0, length, 1.0), 0.0, 1.0)
    return float(np.sqrt(((start + part[:, None] * along) ** 2).sum(axis=1)).min())


def nearest_station_m(port: Port, segments: Float64) -> float:
    """いちばん近い駅まで。**見つかるまで、探す広さを倍にする。**"""
    reach = _FIRST_REACH_DEG
    centre = segments.mean(axis=1)
    while True:
        close = (np.abs(centre - (port.lon, port.lat)) <= reach).all(axis=1)
        if close.any():
            found = segment_distance_m(port.lat, port.lon, segments[close])
            if found <= np.radians(reach) * EARTH_RADIUS_M * 0.5:
                return found
        if reach > 90:
            return float("inf")
        reach *= 2


def distance_name(metres: float) -> str:
    index = int(np.searchsorted(np.array(DISTANCE_EDGES_M), metres, side="right"))
    return DISTANCES[index]


# ── 読み書き ──────────────────────────────────────────────────
def _polygons(geometry: dict[str, object], where: str) -> list[object]:
    """Polygon も MultiPolygon も、多角形の並びにそろえる。"""
    coordinates = as_list(geometry.get("coordinates"), where)
    return [coordinates] if geometry.get("type") == "Polygon" else coordinates


def read_areas(folder: Path) -> Iterator[Area]:
    """都道府県のファイルを 1 つずつ開く（一度に持つのは 1 つぶん）。"""
    for path in sorted(folder.glob("*.geojson")):
        body = as_dict(json.loads(path.read_text(encoding="utf-8")), path.name)
        for feature in as_list(body.get("features"), path.name):
            fields = as_dict(feature, path.name)
            code = as_dict(fields.get("properties"), path.name).get("N03_007")
            if code is None:  # 所属未定の島など
                continue
            for polygon in _polygons(as_dict(fields.get("geometry"), path.name), path.name):
                rings = tuple(
                    np.array(ring, dtype=np.float64) for ring in as_list(polygon, path.name)
                )
                yield Area(code=int(as_str(code, "N03_007")), rings=rings)


def read_segments(path: Path) -> Float64:
    """駅の線を、線分の並びにする。"""
    body = as_dict(json.loads(path.read_text(encoding="utf-8")), path.name)
    pieces: list[Float64] = []
    for feature in as_list(body.get("features"), path.name):
        geometry = as_dict(as_dict(feature, path.name).get("geometry"), path.name)
        line = np.array(as_list(geometry.get("coordinates"), path.name), dtype=np.float64)
        pieces.append(np.stack([line[:-1], line[1:]], axis=1))
    return np.concatenate(pieces)


def read_ports() -> tuple[Port, ...]:
    """いまの台帳の、座標のあるポート。"""
    with open_storage(read_storage_config()) as port:
        return tuple(
            Port(system_id, row.station_id, row.lat, row.lon)
            for system_id in SYSTEM_IDS
            for row in port.list_station_attributes(system_id)
            if row.lat is not None and row.lon is not None
        )


def run(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boundaries", type=Path, required=True)
    parser.add_argument("--stations", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args(argv)
    ports = read_ports()
    segments = read_segments(options.stations)
    regions = regions_of(ports, read_areas(options.boundaries))
    options.out.parent.mkdir(parents=True, exist_ok=True)
    with options.out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("system_id", "station_id", "region", "distance"))
        for port, region in zip(ports, regions, strict=True):
            distance = distance_name(nearest_station_m(port, segments))
            writer.writerow((port.system_id, port.station_id, region, distance))
    print(f"書きました: {options.out}（{len(ports):,} ポート。不明 {regions.count(REGIONS[-1])}）")
    return 0


if __name__ == "__main__":
    sys.exit(run())
