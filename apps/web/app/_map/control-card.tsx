"use client";
import type { ArrivalStop } from "@/lib/map/arrival";
import type { Band } from "@/lib/map/chance";
import { clockText } from "@/lib/map/clock";
import type { Texts } from "@/lib/map/copies";
import { BAND_COLORS } from "@/lib/map/pin-images";
import { Announcer } from "./announcer";
import { TimeBar } from "./choices";
import { PauseIcon, PlayIcon } from "./icons";
import styles from "./map.module.css";

const BANDS: readonly Band[] = ["high", "medium", "low"];

type Props = {
  readonly texts: Texts;
  readonly stop_min: ArrivalStop;
  /**
   * **いま地図に出ている数字**が指している時刻と、その何分先か。まだ無ければ null。
   * 目盛りを替えた直後は、届くまで前の時刻のまま（見出しと数字を食い違わせない）。
   */
  readonly arrival: Date | null;
  readonly in_min: number | null;
  readonly basis: Date | null;
  /** 取り直せずにいて、「30 分後」がもう合わない。 */
  readonly is_old: boolean;
  readonly is_playing: boolean;
  /** 選んだ時刻の数字が、まだ届いていない。 */
  readonly is_loading: boolean;
  /** 確率の数字が出ているか。広く見たときの数字は**ポートの数**なので、「%」と書かず、再生もしない。 */
  readonly shows_numbers: boolean;
  readonly onStop: (stop: ArrivalStop) => void;
  readonly onPlay: () => void;
  readonly onAbout: () => void;
};

/** 着く時刻を選ぶ欄。**数字がいつの話かを、いつも大きな字で言う。** */
export const ControlCard = (props: Props) => {
  const { texts, stop_min, arrival, in_min, basis } = props;
  return (
    <div className={styles.controls}>
      <div className={styles.whenRow}>
        <h2 className={styles.when}>
          {arrival === null ? (
            texts.ui.when_unknown(stop_min)
          ) : (
            <>
              {texts.ui.when(clockText(arrival))}
              {props.is_old || in_min === null ? null : (
                <small>{texts.ui.in_minutes(in_min)}</small>
              )}
            </>
          )}
        </h2>
        <PlayButton
          texts={texts}
          is_playing={props.is_playing}
          can_play={props.shows_numbers}
          onPlay={props.onPlay}
        />
      </div>
      <Announcer trigger={`${stop_min}`} text={spokenOf(props)} is_async />
      <TimeBar texts={texts} stop_min={stop_min} onChoose={props.onStop} />
      <Legend texts={texts} />
      <p className={styles.fine}>
        {basis === null ? null : (
          <span className={styles.basis}>{texts.copy.basis(clockText(basis))}</span>
        )}
        {props.shows_numbers ? <span>{texts.ui.numbers_note}</span> : null}
        <button type="button" className={styles.link} onClick={props.onAbout}>
          {texts.ui.about}
        </button>
      </p>
    </div>
  );
};

/** 選び直した時刻の数字が届いたら言う。再生のあいだは言わない（1 秒ごとに割り込まない）。 */
const spokenOf = ({ texts, arrival, in_min, is_loading, is_playing }: Props): string | null =>
  arrival === null || in_min === null || is_loading || is_playing
    ? null
    : `${texts.ui.when(clockText(arrival))} ${texts.ui.in_minutes(in_min)}`;

const PlayButton = ({
  texts,
  is_playing,
  can_play,
  onPlay,
}: Pick<Props, "texts" | "is_playing" | "onPlay"> & { readonly can_play: boolean }) => (
  <button
    type="button"
    className={styles.play}
    disabled={!can_play}
    onClick={onPlay}
    title={texts.ui.play_hint}
  >
    {is_playing ? <PauseIcon /> : <PlayIcon />}
    {is_playing ? texts.ui.pause : texts.ui.play}
  </button>
);

const Legend = ({ texts }: { readonly texts: Texts }) => (
  <ul className={styles.legend}>
    {BANDS.map((band) => (
      <li key={band}>
        <i style={{ background: BAND_COLORS[band].fill }} />
        {texts.copy.band[band]}
      </li>
    ))}
  </ul>
);
