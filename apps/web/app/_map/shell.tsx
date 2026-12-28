/** 動き始めるまでの枠。**サーバーが描くのはここまで**（時刻と地図は、ブラウザが描く）。 */
import type { Texts } from "@/lib/map/copies";
import { Brand } from "./brand";
import styles from "./map.module.css";

export const Shell = ({ texts }: { readonly texts: Texts }) => (
  <main className={styles.app} lang={texts.copy.lang}>
    <div className={styles.overlay}>
      <div className={styles.sheet}>
        <Brand texts={texts} />
        <p className={styles.shellNote}>{texts.ui.loading}</p>
        {/* 古いブラウザでは動き始めない。CSS だけで、10 秒たったら出す */}
        <p className={styles.shellSlow}>{texts.ui.slow_start}</p>
        <noscript>{texts.ui.needs_script}</noscript>
      </div>
    </div>
  </main>
);
