"use client";
import type { Chance, Intent } from "@/lib/map/chance";
import { clockText } from "@/lib/map/clock";
import type { Texts } from "@/lib/map/copies";
import { BAND_COLORS } from "@/lib/map/pin-images";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly intent: Intent;
  readonly points: readonly Chance[];
  /** 大きな字が話している棒の時刻。 */
  readonly shown: Date | null;
  /** 地図で選んだ時刻の点線を引く所（この番号の棒と、次の棒のあいだ）。 */
  readonly mark_index: number | null;
  readonly onTap: (point: Chance) => void;
};

/** 0% でも、棒が在ると分かる高さ。 */
const MIN_BAR_PERCENT = 2;

/**
 * 予測のある時刻ごとの棒。**線でつながない**（棒のない時刻は予測していない。W7 プラン §10.3）。
 * 高さは 0〜100% に固定する——自動にすると、5% の差が崖に見える。
 */
export const ForecastBars = ({ texts, intent, points, shown, mark_index, onTap }: Props) => (
  <div className={styles.bars} role="group" aria-label={texts.ui.bars_label}>
    {points.map((point, index) => (
      <Bar
        key={point.arrival.getTime()}
        texts={texts}
        intent={intent}
        point={point}
        is_shown={shown?.getTime() === point.arrival.getTime()}
        is_marked={index === mark_index}
        onTap={() => onTap(point)}
      />
    ))}
  </div>
);

type BarProps = {
  readonly texts: Texts;
  readonly intent: Intent;
  readonly point: Chance;
  readonly is_shown: boolean;
  readonly is_marked: boolean;
  readonly onTap: () => void;
};

const Bar = ({ texts, intent, point, is_shown, is_marked, onTap }: BarProps) => {
  const { copy } = texts;
  const clock = clockText(point.arrival);
  const spoken = [copy.arrival(clock), copy.chance(intent, point.percent), copy.band[point.band]];
  return (
    <button
      type="button"
      className={`${styles.bar} ${is_shown ? styles.barShown : ""} ${is_marked ? styles.barMarked : ""}`}
      aria-pressed={is_shown}
      aria-label={spoken.join(copy.lang === "ja" ? "、" : ", ")}
      onClick={onTap}
    >
      <span className={styles.barPlot}>
        <span className={styles.barPercent}>{point.percent}%</span>
        <span
          className={styles.barFill}
          style={{
            height: `${Math.max(point.percent, MIN_BAR_PERCENT)}%`,
            background: BAND_COLORS[point.band].fill,
          }}
        />
      </span>
      <span className={styles.barClock}>{clock}</span>
    </button>
  );
};
