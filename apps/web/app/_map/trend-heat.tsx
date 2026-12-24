"use client";
import { useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Texts } from "@/lib/map/copies";
import { BAND_PLAIN_COLORS } from "@/lib/map/pin-images";
import {
  HOUR_MARKS,
  movedCell,
  runsOf,
  type TrendCell,
  type TrendCellId,
  type TrendRow,
  type TrendView,
} from "@/lib/map/trend";
import styles from "./map.module.css";

const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

/**
 * ふだんの傾向（7 日 × 24 時間）。**予測ではない**ので、注記を必ず添える。
 *
 * 選んだマスの確率は、下に字で出す。マスは細いので、**押したまま横になぞっても、矢印のキーでも**選べる。
 * 読み上げは 1 日ごとに、段ごとの時間の範囲を言う（168 個のマスを 1 つずつ読ませない）。
 */
export const TrendHeat = ({
  texts,
  view,
}: {
  readonly texts: Texts;
  readonly view: TrendView | null;
}) =>
  view === null ? (
    <p className={styles.muted}>{texts.copy.trend.unavailable}</p>
  ) : (
    <Heat texts={texts} view={view} />
  );

const Heat = ({ texts, view }: { readonly texts: Texts; readonly view: TrendView }) => {
  const [chosen, setChosen] = useState<TrendCellId | null>(null);
  const shown = chosen ?? view.current;
  const choose = (cell: TrendCellId | null): void => {
    if (cell !== null) setChosen(cell);
  };
  const onKeyDown = (event: KeyboardEvent): void => {
    const next = movedCell(view, shown, event.key);
    if (next === null) return;
    event.preventDefault();
    setChosen(next);
  };
  return (
    <>
      <div
        className={styles.heat}
        role="group"
        tabIndex={0}
        aria-label={texts.ui.trend_keys}
        onKeyDown={onKeyDown}
        onPointerDown={(event) => choose(cellAt(event))}
        onPointerMove={(event) => choose(event.buttons === 0 ? null : cellAt(event))}
      >
        <HourAxis />
        {view.rows.map((row) => (
          <HeatRow key={row.date.key} texts={texts} row={row} shown={shown} />
        ))}
      </div>
      <p className={styles.heatNow} aria-live="polite">
        {shownText(texts, view, shown)}
      </p>
      <p className={styles.fine}>{texts.copy.trend.footnote(view.profile_date)}</p>
    </>
  );
};

/** 指した所のマス。**指の動きは、はじめに触れたマスに届き続ける**ので、いまの場所から探し直す。 */
const cellAt = ({ clientX, clientY }: PointerEvent): TrendCellId | null => {
  const target = document.elementFromPoint(clientX, clientY);
  const { date, hour } = target instanceof HTMLElement ? target.dataset : {};
  return date === undefined || hour === undefined ? null : { date, hour: Number(hour) };
};

const shownText = (texts: Texts, view: TrendView, shown: TrendCellId | null): string => {
  const row = view.rows.find((one) => one.date.key === shown?.date);
  return row === undefined || shown === null
    ? texts.ui.trend_hint
    : texts.copy.trend.cell(row, shown.hour, view.intent);
};

const HourAxis = () => (
  <div className={styles.heatRow} aria-hidden="true">
    <span />
    {HOURS.map((hour) => (
      <span key={hour} className={styles.heatHour}>
        {HOUR_MARKS.some((mark) => mark === hour) ? hour : ""}
      </span>
    ))}
  </div>
);

const DAY_STYLES = {
  weekday: undefined,
  saturday: styles.saturday,
  sunday_or_holiday: styles.sunday,
} as const;

type RowProps = {
  readonly texts: Texts;
  readonly row: TrendRow;
  readonly shown: TrendCellId | null;
};

const HeatRow = ({ texts, row, shown }: RowProps) => (
  <div
    className={styles.heatRow}
    role="img"
    aria-label={texts.copy.trend.summary(row, runsOf(row.cells))}
  >
    <span className={styles.heatDate}>
      {texts.copy.trend.date(row)}
      <small className={DAY_STYLES[row.kind]}>{texts.copy.trend.weekday(row)}</small>
    </span>
    {row.cells.map((cell) => (
      <Cell
        key={cell.hour}
        cell={cell}
        date={row.date.key}
        is_shown={shown?.date === row.date.key && shown.hour === cell.hour}
      />
    ))}
  </div>
);

type CellProps = {
  readonly cell: TrendCell;
  readonly date: string;
  readonly is_shown: boolean;
};

const Cell = ({ cell, date, is_shown }: CellProps) => (
  <span
    className={`${styles.cell} ${cell.is_past ? styles.cellPast : ""} ${is_shown ? styles.cellShown : ""}`}
    style={cell.band === null ? undefined : { background: BAND_PLAIN_COLORS[cell.band] }}
    data-date={date}
    data-hour={cell.hour}
  />
);
