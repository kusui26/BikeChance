import { PageLink } from "./page-link";
import { NAV_STYLE } from "./styles";

/** 頁の行き来（W10-07）。App Store Connect に入れるのは `/support` と `/privacy`。 */
const SITE_LINKS = [
  { label: "BikeChance について", href: "/" },
  { label: "ブラウザで使う", href: "/map" },
  { label: "使い方", href: "/guide" },
  { label: "サポート", href: "/support" },
  { label: "プライバシーポリシー", href: "/privacy" },
] as const;

export const SiteLinks = () => (
  <nav aria-label="このサイトのページ" style={NAV_STYLE}>
    {SITE_LINKS.map((link) => (
      <PageLink key={link.href} href={link.href}>
        {link.label}
      </PageLink>
    ))}
  </nav>
);
