"use client";
import type { FeedStatus, StationCurrent } from "@bikechance/shared";
import type { Texts } from "@/lib/map/copies";
import { countView, freshnessOf } from "@/lib/map/station-view";
import { Announcer } from "./announcer";
import { CountText, FreshnessText } from "./chance-text";
import { PanelFrame } from "./panel-frame";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly candidate: StationCurrent | null;
  readonly feed: FeedStatus | undefined;
  readonly now: Date;
  readonly onDecide: () => void;
  readonly onAbout: () => void;
  readonly onClose: () => void;
};

const MARKS = [
  { key: "can_return", fill: "#17803f", mark: "✓" },
  { key: "cannot_return", fill: "#d3291f", mark: "×" },
  { key: "unknown_return", fill: "#6b7280", mark: "?" },
] as const;

/**
 * 行き先を選ぶ。**決まるのは「このポートに返す」のボタンだけ**（ピンの押し間違いでは決まらない）。
 * 色は「いま返せるか」だけで、確率は塗らない——着く時刻は、選んだポートで変わる（D-58）。
 */
export const DestinationPanel = (props: Props) => {
  const { texts, candidate, feed } = props;
  const service = feed === undefined ? "" : texts.copy.service(feed);
  return (
    <PanelFrame texts={texts} title={texts.ui.choose_destination} onClose={props.onClose}>
      <p className={styles.fine}>
        {texts.ui.choose_destination_note(service)} {/* 出典への道は、どの欄からも切らさない */}
        <button type="button" className={styles.link} onClick={props.onAbout}>
          {texts.ui.about}
        </button>
      </p>
      <ul className={styles.legend}>
        {MARKS.map(({ key, fill, mark }) => (
          <li key={key}>
            <i className={styles.legendMark} style={{ background: fill }}>
              {mark}
            </i>
            {texts.ui[key]}
          </li>
        ))}
      </ul>
      <Announcer
        trigger={candidate?.station_id ?? ""}
        text={candidate === null ? null : spokenOf(props, candidate)}
      />
      {candidate === null ? null : <Candidate {...props} candidate={candidate} />}
      <button
        type="button"
        className={styles.primary}
        disabled={candidate === null}
        onClick={props.onDecide}
      >
        {texts.ui.return_here}
      </button>
    </PanelFrame>
  );
};

/** 「東京国際フォーラム、返せる 6 台」 */
const spokenOf = ({ texts, feed, now }: Props, candidate: StationCurrent): string => {
  const view = countView(candidate, "return", freshnessOf(candidate, feed, now));
  const { value, unit } = texts.copy.count(view.count);
  const count = `${texts.copy.count_title.return} ${value}${unit ?? ""}`;
  return `${candidate.name ?? texts.copy.unnamed} ${count}`;
};

const Candidate = ({
  texts,
  candidate,
  feed,
  now,
}: Props & { readonly candidate: StationCurrent }) => {
  const freshness = freshnessOf(candidate, feed, now);
  return (
    <div className={styles.candidate}>
      <b>{candidate.name ?? texts.copy.unnamed}</b>
      <p>
        <CountText texts={texts} view={countView(candidate, "return", freshness)} />
        <FreshnessText texts={texts} freshness={freshness} />
      </p>
    </div>
  );
};
