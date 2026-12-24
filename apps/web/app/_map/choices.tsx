"use client";
/** 1 つを選ぶ部品（借りる・返す、時刻の目盛り、出発）。**どれも素のラジオボタン**なので、矢印のキーで動く。 */
import type { ReactNode } from "react";
import type { Texts } from "@/lib/map/copies";
import {
  ARRIVAL_STOPS_MIN,
  DEPARTURE_STOPS_MIN,
  type ArrivalStop,
  type DepartureStop,
} from "@/lib/map/arrival";
import { INTENTS, type Intent } from "@/lib/map/chance";
import styles from "./map.module.css";

type RadioProps = {
  readonly name: string;
  readonly className: string | undefined;
  readonly is_checked: boolean;
  readonly label: string;
  readonly onChoose: () => void;
  readonly children: ReactNode;
};

const Radio = ({ name, className, is_checked, label, onChoose, children }: RadioProps) => (
  <label className={className}>
    <input
      type="radio"
      name={name}
      className={styles.hiddenInput}
      checked={is_checked}
      onChange={onChoose}
      aria-label={label}
    />
    {children}
  </label>
);

type IntentProps = {
  readonly texts: Texts;
  readonly intent: Intent;
  readonly onChoose: (intent: Intent) => void;
};

export const IntentSwitch = ({ texts, intent, onChoose }: IntentProps) => (
  <fieldset className={styles.segments}>
    <legend className={styles.srOnly}>{texts.ui.choose_intent}</legend>
    {INTENTS.map((one) => (
      <Radio
        key={one}
        name="intent"
        className={styles.segment}
        is_checked={one === intent}
        label={texts.copy.intent[one]}
        onChoose={() => onChoose(one)}
      >
        <span>{texts.copy.intent[one]}</span>
      </Radio>
    ))}
  </fieldset>
);

type TimeBarProps = {
  readonly texts: Texts;
  readonly stop_min: ArrivalStop;
  readonly onChoose: (stop: ArrivalStop) => void;
};

/** 着く時刻の目盛り。**間は等しくない**ので、目盛りの下に必ず時間を書く。 */
export const TimeBar = ({ texts, stop_min, onChoose }: TimeBarProps) => {
  const index = ARRIVAL_STOPS_MIN.indexOf(stop_min);
  const filled = (index / (ARRIVAL_STOPS_MIN.length - 1)) * 100;
  return (
    <fieldset className={styles.timeBar}>
      <legend className={styles.srOnly}>{texts.ui.choose_arrival}</legend>
      <div className={styles.track} aria-hidden="true">
        <div className={styles.trackFilled} style={{ width: `${filled}%` }} />
      </div>
      {ARRIVAL_STOPS_MIN.map((stop, i) => (
        <Radio
          key={stop}
          name="arrival"
          className={`${styles.stop} ${i <= index ? styles.stopPassed : ""}`}
          is_checked={stop === stop_min}
          label={texts.ui.in_minutes(stop)}
          onChoose={() => onChoose(stop)}
        >
          <span className={styles.stopDot} />
          <span className={styles.stopLabel}>{texts.ui.stop(stop)}</span>
        </Radio>
      ))}
    </fieldset>
  );
};

type DepartureProps = {
  readonly texts: Texts;
  readonly departure_min: DepartureStop;
  readonly onChoose: (stop: DepartureStop) => void;
};

export const DepartureChoice = ({ texts, departure_min, onChoose }: DepartureProps) => (
  <fieldset className={styles.departures}>
    <legend className={styles.sectionTitle}>{texts.ui.choose_departure}</legend>
    <div className={styles.departureRow}>
      {DEPARTURE_STOPS_MIN.map((stop) => (
        <Radio
          key={stop}
          name="departure"
          className={styles.segment}
          is_checked={stop === departure_min}
          label={texts.ui.in_minutes(stop)}
          onChoose={() => onChoose(stop)}
        >
          <span>{texts.ui.in_minutes(stop)}</span>
        </Radio>
      ))}
    </div>
  </fieldset>
);
