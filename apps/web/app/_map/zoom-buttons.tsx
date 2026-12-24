"use client";
import type { Texts } from "@/lib/map/copies";
import { MinusIcon, PlusIcon } from "./icons";
import type { MapView } from "./marker";
import styles from "./map.module.css";

/** 拡大と縮小。**つまむ操作ができない人のため**に、広い画面では地図の上に置く。 */
export const ZoomButtons = ({ texts, view }: { readonly texts: Texts; readonly view: MapView }) => (
  <div className={styles.zoom}>
    <button
      type="button"
      className={styles.round}
      onClick={() => view.zoomBy(1)}
      aria-label={texts.ui.zoom_in_button}
    >
      <PlusIcon />
    </button>
    <button
      type="button"
      className={styles.round}
      onClick={() => view.zoomBy(-1)}
      aria-label={texts.ui.zoom_out_button}
    >
      <MinusIcon />
    </button>
  </div>
);
