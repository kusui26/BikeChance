"use client";
import {
  ATTRIBUTIONS,
  CREDIT_PREFACE,
  DATA_SOURCES,
  FORECAST_DISCLAIMER,
  ODPT_NOTICE_LINES,
  formatCredit,
} from "@bikechance/shared";
import { useEffect, useRef, type MouseEvent } from "react";
import { MAP_CREDITS } from "@/lib/map/base-map";
import type { Texts } from "@/lib/map/copies";
import { ABOUT } from "@/lib/map/about-copy";
import { APP_STORE_URL } from "@/lib/site/app-store";
import { CONTACT_PENDING_TEXT } from "@/lib/site/contact";
import { CloseIcon } from "./icons";
import styles from "./map.module.css";

/**
 * 「データについて」。**出典・ODPT の通知文・予測の免責の表示は義務**（開発プラン §3.7）。
 * 文は `/v1/meta` と同じ共有の定数。英語の画面でも、出典は日本語の正式な名前のまま出す。
 */
export const AboutDialog = ({ texts, is_open, contact_email, onClose }: Props) => {
  const { dialog, closeOutside } = useDialog(is_open, onClose);
  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      onClose={onClose}
      onClick={closeOutside}
      aria-label={texts.ui.about}
    >
      <div className={styles.dialogBody}>
        <Head texts={texts} onClose={onClose} />
        <Intro texts={texts} />
        <Credits texts={texts} />
        <Notice contact_email={contact_email} />
        <Links texts={texts} />
      </div>
    </dialog>
  );
};

type Props = {
  readonly texts: Texts;
  readonly is_open: boolean;
  /** 問い合わせ先（ビルドのとき。無ければ null）。 */
  readonly contact_email: string | null;
  readonly onClose: () => void;
};

const useDialog = (is_open: boolean, onClose: () => void) => {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (is_open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [is_open]);
  /** 中身は 1 つの div がぜんぶ覆うので、`dialog` 自身に届くのは外側を押したときだけ。 */
  const closeOutside = (event: MouseEvent<HTMLDialogElement>): void => {
    if (event.target === event.currentTarget) onClose();
  };
  return { dialog, closeOutside };
};

const Head = ({ texts, onClose }: Pick<Props, "texts" | "onClose">) => (
  <div className={styles.panelHead}>
    <h2 className={styles.panelTitle}>{texts.ui.about}</h2>
    <button type="button" className={styles.round} onClick={onClose} aria-label={texts.ui.close}>
      <CloseIcon />
    </button>
  </div>
);

const Intro = ({ texts }: { readonly texts: Texts }) =>
  ABOUT[texts.copy.lang].paragraphs.map((line) => <p key={line}>{line}</p>);

const Credits = ({ texts }: { readonly texts: Texts }) => {
  const about = ABOUT[texts.copy.lang];
  return (
    <>
      <h3>{about.credits_title}</h3>
      <div lang="ja" className={styles.fine}>
        <p>{CREDIT_PREFACE}</p>
        <ul>
          {ATTRIBUTIONS.map((one) => (
            <li key={one.system_id}>{formatCredit(one)}</li>
          ))}
          {DATA_SOURCES.map((source) => (
            <li key={source.id}>
              {source.text}（<a href={source.url}>{source.link_label}</a>）
            </li>
          ))}
        </ul>
        <p>{FORECAST_DISCLAIMER}</p>
      </div>
      <h3>{about.map_title}</h3>
      <ul className={styles.fine}>
        {Object.values(MAP_CREDITS)
          .flat()
          .map((credit) => (
            <li key={credit.url}>
              <a href={credit.url}>{credit.label}</a>
            </li>
          ))}
      </ul>
    </>
  );
};

/** ODPT 開発者ガイドライン 3.1 の通知文。**問い合わせ先まで、そのまま出す。** */
const Notice = ({ contact_email }: { readonly contact_email: string | null }) => (
  <div lang="ja" className={styles.fine}>
    {ODPT_NOTICE_LINES.map((line) => (
      <p key={line}>{line}</p>
    ))}
    <p>
      {contact_email === null ? (
        CONTACT_PENDING_TEXT
      ) : (
        <a href={`mailto:${contact_email}`}>{contact_email}</a>
      )}
    </p>
  </div>
);

const Links = ({ texts }: { readonly texts: Texts }) => {
  const about = ABOUT[texts.copy.lang];
  return (
    <nav className={styles.dialogLinks} aria-label={about.links_title}>
      <a href={APP_STORE_URL}>{about.app}</a>
      {about.pages.map((page) => (
        <a key={page.href} href={page.href}>
          {page.label}
        </a>
      ))}
    </nav>
  );
};
