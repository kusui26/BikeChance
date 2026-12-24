import { APP_STORE_URL, MIN_IOS_MAJOR } from "@/lib/site/app-store";
import styles from "./site.module.css";

/** App Store へのボタンと、動く条件。 */
export const StoreLink = () => (
  <a className={styles.store} href={APP_STORE_URL}>
    App Store で入手
  </a>
);

export const StoreNote = () => (
  <p className={styles.note}>
    無料・会員登録なし。アプリは iOS {MIN_IOS_MAJOR} 以上の iPhone で使えます。
  </p>
);
