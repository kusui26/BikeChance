"use client";
import { useState } from "react";
import { nextAnnounced, startAnnouncing } from "@/lib/map/announcement";
import styles from "./map.module.css";

type Props = {
  /** 利用者が選んでいるもの。**これが変わったときだけ、1 度だけ言う。** */
  readonly trigger: string;
  readonly text: string | null;
  readonly is_async?: boolean;
  readonly says_first?: boolean;
};

/**
 * 読み上げにだけ聞こえる知らせ。見えている字は 1 分ごとの取り直しで変わるので、そこに
 * `aria-live` を付けると、毎分しゃべり続ける。
 */
export const Announcer = ({ trigger, text, is_async = false, says_first = false }: Props) => {
  const [held, setHeld] = useState(() => startAnnouncing(trigger, says_first));
  const next = nextAnnounced(held, { trigger, text, is_async });
  if (next !== held) setHeld(next);
  return (
    <p className={styles.srOnly} role="status">
      {next.said}
    </p>
  );
};
