/** 地図のページの題と説明（検索と、URL を貼ったときの表示）。 */
import type { Metadata, Viewport } from "next";
import type { Lang } from "./copy";

const LANGUAGE_URLS = { ja: "/map", en: "/en/map" } as const satisfies Record<Lang, string>;

const metadataOf = (lang: Lang, title: string, description: string): Metadata => ({
  title,
  description,
  alternates: { canonical: LANGUAGE_URLS[lang], languages: LANGUAGE_URLS },
  openGraph: { title: `${title} | BikeChance`, description, url: LANGUAGE_URLS[lang] },
});

export const MAP_METADATA: Readonly<Record<Lang, Metadata>> = {
  ja: metadataOf(
    "ja",
    "シェアサイクルの予報地図",
    "着いたときに、自転車を借りられる・返せる確率を地図で見られます。3 時間先まで、5 分ごとに更新。",
  ),
  en: metadataOf(
    "en",
    "Bike share forecast map",
    "The chance of finding a bike or a free space at the moment you arrive, up to 3 hours ahead, for bike share stations in Japan.",
  ),
};

/** `cover` は、横に持ったときに切り欠きの脇まで地図を敷くため（余白は CSS が取る）。 */
export const MAP_VIEWPORT: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#ffffff",
};
