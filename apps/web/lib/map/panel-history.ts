/**
 * 選んでいるもの（借りる・返す、着く時刻、開いている欄）を、ブラウザの履歴と URL にそろえる（D-61）。
 *
 * **「戻る」で 1 つずつ閉じる**（スマートフォンの人は「戻る」で閉じようとする）。欄を重ねるときだけ
 * 履歴を積み、差し替えるだけなら積まない。欄の中身は、履歴の番号ごとに**この画面の中に**持つ——
 * 「進む」でも同じ欄が開く。開き直したページでは中身が無いので、URL のポートだけを開く。
 *
 * 画面にも `window` にも触らない（触る口は `HistoryPort` で受け取る）。
 */
import type { ArrivalStop } from "./arrival";
import type { Intent } from "./chance";
import type { Panels } from "./panels";
import { formatHash, parseHash, type PortRef } from "./url-state";

export type Choice = {
  readonly intent: Intent;
  readonly stop_min: ArrivalStop;
  readonly panels: Panels;
};

type EntryState = Readonly<Record<string, number>>;

export type HistoryPort = {
  readonly state: () => unknown;
  readonly hash: () => string;
  readonly push: (state: EntryState, hash: string) => void;
  readonly replace: (state: EntryState, hash: string) => void;
};

export type PanelHistory = {
  /** ページを開いたとき（再読み込みを含む）。 */
  readonly start: () => Choice;
  readonly save: (next: Choice, previous: Choice) => void;
  /** 「戻る」「進む」のとき。**借りる・返すと時刻は、いまの選び方のまま**にする。 */
  readonly restore: (held: Choice) => Choice;
  /** 1 つ前が、この画面で積んだものか。**違えば「戻る」でサイトの外へ出てしまう。** */
  readonly canGoBack: () => boolean;
};

const ENTRY_KEY = "map_entry";

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

/** 履歴の番号。この画面が書く前は 0。 */
const entryOf = (state: unknown): number => {
  const entry = isRecord(state) ? state[ENTRY_KEY] : undefined;
  return typeof entry === "number" ? entry : 0;
};

/** URL に書くポート（行き先を選ぶ間も、行程を見る間も、出発のポート）。 */
const portOf = (panels: Panels): PortRef | null => {
  const [first] = panels;
  return first?.kind === "port" ? first.port : null;
};

const hashOf = (choice: Choice): string => formatHash({ ...choice, port: portOf(choice.panels) });

export const choiceFromHash = (hash: string): Choice => {
  const { intent, stop_min, port } = parseHash(hash);
  return { intent, stop_min, panels: port === null ? [] : [{ kind: "port", port }] };
};

export const createPanelHistory = (history: HistoryPort): PanelHistory => {
  const stacks = new Map<number, Panels>();
  const current = (): number => entryOf(history.state());

  const start = (): Choice => {
    const opened = choiceFromHash(history.hash());
    stacks.set(current(), opened.panels);
    return opened;
  };

  const save = (next: Choice, previous: Choice): void => {
    const isDeeper = next.panels.length > previous.panels.length;
    const entry = isDeeper ? current() + 1 : current();
    stacks.set(entry, next.panels);
    const write = isDeeper ? history.push : history.replace;
    write({ [ENTRY_KEY]: entry }, hashOf(next));
  };

  /** URL を手で書き換えたとき（人から届いた URL を貼ったとき）。**新しい 1 枚として数える**。 */
  const openPasted = (): Choice => {
    const opened = choiceFromHash(history.hash());
    const entry = Math.max(...stacks.keys()) + 1;
    stacks.set(entry, opened.panels);
    history.replace({ [ENTRY_KEY]: entry }, hashOf(opened));
    return opened;
  };

  const restore = (held: Choice): Choice => {
    // 状態の無い移動は、URL を手で書き換えたとき。開いたときと同じに読む
    if (history.state() === null) return openPasted();
    const panels = stacks.get(current()) ?? choiceFromHash(history.hash()).panels;
    const next = { ...held, panels };
    stacks.set(current(), panels);
    history.replace({ [ENTRY_KEY]: current() }, hashOf(next));
    return next;
  };

  return { start, save, restore, canGoBack: () => stacks.has(current() - 1) };
};
