import styles from "./site.module.css";

/** ブラウザ版（`/map`。D-61）へのボタン。**地図の画面は別の作りなので、素のリンクで開く。** */
export const WebLink = ({ lang = "ja" }: { readonly lang?: "ja" | "en" }) =>
  lang === "ja" ? (
    <a className={styles.web} href="/map">
      ブラウザで使う
    </a>
  ) : (
    <a className={styles.web} href="/en/map" hrefLang="en">
      Open the web version in English
    </a>
  );
