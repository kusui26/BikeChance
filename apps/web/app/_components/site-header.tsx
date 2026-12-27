import Link from "next/link";
import styles from "./site.module.css";

/** 最初のページと使い方のページの、いちばん上の段。 */
export const SiteHeader = () => (
  <header className={styles.header}>
    <Link href="/" className={styles.brand}>
      BikeChance
    </Link>
    <nav aria-label="おもなページ" className={styles.headerLinks}>
      <Link href="/guide">使い方</Link>
      <Link href="/support">サポート</Link>
    </nav>
  </header>
);
