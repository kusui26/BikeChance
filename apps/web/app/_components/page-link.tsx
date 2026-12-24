import Link from "next/link";
import type { ReactNode } from "react";

/** ブラウザ版のページ（`/map`・`/en/map`）。 */
const MAP_PAGE = /^\/(en\/)?map$/;

type Props = { readonly href: string; readonly children: ReactNode };

/**
 * サイトの中は `Link`、外は素の `a`。**ブラウザ版も素の `a`**——`Link` は、見えただけで先のページを
 * 読み始めるので、地図を使わない人にも部品を送ってしまう。守りのヘッダ（CSP）も、開き直して付く。
 */
export const PageLink = ({ href, children }: Props) =>
  href.startsWith("/") && !MAP_PAGE.test(href) ? (
    <Link href={href}>{children}</Link>
  ) : (
    <a href={href}>{children}</a>
  );
