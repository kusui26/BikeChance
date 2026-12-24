import { describe, expect, it } from "vitest";
import { makeTrend, movedCell } from "./trend";

const day = (date: string) => ({
  date,
  dow_type: "weekday" as const,
  p_bike: Array.from({ length: 24 }, () => 0.9),
  p_dock: Array.from({ length: 24 }, () => 0.2),
});
const NOW = new Date("2026-12-24T14:10:00Z"); // 日本時間の 23:10
const view = makeTrend(
  { profile_date: "2026-12-23", days: [day("2026-12-24"), day("2026-12-25")] },
  "borrow",
  NOW,
);

describe("ふだんの傾向を、矢印のキーで動く", () => {
  const move = (date: string, hour: number, key: string) =>
    view === null ? null : movedCell(view, { date, hour }, key);

  it("左右で時間、上下で日が変わる", () => {
    expect(move("2026-12-24", 10, "ArrowRight")).toEqual({ date: "2026-12-24", hour: 11 });
    expect(move("2026-12-24", 10, "ArrowLeft")).toEqual({ date: "2026-12-24", hour: 9 });
    expect(move("2026-12-24", 10, "ArrowDown")).toEqual({ date: "2026-12-25", hour: 10 });
    expect(move("2026-12-25", 10, "ArrowUp")).toEqual({ date: "2026-12-24", hour: 10 });
  });

  it("端では止まる（反対側へ回らない）", () => {
    expect(move("2026-12-24", 0, "ArrowLeft")).toEqual({ date: "2026-12-24", hour: 0 });
    expect(move("2026-12-24", 23, "ArrowRight")).toEqual({ date: "2026-12-24", hour: 23 });
    expect(move("2026-12-24", 5, "ArrowUp")).toEqual({ date: "2026-12-24", hour: 5 });
    expect(move("2026-12-25", 5, "ArrowDown")).toEqual({ date: "2026-12-25", hour: 5 });
  });

  it("ほかのキーは、何もしない（ブラウザに任せる）", () => {
    expect(move("2026-12-24", 10, "Tab")).toBeNull();
    expect(move("2026-12-24", 10, "Enter")).toBeNull();
  });

  it("開いたときは、いまの時間（日本時間）から動く", () => {
    expect(view?.current).toEqual({ date: "2026-12-24", hour: 23 });
  });
});
