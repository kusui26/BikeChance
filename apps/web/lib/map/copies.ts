/** 言葉を言語で選ぶ所と、失敗の言い方（D-61）。 */
import type { Copy, Lang } from "./copy";
import { EN } from "./copy-en";
import { JA } from "./copy-ja";
import { UI, type UiCopy } from "./ui-copy";
import type { V1Failure } from "./v1-fetch";

export type Texts = { readonly copy: Copy; readonly ui: UiCopy };

const TEXTS: Readonly<Record<Lang, Texts>> = {
  ja: { copy: JA, ui: UI.ja },
  en: { copy: EN, ui: UI.en },
};

export const textsOf = (lang: Lang): Texts => TEXTS[lang];

/**
 * 失敗の 1 行。**断られた理由はそのまま出す**——「通信に失敗しました」に畳むと、直し方が
 * 分からなくなる。サーバーの理由は日本語なので、英語では種類ごとの訳を出す。
 */
export const failureText = (failure: V1Failure, { copy, ui }: Texts): string => {
  if (failure.kind !== "server") return ui.failure[failure.kind];
  if (copy.lang === "ja" && failure.detail !== null) return failure.detail;
  return ui.refusal[failure.code ?? ""] ?? ui.failure.server;
};
