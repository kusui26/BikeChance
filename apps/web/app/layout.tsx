import type { Metadata } from "next";
import type { ReactNode } from "react";
import { SITE_URL } from "@/lib/site/site-url";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  // 下の頁（`/privacy`・`/support`）は「プライバシーポリシー | BikeChance」のように出る
  title: { default: "BikeChance", template: "%s | BikeChance" },
  description: "シェアサイクルのポートに着いたとき、借りられる／返せる確率を表示します。",
};

const RootLayout = ({ children }: { children: ReactNode }) => (
  <html lang="ja">
    <body
      style={{
        margin: 0,
        fontFamily:
          "system-ui, -apple-system, 'Hiragino Kaku Gothic ProN', 'Noto Sans JP', sans-serif",
        lineHeight: 1.7,
        color: "#1a1a1a",
        background: "#fafafa",
        // 出典の長い URL が、狭い画面で横にはみ出さないようにする
        overflowWrap: "anywhere",
      }}
    >
      {children}
    </body>
  </html>
);

export default RootLayout;
