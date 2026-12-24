"use client";
import type { FeedStatus } from "@bikechance/shared";
import { failureText, type Texts } from "@/lib/map/copies";
import type { LoadState } from "@/lib/map/loader";
import type { ViewportPlan } from "@/lib/map/viewport";
import type { StationsAnswer } from "./use-loader";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly plan: ViewportPlan | null;
  readonly answer: LoadState<StationsAnswer>;
  /** 地図の取り直しのほかに、待っているもの（再生の準備）があるか。 */
  readonly is_preparing: boolean;
  readonly count: number;
  /** 取り直せずにいる予測が、何分前のものか。まだ新しければ null。 */
  readonly old_min: number | null;
  /** 地図の印が何か。**行程の印は両端と代わりだけ**なので、範囲やポートの数のことは言わない。 */
  readonly mode: "ports" | "destination" | "trip";
  readonly has_map: boolean;
  /** 押したボタンの結果（現在地が使えない・再生できない）。少したつと消える。 */
  readonly notice: string | null;
  readonly onRetry: () => void;
};

const staleNames = (feeds: readonly FeedStatus[], { copy }: Texts): readonly string[] =>
  feeds.filter((feed) => feed.stale).map(copy.service);

/** 範囲の広さと、出ているポートのこと。 */
const areaMessage = ({ texts, plan, answer, count, mode }: Props): string | null => {
  const { ui } = texts;
  if (mode === "trip") return null;
  if (plan?.kind === "too_wide") return ui.zoom_in;
  if (answer.value?.aggregation === "cell") return ui.cells_note[mode];
  return answer.value !== null && count === 0 && !answer.is_loading ? ui.no_ports : null;
};

/** 地図の上に出す 1 行。**いま利用者がすることか、値の読み方に関わることだけ**を、大事な順に。 */
const messageOf = (props: Props): string | null => {
  const { texts, answer, old_min } = props;
  const { ui } = texts;
  if (answer.failure !== null) return failureText(answer.failure, texts);
  if (props.notice !== null) return props.notice;
  if (old_min !== null) return ui.old_answer(old_min);
  const stale = staleNames(answer.value?.feeds ?? [], texts);
  if (stale.length > 0) return ui.feeds_stale(stale);
  return areaMessage(props) ?? (props.has_map ? null : ui.map_unavailable);
};

export const StatusLine = (props: Props) => {
  const { texts, answer, onRetry } = props;
  const message = messageOf(props);
  const canRetry = answer.failure !== null || props.old_min !== null;
  return (
    <div className={styles.status}>
      <div role="status">
        {message === null ? null : (
          <span className={styles.statusPill}>
            {message}
            {canRetry ? (
              <button type="button" className={styles.link} onClick={onRetry}>
                {texts.ui.retry}
              </button>
            ) : null}
          </span>
        )}
      </div>
      {/* 地図を動かすたびに読み上げない。すぐ届くときは、出しもしない（CSS が 0.6 秒待つ） */}
      {message === null && (answer.is_loading || props.is_preparing) ? (
        <span className={`${styles.statusPill} ${styles.statusLoading}`} aria-hidden="true">
          {texts.ui.loading}
        </span>
      ) : null}
    </div>
  );
};
