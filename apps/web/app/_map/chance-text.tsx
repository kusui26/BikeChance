/** 確率と台数の、小さな部品。言葉は `lib/map/copy-*.ts` が決める。 */
import type { Chance, Intent } from "@/lib/map/chance";
import { clockText } from "@/lib/map/clock";
import type { Texts } from "@/lib/map/copies";
import { BAND_TEXT_COLORS } from "@/lib/map/pin-images";
import type { CountView, Freshness } from "@/lib/map/station-view";
import styles from "./map.module.css";

type HeadlineProps = {
  readonly texts: Texts;
  readonly chance: Chance;
  readonly intent: Intent;
  readonly is_map_arrival: boolean;
};

/** 大きな字の見通し。**いつの話か → 確率 → 段の言葉**の順。 */
export const ChanceHeadline = ({ texts, chance, intent, is_map_arrival }: HeadlineProps) => (
  <div>
    <p className={styles.headlineWhen}>
      {texts.copy.arrival(clockText(chance.arrival))}
      {is_map_arrival ? <small>{texts.ui.map_arrival}</small> : null}
    </p>
    <p className={styles.headline} style={{ color: BAND_TEXT_COLORS[chance.band] }}>
      {texts.copy.chance(intent, chance.percent)}
    </p>
    <p className={styles.headlineBand}>
      {texts.copy.band[chance.band]}
      {chance.is_reference ? <span className={styles.badge}>{texts.copy.reference}</span> : null}
    </p>
  </div>
);

/** 台数 1 つ。**無彩色で、小さく**（色は確率のためのもの。D-06）。 */
export const CountText = ({ texts, view }: { readonly texts: Texts; readonly view: CountView }) => {
  const { value, unit } = texts.copy.count(view.count);
  return (
    <span className={styles.count}>
      <span className={styles.countTitle}>{texts.copy.count_title[view.intent]}</span>
      <b>{value}</b>
      {unit}
      {view.is_stopped ? (
        <span className={styles.caution}>{texts.copy.stopped[view.intent]}</span>
      ) : null}
    </span>
  );
};

export const FreshnessText = ({
  texts,
  freshness,
}: {
  readonly texts: Texts;
  readonly freshness: Freshness;
}) => (
  <span className={freshness.kind === "fresh" ? styles.observed : styles.observedOld}>
    {texts.copy.freshness(freshness)}
  </span>
);
