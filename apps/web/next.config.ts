import type { NextConfig } from "next";
import { mapHeaders, v1ProxyOrigin } from "./lib/site/map-config";

/**
 * 守りのヘッダを付ける所。**最後の 1 つは、地図の裏方（ワーカー）のファイル**——ワーカーの通信は、
 * ページではなく、自分のファイルに付いたヘッダで決まる。
 */
const MAP_SOURCES = ["/map", "/en/map", "/_next/static/media/:path*"] as const;

const nextConfig: NextConfig = {
  // ワークスペースのソースをそのまま取り込む（ビルド成果物を持たない設計）
  transpilePackages: ["@bikechance/shared", "@bikechance/gbfs-core"],
  headers: () => {
    const headers = mapHeaders(process.env.NODE_ENV === "development");
    return MAP_SOURCES.map((source) => ({ source, headers }));
  },
  rewrites: () => {
    const origin = v1ProxyOrigin(process.env);
    const beforeFiles =
      origin === null ? [] : [{ source: "/v1/:path*", destination: `${origin}/v1/:path*` }];
    return { beforeFiles, afterFiles: [], fallback: [] };
  },
};

export default nextConfig;
