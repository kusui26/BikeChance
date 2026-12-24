/** 地図に渡すものの形。**MapLibre を読み込まない**（地図の部品は、後から届く）。 */
import type { BaseMapId } from "@/lib/map/base-map";
import type { LngLat, MapPosition } from "@/lib/map/position";
import type { NamedShape } from "./pin-shapes";

/** 地図に置く印 1 つ。 */
export type Marker = LngLat & {
  readonly id: string;
  /** 近くで見たときの絵。 */
  readonly near: NamedShape;
  /** 引いて見たときの絵。無ければ、どの縮尺でも `near`。 */
  readonly far?: NamedShape;
  /** 左右にずらす向き（同じ場所に 2 つ在るとき）。 */
  readonly shift: -1 | 0 | 1;
  /** 大きいほど上に描く。 */
  readonly order: number;
  readonly is_tappable: boolean;
};

export type MarkerList = {
  readonly markers: readonly Marker[];
  /** いちばん上に描く 1 つ。`markers` に同じ ID があれば、そちらは描かない。 */
  readonly selected: Marker | null;
};

export type MapHandlers = {
  /** 地図を開く位置。**部品が届く前に現在地へ動いていたら、そこから始める。** */
  readonly startAt: () => MapPosition | null;
  readonly onMove: (position: MapPosition) => void;
  readonly onTap: (id: string) => void;
  /** 下に敷いている地図。どちらも届かなければ null。 */
  readonly onBaseMap: (id: BaseMapId | null) => void;
  /** 下から重なっている欄の高さ（px）。**地図の「真ん中」は、見えている所の真ん中**にする。 */
  readonly coveredPx: () => number;
};

export type MapView = {
  readonly setMarkers: (list: MarkerList) => void;
  readonly setHere: (here: LngLat | null) => void;
  /** 見えている所に無ければ、動かして見せる。 */
  readonly reveal: (place: LngLat) => void;
  /** 全部が見えるように合わせる。返すのは、**元の見え方に戻す**関数。 */
  readonly fit: (places: readonly LngLat[]) => () => void;
  readonly centerOn: (place: LngLat, zoom: number) => void;
  readonly zoomBy: (steps: number) => void;
  readonly destroy: () => void;
};
