/**
 * MapLibre の地図 1 枚（D-61）。React を知らない。画面は `map-canvas.tsx` がつなぐ。
 *
 *   * **下に敷く地図が届かなければ、もう片方に替える**（ピンはそのまま残す）。両方だめなら、
 *     無地の上にピンだけを出す
 *   * 動かし終わったときだけ、範囲を知らせる（動かしている最中には頼まない）
 *   * 回転と傾きは使わない（数字がいつも正しい向きで読める）
 */
import {
  GeoJSONSource,
  LngLatBounds,
  Map as GlMap,
  addProtocol,
  setWorkerUrl,
  type GeoJSONFeature,
  type MapMouseEvent,
  type StyleSpecification,
} from "maplibre-gl";
import { Protocol } from "pmtiles";
import {
  COARSE_LABEL_MAX_ZOOM,
  PMTILES_SCHEME,
  baseMapOrder,
  isCoarseLabelLayer,
  isDistractingLayer,
  styleOf,
  type BaseMapId,
} from "@/lib/map/base-map";
import {
  createBaseMapSwitch,
  type BaseMapSwitch,
  type MapTrouble,
} from "@/lib/map/base-map-switch";
import type { Lang } from "@/lib/map/copy";
import { START, START_ZOOM, type LngLat, type MapPosition } from "@/lib/map/position";
import { drawPin } from "./draw-pins";
import type { MapHandlers, MapView, Marker, MarkerList } from "./marker";
import type { NamedShape } from "./pin-shapes";

const MIN_ZOOM = 9.5;
const MAX_ZOOM = 18;
/** これより近ければ数字、遠ければ小さな丸。 */
const NUMBER_ZOOM = 14.2;
const TAP_SLOP_PX = 10;
const MOVE_MS = 450;
/** どちらの地図も届かず無地になったとき、もう一度試すまでの時間。 */
const RETRY_BASE_MAP_MS = 60_000;
/** 見えているとみなす、縁からの余白（px）。上は、ボタンの並びのぶん。 */
const MARGIN_PX = { top: 84, side: 32, bottom: 52 } as const;
/** 2 つの場所を収めるとき、これより近づけない。 */
const FIT_MAX_ZOOM = 16;
/** 同じ場所の 2 つをずらす量。丸の半径と縁のぶんで、ちょうど並ぶ。 */
const SHIFT_PX = { near: 14, far: 5 } as const;

const NEAR = "markers-near";
const FAR = "markers-far";
const SELECTED = "markers-selected";
const HERE = "here";
const TAPPABLE = [SELECTED, NEAR, FAR] as const;
const OWN_SOURCES: readonly string[] = [HERE, FAR, NEAR, SELECTED];

const PLAIN_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "ground", type: "background", paint: { "background-color": "#f4f3ef" } }],
};

// ── 印を地図の形にする ──────────────────────────────────────────

/** GeoJSON の形（MapLibre が受け取る型から取る）。 */
type Features = Exclude<Parameters<GeoJSONSource["setData"]>[0], string>;

const featuresOf = (markers: readonly Marker[]): Features => ({
  type: "FeatureCollection",
  features: markers.map((marker) => ({
    type: "Feature",
    geometry: { type: "Point", coordinates: [marker.lon, marker.lat] },
    properties: {
      id: marker.is_tappable ? marker.id : null,
      near: marker.near.name,
      far: (marker.far ?? marker.near).name,
      shift: marker.shift,
      order: marker.order,
    },
  })),
});

const placeOf = (place: LngLat | null): Features => ({
  type: "FeatureCollection",
  features:
    place === null
      ? []
      : [
          {
            type: "Feature",
            geometry: { type: "Point", coordinates: [place.lon, place.lat] },
            properties: {},
          },
        ],
});

const addImage = (map: GlMap, { name, shape }: NamedShape): void => {
  if (map.hasImage(name)) return;
  const image = drawPin(shape);
  if (image !== null) map.addImage(name, image.data, { pixelRatio: image.pixelRatio });
};

const addMarkerLayer = (map: GlMap, id: string, image: "near" | "far"): void => {
  const shift_px = SHIFT_PX[image];
  map.addLayer({
    id,
    type: "symbol",
    source: id,
    ...(id === FAR ? { maxzoom: NUMBER_ZOOM } : {}),
    ...(id === NEAR ? { minzoom: NUMBER_ZOOM } : {}),
    layout: {
      "icon-image": ["get", image],
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
      "icon-offset": [
        "match",
        ["get", "shift"],
        -1,
        ["literal", [-shift_px, 0]],
        1,
        ["literal", [shift_px, 0]],
        ["literal", [0, 0]],
      ],
      "symbol-sort-key": ["get", "order"],
    },
  });
};

const addHereLayer = (map: GlMap): void => {
  map.addLayer({
    id: HERE,
    type: "circle",
    source: HERE,
    paint: {
      "circle-radius": 7,
      "circle-color": "#1c7ed6",
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 3,
    },
  });
};

const sourceOf = (map: GlMap, id: string): GeoJSONSource | null => {
  const source = map.getSource(id);
  return source instanceof GeoJSONSource ? source : null;
};

// ── 押した所 ────────────────────────────────────────────────────

const idOf = (feature: GeoJSONFeature): string | null => {
  const id: unknown = feature.properties["id"];
  return typeof id === "string" ? id : null;
};

/** 押した所の印。**ちょうどの所に無ければ、まわり 10 px まで見る**（指は太い）。 */
const markerAt = (map: GlMap, { point }: MapMouseEvent): string | null => {
  const layers = TAPPABLE.filter((id) => map.getLayer(id) !== undefined);
  const around: [[number, number], [number, number]] = [
    [point.x - TAP_SLOP_PX, point.y - TAP_SLOP_PX],
    [point.x + TAP_SLOP_PX, point.y + TAP_SLOP_PX],
  ];
  const found = [
    ...map.queryRenderedFeatures(point, { layers }),
    ...map.queryRenderedFeatures(around, { layers }),
  ];
  return found.map(idOf).find((id) => id !== null) ?? null;
};

// ── 位置 ────────────────────────────────────────────────────────

const positionOf = (map: GlMap, covered_px: number): MapPosition => {
  const bounds = map.getBounds();
  const { clientWidth, clientHeight } = map.getContainer();
  const center = map.unproject([clientWidth / 2, (clientHeight - covered_px) / 2]);
  return {
    bbox: {
      west: bounds.getWest(),
      south: bounds.getSouth(),
      east: bounds.getEast(),
      north: bounds.getNorth(),
    },
    center: { lon: center.lng, lat: center.lat },
    zoom: map.getZoom(),
  };
};

const isSeen = (map: GlMap, place: LngLat, covered_px: number): boolean => {
  const { x, y } = map.project([place.lon, place.lat]);
  const { clientWidth, clientHeight } = map.getContainer();
  const isInside = x > MARGIN_PX.side && x < clientWidth - MARGIN_PX.side;
  return isInside && y > MARGIN_PX.top && y < clientHeight - covered_px - MARGIN_PX.bottom;
};

/** 見えている所の真ん中へ動かす。 */
const centerOn = (map: GlMap, place: LngLat, zoom: number, covered_px: number): void => {
  map.easeTo({
    center: [place.lon, place.lat],
    zoom,
    offset: [0, (MARGIN_PX.top - MARGIN_PX.bottom - covered_px) / 2],
    duration: MOVE_MS,
  });
};

const fit = (map: GlMap, places: readonly LngLat[], covered_px: number): void => {
  const bounds = places.reduce((box, { lon, lat }) => box.extend([lon, lat]), new LngLatBounds());
  if (bounds.isEmpty()) return;
  map.fitBounds(bounds, {
    padding: {
      top: MARGIN_PX.top,
      left: MARGIN_PX.side * 2,
      right: MARGIN_PX.side * 2,
      bottom: covered_px + MARGIN_PX.bottom,
    },
    maxZoom: FIT_MAX_ZOOM,
    duration: MOVE_MS,
  });
};

// ── 地図を作る ──────────────────────────────────────────────────

const canDraw = (): boolean => document.createElement("canvas").getContext("webgl2") !== null;

const once = { is_ready: false };
/** 地図の部品の下ごしらえ（ページに 1 度だけ）。 */
const prepare = (): void => {
  if (once.is_ready) return;
  once.is_ready = true;
  setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).toString());
  addProtocol(PMTILES_SCHEME, new Protocol().tile);
};

type MapSetup = {
  readonly container: HTMLElement;
  readonly style: string | StyleSpecification;
  readonly label: string;
  /** はじめの位置。無ければ東京駅。 */
  readonly start: MapPosition | null;
};

const makeMap = ({ container, style, label, start }: MapSetup): GlMap => {
  const { lon, lat } = start?.center ?? START;
  const map = new GlMap({
    container,
    style,
    center: [lon, lat],
    zoom: start?.zoom ?? START_ZOOM,
    minZoom: MIN_ZOOM,
    maxZoom: MAX_ZOOM,
    attributionControl: false,
    dragRotate: false,
    pitchWithRotate: false,
    touchPitch: false,
    fadeDuration: 150,
    locale: { "Map.Title": label },
  });
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  return map;
};

/**
 * 描く力（WebGL）を失っているか。**裏に置いたタブでは、端末が取り上げることがある。** そのあいだは
 * 地図の中身が空で、触ると例外になる。戻ると、MapLibre が見た目を作り直す。
 */
const watchContext = (map: GlMap): (() => boolean) => {
  const held = { is_lost: false };
  map.on("webglcontextlost", () => {
    held.is_lost = true;
  });
  map.on("webglcontextrestored", () => {
    held.is_lost = false;
  });
  return () => held.is_lost;
};

/** 印の層。**下に敷く地図を替えても、描く力が戻ったときも、置き直してピンを残す。** */
const createMarkers = (map: GlMap, isLost: () => boolean) => {
  const held: { list: MarkerList; here: LngLat | null } = {
    list: { markers: [], selected: null },
    here: null,
  };
  const draw = (): void => {
    if (isLost()) return;
    const { markers, selected } = held.list;
    const others = markers.filter((marker) => marker.id !== selected?.id);
    const all = selected === null ? others : [...others, selected];
    all.forEach((marker) => addImage(map, marker.near));
    all.forEach((marker) => addImage(map, marker.far ?? marker.near));
    sourceOf(map, NEAR)?.setData(featuresOf(others));
    sourceOf(map, FAR)?.setData(featuresOf(others));
    sourceOf(map, SELECTED)?.setData(featuresOf(selected === null ? [] : [selected]));
    sourceOf(map, HERE)?.setData(placeOf(held.here));
  };
  map.on("style.load", () => {
    if (map.getSource(NEAR) === undefined) addOwnLayers(map);
    draw();
  });
  map.on("webglcontextrestored", draw);
  return (part: Partial<typeof held>): void => {
    Object.assign(held, part);
    draw();
  };
};

const addOwnLayers = (map: GlMap): void => {
  OWN_SOURCES.forEach((id) => map.addSource(id, { type: "geojson", data: placeOf(null) }));
  addHereLayer(map);
  addMarkerLayer(map, FAR, "far");
  addMarkerLayer(map, NEAR, "near");
  addMarkerLayer(map, SELECTED, "near");
};

/** 配られた見た目から、ピンの邪魔になるものを消す。 */
const quietOpenFreeMap = (map: GlMap): void => {
  const ids = map.getStyle().layers.map((layer) => layer.id);
  ids.filter(isDistractingLayer).forEach((id) => map.setLayoutProperty(id, "visibility", "none"));
  ids
    .filter(isCoarseLabelLayer)
    .forEach((id) => map.setLayerZoomRange(id, 0, COARSE_LABEL_MAX_ZOOM));
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

/** 失敗の知らせから、どの材料の、どこまでの失敗かを読む。 */
const troubleOf = (event: unknown): MapTrouble => {
  const [source_id, tile] = isRecord(event) ? [event["sourceId"], event["tile"]] : [];
  return {
    source_id: typeof source_id === "string" ? source_id : null,
    is_tile: tile !== undefined,
  };
};

/** 下に敷く地図。**届かなければ次のものに替え、通信が戻ったら、はじめからやり直す。** */
const watchBaseMap = (map: GlMap, base: BaseMapSwitch, onBaseMap: MapHandlers["onBaseMap"]) => {
  const held: { has_gaps: boolean; retry?: ReturnType<typeof setTimeout> } = { has_gaps: false };
  const lay = (id: BaseMapId | null): void => {
    held.has_gaps = false;
    onBaseMap(id);
    map.setStyle(id === null ? PLAIN_STYLE : styleOf(id));
    if (id === null) held.retry = setTimeout(restart, RETRY_BASE_MAP_MS);
  };
  const restart = (): void => lay(base.restart());
  const onOnline = (): void => {
    if (held.has_gaps || base.current() === null) restart();
  };
  map.on("style.load", () => {
    base.onStyleLoaded();
    if (base.current() === "openfreemap") quietOpenFreeMap(map);
  });
  map.on("idle", base.onDrawn);
  map.on("error", (event) => {
    const trouble = troubleOf(event);
    if (trouble.source_id !== null && OWN_SOURCES.includes(trouble.source_id)) return;
    if (!navigator.onLine) held.has_gaps = true;
    const next = base.onTrouble(trouble, navigator.onLine);
    if (next !== undefined) lay(next);
  });
  window.addEventListener("online", onOnline);
  map.on("remove", () => {
    window.removeEventListener("online", onOnline);
    clearTimeout(held.retry);
  });
  onBaseMap(base.current());
};

const watchPointer = (map: GlMap, isLost: () => boolean, onTap: MapHandlers["onTap"]): void => {
  const pointedAt = (event: MapMouseEvent): string | null =>
    isLost() ? null : markerAt(map, event);
  map.on("click", (event) => {
    const id = pointedAt(event);
    if (id !== null) onTap(id);
  });
  map.on("mousemove", (event) => {
    map.getCanvas().style.cursor = pointedAt(event) === null ? "" : "pointer";
  });
};

/** 地図を動かす口。**動いている途中なら、止まってから決める**（元に戻す動きを、上書きしない）。 */
const createMover = (map: GlMap, covered: () => number) => {
  const held: { wanted: LngLat | null; is_gone: boolean } = { wanted: null, is_gone: false };
  const revealNow = (place: LngLat): void => {
    // 待っている間に、別の所を見せることになっていたら、しない
    if (held.wanted !== place || held.is_gone) return;
    if (!isSeen(map, place, covered())) centerOn(map, place, map.getZoom(), covered());
  };
  return {
    reveal: (place: LngLat): void => {
      held.wanted = place;
      if (map.isMoving()) map.once("moveend", () => revealNow(place));
      else revealNow(place);
    },
    fit: (places: readonly LngLat[]) => {
      const [center, zoom] = [map.getCenter(), map.getZoom()];
      fit(map, places, covered());
      return () => {
        if (!held.is_gone) map.easeTo({ center, zoom, duration: MOVE_MS });
      };
    },
    centerOn: (place: LngLat, zoom: number): void => centerOn(map, place, zoom, covered()),
    zoomBy: (steps: number): void => {
      map.easeTo({ zoom: map.getZoom() + steps, duration: MOVE_MS });
    },
    destroy: (): void => {
      held.is_gone = true;
      map.remove();
    },
  };
};

/** 地図を作る。**描けない端末では null**（一覧だけで使う）。 */
export const createMapView = (
  container: HTMLElement,
  lang: Lang,
  label: string,
  handlers: MapHandlers,
): MapView | null => {
  if (!canDraw()) return null;
  prepare();
  const base = createBaseMapSwitch(baseMapOrder(lang));
  const style = styleOf(base.current() ?? "gsi");
  const map = makeMap({ container, style, label, start: handlers.startAt() });
  const isLost = watchContext(map);
  const setMarkers = createMarkers(map, isLost);
  watchBaseMap(map, base, handlers.onBaseMap);
  watchPointer(map, isLost, handlers.onTap);
  map.on("moveend", () => handlers.onMove(positionOf(map, handlers.coveredPx())));
  return {
    ...createMover(map, handlers.coveredPx),
    setMarkers: (list) => setMarkers({ list }),
    setHere: (here) => setMarkers({ here }),
  };
};
