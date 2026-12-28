import { describe, expect, it } from "vitest";
import { nextAnnounced, startAnnouncing, type Announced, type Announcement } from "./announcement";

/** 画面が描き直されるように、落ち着くまで進める。 */
const settle = (held: Announced, now: Announcement): Announced => {
  const next = nextAnnounced(held, now);
  return next === held ? held : settle(next, now);
};
const run = (start: Announced, steps: readonly Announcement[]): readonly string[] =>
  steps.reduce<{ readonly held: Announced; readonly said: readonly string[] }>(
    ({ held, said }, now) => {
      const next = settle(held, now);
      return { held: next, said: [...said, next.said] };
    },
    { held: start, said: [] },
  ).said;

const time = (trigger: string, text: string | null): Announcement => ({
  trigger,
  text,
  is_async: true,
});

describe("読み上げの知らせ", () => {
  it("**選び直した直後の、前の答えは言わない**。新しい答えが届いたら 1 度だけ言う", () => {
    const steps = [
      time("30", "20:51 に着いたら"),
      time("60", "20:51 に着いたら"),
      time("60", null),
      time("60", "21:21 に着いたら"),
      time("60", "21:22 に着いたら"),
    ];
    expect(run(startAnnouncing("30", false), steps)).toEqual([
      "",
      "",
      "",
      "21:21 に着いたら",
      "21:21 に着いたら",
    ]);
  });

  it("行程の答えは、開いたときの 1 回も言う", () => {
    const steps = [time("a@5", null), time("a@5", "95%"), time("a@5", "90%")];
    expect(run(startAnnouncing("a@5", true), steps)).toEqual(["", "95%", "95%"]);
  });

  it("通信を待たないもの（行き先の候補）は、その場で言う", () => {
    const pick = (trigger: string, text: string | null) => ({ trigger, text, is_async: false });
    const steps = [pick("", null), pick("1", "ポート A"), pick("2", "ポート B")];
    expect(run(startAnnouncing("", false), steps)).toEqual(["", "ポート A", "ポート B"]);
  });
});
