/** 「データについて」の、Web アプリだけの文（出典そのものは `@bikechance/shared` の共有の文）。 */
import type { Lang } from "./copy";

type AboutCopy = {
  readonly paragraphs: readonly string[];
  readonly credits_title: string;
  readonly map_title: string;
  readonly links_title: string;
  readonly app: string;
  readonly pages: readonly { readonly href: string; readonly label: string }[];
};

export const ABOUT: Readonly<Record<Lang, AboutCopy>> = {
  ja: {
    paragraphs: [
      "BikeChance は、シェアサイクルのポートに着いたとき、自転車を借りられる・返せる確率を、降水確率のように知らせます。確率は 5 分ごとに作り直しています。",
      "各事業者の公式のサービスではありません。予約や、借りる・返す手続きは、各事業者のアプリをお使いください。",
    ],
    credits_title: "データの出典",
    map_title: "地図の出典",
    links_title: "BikeChance のページ",
    app: "iPhone アプリ（App Store）",
    pages: [
      { href: "/", label: "BikeChance について" },
      { href: "/guide", label: "使い方" },
      { href: "/support", label: "サポート" },
      { href: "/privacy", label: "プライバシーポリシー" },
    ],
  },
  en: {
    paragraphs: [
      "BikeChance shows, like a chance of rain, the chance of finding a bike or a free space at the moment you arrive at a bike share station in Japan. It covers HELLO CYCLING and NOLL (docomo bike share). Forecasts are renewed every 5 minutes. All times are in Japan time (JST).",
      "This is not an official service of the operators. Please use their own apps to reserve, unlock or return a bike, and do not ask them about this site. For questions, write to the address below.",
      "Station names and the notices below are in Japanese.",
    ],
    credits_title: "Data sources",
    map_title: "Map sources",
    links_title: "BikeChance pages",
    app: "iPhone app (App Store, in Japanese)",
    pages: [
      { href: "/", label: "About BikeChance (Japanese)" },
      { href: "/guide", label: "Guide (with an English summary)" },
      { href: "/support", label: "Support (Japanese)" },
      { href: "/privacy", label: "Privacy policy (Japanese)" },
    ],
  },
};
