import type { Shot } from "@/lib/site/landing";
import styles from "./site.module.css";

type Props = {
  readonly shot: Shot;
  /** はじめの画面に入る 1 枚だけ、遅らせずに読む。 */
  readonly eager?: boolean;
};

/**
 * アプリの画面の写し。**大きさを合わせた WebP をそのまま配る**——Next の画像の変換は
 * 使った回数で費用がかかるので通さない。
 */
export const PhoneShot = ({ shot, eager = false }: Props) => (
  <div className={shot.height > shot.width ? styles.phone : styles.strip}>
    <img
      className={styles.shot}
      src={shot.src}
      alt={shot.alt}
      width={shot.width}
      height={shot.height}
      loading={eager ? "eager" : "lazy"}
      decoding="async"
    />
  </div>
);
