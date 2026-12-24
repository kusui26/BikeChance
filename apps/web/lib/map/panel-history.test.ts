import { describe, expect, it } from "vitest";
import { createPanelHistory, type Choice, type HistoryPort } from "./panel-history";
import { openPort, trimTo } from "./panels";

const PORT = { system_id: "docomo-cycle", station_id: "10023" } as const;
const OTHER = { system_id: "hellocycling", station_id: "5" } as const;

/** ブラウザの履歴のまね（Next.js が入れる自分の印も、一緒に持つ）。 */
const fakeHistory = (hash = "") => {
  const entries: { state: unknown; hash: string }[] = [{ state: { __NA: true }, hash }];
  const at = { index: 0 };
  const here = () => entries[at.index] ?? { state: null, hash: "" };
  const port: HistoryPort = {
    state: () => here().state,
    hash: () => here().hash,
    push: (state, next) => {
      entries.splice(at.index + 1);
      entries.push({ state: { __NA: true, ...state }, hash: next });
      at.index += 1;
    },
    replace: (state, next) => {
      entries[at.index] = { state: { __NA: true, ...state }, hash: next };
    },
  };
  const go = (steps: number) => {
    at.index += steps;
  };
  return { port, go, here, entries, at };
};

const open = (hash = "") => {
  const browser = fakeHistory(hash);
  const history = createPanelHistory(browser.port);
  return { browser, history, first: history.start() };
};

const withPort = (choice: Choice, port: typeof PORT | typeof OTHER): Choice => ({
  ...choice,
  panels: openPort(choice.panels, port),
});

describe("panel history", () => {
  it("何も書いていない URL は、はじめの選び方で開く", () => {
    const { first, history } = open();
    expect(first).toEqual({ intent: "borrow", stop_min: 30, panels: [] });
    expect(history.canGoBack()).toBe(false);
  });

  it("**ポートを開いて「戻る」と閉じ、「進む」でまた開く**", () => {
    const { first, history, browser } = open();
    const opened = withPort(first, PORT);
    history.save(opened, first);
    expect(browser.here().hash).toBe("#port=docomo-cycle/10023");
    expect(history.canGoBack()).toBe(true);
    browser.go(-1);
    expect(history.restore(opened).panels).toEqual([]);
    browser.go(1);
    expect(history.restore(first).panels).toEqual(opened.panels);
  });

  it("別のポートに差し替えても、履歴は増えない（1 回の「戻る」で閉じる）", () => {
    const { first, history, browser } = open();
    const opened = withPort(first, PORT);
    history.save(opened, first);
    const replaced = withPort(opened, OTHER);
    history.save(replaced, opened);
    expect(browser.entries).toHaveLength(2);
    browser.go(-1);
    expect(history.restore(replaced).panels).toEqual([]);
  });

  it("戻っても、時刻と「返す」はいまの選び方のまま（URL もそろえる）", () => {
    const { first, history, browser } = open();
    const opened = withPort(first, PORT);
    history.save(opened, first);
    const changed: Choice = { ...opened, intent: "return", stop_min: 60 };
    history.save(changed, opened);
    browser.go(-1);
    expect(history.restore(changed)).toEqual({ intent: "return", stop_min: 60, panels: [] });
    expect(browser.here().hash).toBe("#in=60&go=return");
  });

  it("**人から送られた URL で開いたポートは、「閉じる」でサイトの外へ出ない**", () => {
    const { first, history, browser } = open("#port=docomo-cycle/10023&in=60");
    expect(first.panels).toEqual([{ kind: "port", port: PORT }]);
    expect(history.canGoBack()).toBe(false);
    history.save({ ...first, panels: trimTo(first.panels, 0) }, first);
    expect(browser.entries).toHaveLength(1);
    expect(browser.here().hash).toBe("#in=60");
  });

  it("開き直したページでは、中身を持たない履歴は URL のポートだけを開く", () => {
    const { first, history, browser } = open();
    const opened = withPort(first, PORT);
    history.save(opened, first);
    const reloaded = createPanelHistory(browser.port);
    expect(reloaded.start().panels).toEqual([{ kind: "port", port: PORT }]);
    expect(reloaded.canGoBack()).toBe(false);
    browser.go(-1);
    expect(reloaded.restore(opened).panels).toEqual([]);
  });

  it("URL を手で書き換えたら、開いたときと同じに読む", () => {
    const { first, history, browser } = open();
    browser.entries.push({ state: null, hash: "#port=hellocycling/5&go=return" });
    browser.go(1);
    expect(history.restore(first)).toEqual({
      intent: "return",
      stop_min: 30,
      panels: [{ kind: "port", port: OTHER }],
    });
  });

  it("**貼った URL で開いたポートも、「戻る」と「閉じる」で元の画面に戻る**", () => {
    const { first, history, browser } = open();
    browser.entries.push({ state: null, hash: "#port=hellocycling/5" });
    browser.go(1);
    const pasted = history.restore(first);
    expect(pasted.panels).toEqual([{ kind: "port", port: OTHER }]);
    expect(history.canGoBack()).toBe(true);
    browser.go(-1);
    expect(history.restore(pasted).panels).toEqual([]);
  });

  it("ほかの所が書いた状態と混ざっていても読める", () => {
    const { history, first, browser } = open();
    history.save(withPort(first, PORT), first);
    expect(browser.here().state).toMatchObject({ __NA: true, map_entry: 1 });
  });
});
