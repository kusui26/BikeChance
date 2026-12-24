/**
 * 地図のページの、配信の設定（`next.config.ts` が読む。D-61）。
 *
 *   * **通信してよい相手を、このサイトと地図の配り元だけに絞る**（CSP）。ほかの所へ送る道を作らない
 *   * **プレビューと手元では `/v1` を本番から読む。** プレビューには DB の鍵を置いていないので、
 *     自分の `/v1` は答えられない。**本番では、決して中継しない**（自分の `/v1` が答える）
 */
import { BASE_MAP_ORIGINS } from "../map/base-map";

type Env = Readonly<Record<string, string | undefined>>;

const directives = (is_dev: boolean): Readonly<Record<string, readonly string[]>> => ({
  "default-src": ["'self'"],
  // Next.js が埋め込む起動の数行のため。`eval` は開発のときだけ
  "script-src": ["'self'", "'unsafe-inline'", ...(is_dev ? ["'unsafe-eval'"] : [])],
  "style-src": ["'self'", "'unsafe-inline'"],
  "img-src": ["'self'", "blob:", "data:", ...BASE_MAP_ORIGINS],
  "connect-src": ["'self'", ...BASE_MAP_ORIGINS],
  "worker-src": ["'self'"],
  "object-src": ["'none'"],
  "base-uri": ["'self'"],
  "form-action": ["'none'"],
  "frame-ancestors": ["'none'"],
});

export const contentSecurityPolicy = (is_dev: boolean): string =>
  Object.entries(directives(is_dev))
    .map(([name, values]) => `${name} ${values.join(" ")}`)
    .join("; ");

/** 地図のページに付けるヘッダ。現在地は、このサイトだけが聞ける。 */
export const mapHeaders = (is_dev: boolean) => [
  { key: "Content-Security-Policy", value: contentSecurityPolicy(is_dev) },
  { key: "Permissions-Policy", value: "geolocation=(self), camera=(), microphone=()" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Content-Type-Options", value: "nosniff" },
];

/** 手元の中継（`http://127.0.0.1:…`）だけを受け付ける形。 */
const LOCAL_ORIGIN = /^http:\/\/(127\.0\.0\.1|localhost):\d{2,5}$/;

/** `/v1` を代わりに読む先。**無ければ null**（自分の `/v1` が答える）。 */
export const v1ProxyOrigin = (env: Env): string | null => {
  const production = env["VERCEL_PROJECT_PRODUCTION_URL"];
  if (env["VERCEL_ENV"] === "preview" && production) return `https://${production}`;
  if (env["VERCEL_ENV"] !== undefined) return null;
  const local = env["V1_PROXY_ORIGIN"];
  return local !== undefined && LOCAL_ORIGIN.test(local) ? local : null;
};
