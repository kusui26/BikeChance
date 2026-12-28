/** ページの題。**見える題は広い画面だけ**（狭い画面では、地図と時刻に場所を使う）。 */
import type { Texts } from "@/lib/map/copies";
import styles from "./map.module.css";

export const Brand = ({ texts }: { readonly texts: Texts }) => (
  <>
    <h1 className={styles.srOnly}>BikeChance {texts.ui.page_title}</h1>
    <p className={styles.brand}>
      {/* 別のページ。地図の状態を持ち越さないので、素のリンクでよい */}
      <a href="/">BikeChance</a>
      <small aria-hidden="true">{texts.ui.page_title}</small>
    </p>
  </>
);
