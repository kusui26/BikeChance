"use client";
import { MAP_CREDITS, type BaseMapId } from "@/lib/map/base-map";
import type { Texts } from "@/lib/map/copies";
import styles from "./map.module.css";

/** 地図の出典。**いつも見えるように出す**（国土地理院・OpenStreetMap の決まり）。 */
export const MapCredit = ({
  texts,
  base_map,
}: {
  readonly texts: Texts;
  readonly base_map: BaseMapId | null;
}) =>
  base_map === null ? null : (
    <p className={styles.mapCredit} role="group" aria-label={texts.ui.map_credit}>
      {MAP_CREDITS[base_map].map((credit) => (
        <a key={credit.url} href={credit.url} target="_blank" rel="noreferrer">
          {credit.label}
        </a>
      ))}
    </p>
  );
