"use client";
import { useEffect, useRef } from "react";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Lang } from "@/lib/map/copy";
import type { LngLat } from "@/lib/map/position";
import { createMapView } from "./map-view";
import styles from "./map.module.css";
import type { MapHandlers, MapView, MarkerList } from "./marker";

export type MapCanvasProps = {
  readonly lang: Lang;
  readonly label: string;
  readonly list: MarkerList;
  readonly here: LngLat | null;
  readonly handlers: MapHandlers;
  /** 地図ができたら渡す。描けない端末では null。 */
  readonly onReady: (view: MapView | null) => void;
};

/** 地図を 1 枚だけ作り、変わったぶんだけを渡す。**React が描き直しても、地図は作り直さない。** */
export const MapCanvas = ({ lang, label, list, here, handlers, onReady }: MapCanvasProps) => {
  const box = useRef<HTMLDivElement>(null);
  const view = useRef<MapView | null>(null);
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  }, [handlers]);

  useEffect(() => {
    if (box.current === null) return;
    const made = createMapView(box.current, lang, label, {
      startAt: () => latest.current.startAt(),
      onMove: (position) => latest.current.onMove(position),
      onTap: (id) => latest.current.onTap(id),
      onBaseMap: (id) => latest.current.onBaseMap(id),
      coveredPx: () => latest.current.coveredPx(),
    });
    view.current = made;
    onReady(made);
    return () => {
      made?.destroy();
      view.current = null;
    };
  }, [lang, label, onReady]);

  useEffect(() => view.current?.setMarkers(list), [list]);
  useEffect(() => view.current?.setHere(here), [here]);

  return <div ref={box} className={styles.canvas} />;
};
