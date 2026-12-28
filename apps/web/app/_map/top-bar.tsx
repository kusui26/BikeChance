"use client";
import type { Intent } from "@/lib/map/chance";
import type { Texts } from "@/lib/map/copies";
import { IntentSwitch } from "./choices";
import { ListIcon, LocateIcon } from "./icons";
import { LIST_ID } from "./port-list";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly intent: Intent;
  /** 行き先を選ぶ・行程を見るあいだは、借りる／返すの切り替えは効かないので出さない。 */
  readonly shows_intent: boolean;
  /** ポートと行程の間は、一覧を出さない。 */
  readonly shows_list: boolean;
  readonly is_list_open: boolean;
  readonly other_lang_url: string;
  readonly onIntent: (intent: Intent) => void;
  readonly onLocate: () => void;
  readonly onList: () => void;
};

export const TopBar = (props: Props) => {
  const { texts } = props;
  return (
    <div className={styles.top}>
      {props.shows_intent ? (
        <IntentSwitch texts={texts} intent={props.intent} onChoose={props.onIntent} />
      ) : null}
      <span className={styles.spacer} />
      <button
        type="button"
        className={styles.round}
        onClick={props.onLocate}
        aria-label={texts.ui.locate}
      >
        <LocateIcon />
      </button>
      {props.shows_list ? <ListButton {...props} /> : null}
      <LangLink texts={texts} url={props.other_lang_url} />
    </div>
  );
};

const ListButton = ({ texts, is_list_open, onList }: Props) => (
  <button
    type="button"
    className={`${styles.round} ${styles.listButton}`}
    onClick={onList}
    aria-label={texts.ui.list}
    aria-expanded={is_list_open}
    aria-controls={LIST_ID}
  >
    <ListIcon />
  </button>
);

/** もう片方の言語へ。**どちらの言語の人にも読めるように、行き先の言葉で書く。** */
const LangLink = ({ texts, url }: { readonly texts: Texts; readonly url: string }) => {
  const other = texts.copy.lang === "ja" ? "en" : "ja";
  return (
    <a
      className={styles.pillLink}
      href={url}
      hrefLang={other}
      lang={other}
      aria-label={texts.ui.other_lang}
    >
      {other === "en" ? "EN" : "日本語"}
    </a>
  );
};
