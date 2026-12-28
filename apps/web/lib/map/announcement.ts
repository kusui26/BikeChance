/** 読み上げの知らせを、いつ言うか。**利用者が選び直したときに、答えがそろってから 1 度だけ**言う。 */

export type Announced = {
  readonly trigger: string | null;
  readonly is_waiting: boolean;
  /** 選び直したときに出ていた、前の答え。 */
  readonly stale: string | null;
  readonly said: string;
};

export type Announcement = {
  /** 利用者が選んでいるもの。 */
  readonly trigger: string;
  /** 言う字。まだ決まらない間は null。 */
  readonly text: string | null;
  /** 通信の答えを待つか。**選び直した直後の `text` は、まだ前の答え**なので、変わるのを待って言う。 */
  readonly is_async: boolean;
};

/** `says_first` なら、開いたときの分も言う。 */
export const startAnnouncing = (trigger: string, says_first: boolean): Announced => ({
  trigger: says_first ? null : trigger,
  is_waiting: false,
  stale: null,
  said: "",
});

/** 変わらなければ、同じものを返す。 */
export const nextAnnounced = (held: Announced, now: Announcement): Announced => {
  if (held.trigger !== now.trigger) {
    const { trigger, text, is_async } = now;
    return { ...held, trigger, is_waiting: true, stale: is_async ? text : null };
  }
  const isReady = held.is_waiting && now.text !== null && now.text !== held.stale;
  return isReady ? { ...held, is_waiting: false, said: now.text } : held;
};
