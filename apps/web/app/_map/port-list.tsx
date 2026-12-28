"use client";
import type { Texts } from "@/lib/map/copies";
import type { PortId } from "@/lib/map/station-view";
import { CountText, FreshnessText } from "./chance-text";
import type { ListRow } from "./list-rows";
import styles from "./map.module.css";

export const LIST_ID = "ports-in-view";

type Props = {
  readonly texts: Texts;
  readonly rows: readonly ListRow[];
  /** 地図に出ているポートの数（一覧は、真ん中に近いものだけ）。 */
  readonly total: number;
  /** ポートを出せない理由（広すぎる・格子ごとの数）。 */
  readonly note: string | null;
  readonly is_open: boolean;
  readonly onChoose: (id: PortId) => void;
};

/**
 * この範囲のポートの一覧。**地図は読み上げられないので、同じ中身をここから辿れるようにする。**
 * 地図を描けない端末でも、これだけで使える。
 */
export const PortList = ({ texts, rows, total, note, is_open, onChoose }: Props) => (
  <section
    id={LIST_ID}
    className={`${styles.list} ${is_open ? "" : styles.listClosed}`}
    aria-label={texts.ui.list_title}
  >
    <h2 className={styles.sectionTitle}>{texts.ui.list_title}</h2>
    <p className={styles.fine}>{noteOf({ texts, rows, total, note })}</p>
    <ul>
      {rows.map((row) => (
        <Row key={row.id} texts={texts} row={row} onChoose={() => onChoose(row.id)} />
      ))}
    </ul>
  </section>
);

const noteOf = ({ texts, rows, total, note }: Pick<Props, "texts" | "rows" | "total" | "note">) => {
  if (note !== null) return note;
  return rows.length === 0 ? texts.ui.list_empty : texts.ui.list_more(rows.length, total);
};

type RowProps = {
  readonly texts: Texts;
  readonly row: ListRow;
  readonly onChoose: () => void;
};

const Row = ({ texts, row, onChoose }: RowProps) => (
  <li>
    <button type="button" className={styles.row} onClick={onChoose} data-port={row.id}>
      <span
        className={styles.rowPin}
        style={{ background: row.badge.color.fill, color: row.badge.color.ink }}
      >
        <span aria-hidden="true">{row.badge.text}</span>
        <span className={styles.srOnly}>{row.badge.spoken}</span>
      </span>
      <span className={styles.rowText}>
        {row.name}
        <small>{row.service}</small>
        <small>
          <CountText texts={texts} view={row.count} />
          <FreshnessText texts={texts} freshness={row.freshness} />
        </small>
      </span>
    </button>
  </li>
);
