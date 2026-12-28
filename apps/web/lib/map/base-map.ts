/**
 * 下に敷く地図（WEB-06）。**日本語は国土地理院、英語は OpenFreeMap**。どちらかが届かなければ、
 * もう片方に替える。
 *
 * * **国土地理院の最適化ベクトルタイル**：試験公開で、止まることも形が変わることもある。
 *   **PMTiles 版だけを使う**——1 枚ずつ配る従来版は、2023 年 10 月で更新が止まっている。
 *   線と字だけのデータなので、色と太さはここで決める。ピンの数字が主役なので、地図は淡くする
 * * **OpenFreeMap**：配られている見た目（positron）をそのまま読み、道路番号などを消して使う
 *
 * **`glyphs` を書かない。** 書かなければ、字は端末の書体で描かれ、書体のサーバーに頼らずに済む。
 */
import type {
  ExpressionSpecification,
  LayerSpecification,
  StyleSpecification,
  SymbolLayerSpecification,
} from "maplibre-gl";
import type { Lang } from "./copy";

export type BaseMapId = "gsi" | "openfreemap";

/** 使う順。先頭がだめなら次へ。 */
export const baseMapOrder = (lang: Lang): readonly BaseMapId[] =>
  lang === "ja" ? ["gsi", "openfreemap"] : ["openfreemap", "gsi"];

export const PMTILES_SCHEME = "pmtiles";
const GSI_PMTILES_URL =
  "https://cyberjapandata.gsi.go.jp/xyz/optimal_bvmap-v1/optimal_bvmap-v1.pmtiles";
export const OPENFREEMAP_STYLE_URL = "https://tiles.openfreemap.org/styles/positron";

/** 裏で通信してよい外の相手（CSP に書く）。 */
export const BASE_MAP_ORIGINS = [
  "https://cyberjapandata.gsi.go.jp",
  "https://tiles.openfreemap.org",
] as const;

export type MapCredit = { readonly label: string; readonly url: string };

/** 地図の出典。**地図の上に、いつも見えるように出す。** */
export const MAP_CREDITS: Readonly<Record<BaseMapId, readonly MapCredit[]>> = {
  gsi: [
    {
      label: "国土地理院最適化ベクトルタイルを加工して作成",
      url: "https://maps.gsi.go.jp/development/ichiran.html",
    },
  ],
  openfreemap: [
    { label: "OpenFreeMap", url: "https://openfreemap.org/" },
    { label: "© OpenMapTiles", url: "https://www.openmaptiles.org/" },
    {
      label: "Data from OpenStreetMap",
      url: "https://www.openstreetmap.org/copyright",
    },
  ],
};

// ── 国土地理院の見た目 ──────────────────────────────────────────

export const GSI_SOURCE_ID = "gsi";
const FONT = ["Hiragino Sans", "Noto Sans JP", "Noto Sans CJK JP", "Yu Gothic", "sans-serif"];

/** 注記の種類の番号（国土地理院の「注記分類コード一覧」）。 */
const LABEL_CODES = {
  city: [1401, 1402],
  municipality: [110],
  town: [210],
  station: [422],
  landmark: [531, 532, 534],
  river: [322],
} as const;

type LabelStyle = {
  readonly codes: readonly number[];
  readonly size: number;
  readonly color: string;
  readonly min_zoom: number;
  readonly max_zoom?: number;
};

const labelLayer = (id: string, style: LabelStyle): SymbolLayerSpecification => ({
  id,
  type: "symbol",
  source: GSI_SOURCE_ID,
  "source-layer": "Anno",
  minzoom: style.min_zoom,
  ...(style.max_zoom === undefined ? {} : { maxzoom: style.max_zoom }),
  filter: ["in", ["get", "vt_code"], ["literal", [...style.codes]]],
  layout: {
    "text-field": ["get", "vt_text"],
    "text-font": FONT,
    "text-size": style.size,
    "text-max-width": 7,
    "text-padding": 6,
  },
  paint: {
    "text-color": style.color,
    "text-halo-color": "#ffffff",
    "text-halo-width": 1.6,
  },
});

/** 大きいものほど先（重なったら、先のものが残る）。 */
const LABELS: readonly LayerSpecification[] = [
  labelLayer("label-town", { codes: LABEL_CODES.town, size: 11, color: "#7d796f", min_zoom: 14 }),
  labelLayer("label-river", { codes: LABEL_CODES.river, size: 11, color: "#4f86a3", min_zoom: 11 }),
  labelLayer("label-landmark", {
    codes: LABEL_CODES.landmark,
    size: 11.5,
    color: "#6c7a5f",
    min_zoom: 12.5,
  }),
  labelLayer("label-station", {
    codes: LABEL_CODES.station,
    size: 13,
    color: "#3b3a55",
    min_zoom: 12.5,
  }),
  labelLayer("label-municipality", {
    codes: LABEL_CODES.municipality,
    size: 14,
    color: "#5d5a66",
    min_zoom: 10,
    max_zoom: 13.5,
  }),
  labelLayer("label-city", {
    codes: LABEL_CODES.city,
    size: 14,
    color: "#5d5a66",
    min_zoom: 7,
    max_zoom: 11,
  }),
];

/** 道路の実際の幅（`vt_width`、cm）に比例させる。無い道は 3 m とみなす。 */
const roadWidth = (scale: number): ExpressionSpecification => [
  "*",
  ["coalesce", ["get", "vt_width"], 300],
  scale,
];

const LINES: readonly LayerSpecification[] = [
  {
    id: "road",
    type: "line",
    source: GSI_SOURCE_ID,
    "source-layer": "RdCL",
    minzoom: 10,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: {
      "line-color": [
        "match",
        ["get", "vt_rdctg"],
        ["国道", "都道府県道", "高速自動車国道等"],
        "#fff0c4",
        "#ffffff",
      ],
      "line-width": [
        "interpolate",
        ["exponential", 1.6],
        ["zoom"],
        10,
        roadWidth(0.0004),
        14,
        roadWidth(0.0013),
        18,
        roadWidth(0.018),
      ],
    },
  },
  {
    id: "rail",
    type: "line",
    source: GSI_SOURCE_ID,
    "source-layer": "RailCL",
    minzoom: 9,
    paint: {
      "line-color": ["match", ["get", "vt_railstate"], ["地下", "トンネル"], "#d3cedd", "#8f8a9c"],
      "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.6, 14, 1.4, 18, 2.4],
    },
  },
];

const AREAS: readonly LayerSpecification[] = [
  { id: "ground", type: "background", paint: { "background-color": "#f4f3ef" } },
  {
    id: "water",
    type: "fill",
    source: GSI_SOURCE_ID,
    "source-layer": "WA",
    paint: { "fill-color": "#c3dcea" },
  },
  {
    id: "building",
    type: "fill",
    source: GSI_SOURCE_ID,
    "source-layer": "BldA",
    minzoom: 14.5,
    paint: { "fill-color": "#e8e6e0" },
  },
  {
    id: "border",
    type: "line",
    source: GSI_SOURCE_ID,
    "source-layer": "AdmBdry",
    paint: { "line-color": "#d5cfc4", "line-width": 1, "line-dasharray": [3, 2] },
  },
];

const GSI_STYLE: StyleSpecification = {
  version: 8,
  sources: { [GSI_SOURCE_ID]: { type: "vector", url: `${PMTILES_SCHEME}://${GSI_PMTILES_URL}` } },
  layers: [...AREAS, ...LINES, ...LABELS],
};

export const styleOf = (id: BaseMapId): StyleSpecification | string =>
  id === "gsi" ? GSI_STYLE : OPENFREEMAP_STYLE_URL;

// ── OpenFreeMap から消すもの ────────────────────────────────────

/** 道路番号・空港などの印。ピンの数字と紛れる。 */
const DISTRACTING_LAYER = /shield|ref|airport|aeroway/i;

export const isDistractingLayer = (id: string): boolean => DISTRACTING_LAYER.test(id);

/** 市や国の大きな名前。**ピンの数字が出る縮尺では消す**（「Tokyo」が駅前の真ん中に座る）。 */
const COARSE_LABEL_LAYER = /^label_(city|state|country)/;
export const COARSE_LABEL_MAX_ZOOM = 13;

export const isCoarseLabelLayer = (id: string): boolean => COARSE_LABEL_LAYER.test(id);
