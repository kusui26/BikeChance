"use client";
import { useEffect, useRef, type ReactNode } from "react";
import type { Texts } from "@/lib/map/copies";
import { CloseIcon } from "./icons";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly title: string;
  readonly subtitle?: string | undefined;
  readonly onClose: () => void;
  readonly children: ReactNode;
};

/** 欄の枠：題と「閉じる」。**開いたら題に焦点を移す**（読み上げが、開いた中身から始まる）。 */
export const PanelFrame = ({ texts, title, subtitle, onClose, children }: Props) => {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus({ preventScroll: true }), [title]);
  return (
    <section
      className={styles.panel}
      aria-label={title}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <div className={styles.panelHead}>
        <div>
          <h2 ref={heading} tabIndex={-1} className={styles.panelTitle}>
            {title}
          </h2>
          {subtitle === undefined ? null : <p className={styles.subtitle}>{subtitle}</p>}
        </div>
        <button
          type="button"
          className={styles.round}
          onClick={onClose}
          aria-label={texts.ui.close}
        >
          <CloseIcon />
        </button>
      </div>
      {children}
    </section>
  );
};

/** 失敗の 1 行と、「もう一度読み込む」。 */
export const Failure = ({
  text,
  retry_label,
  onRetry,
}: {
  readonly text: string;
  readonly retry_label: string;
  readonly onRetry: () => void;
}) => (
  <div className={styles.failure} role="alert">
    <span>{text}</span>
    <button type="button" className={styles.link} onClick={onRetry}>
      {retry_label}
    </button>
  </div>
);
