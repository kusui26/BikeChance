import { describe, expect, it } from "vitest";
import { contentSecurityPolicy, mapHeaders, v1ProxyOrigin } from "./map-config";

const PRODUCTION_URL = "bikechance.example";
const RELAY = "http://127.0.0.1:8788";

describe("v1ProxyOrigin", () => {
  it("**本番では、何が設定されていても中継しない**", () => {
    const env = {
      VERCEL_ENV: "production",
      VERCEL_PROJECT_PRODUCTION_URL: PRODUCTION_URL,
      V1_PROXY_ORIGIN: RELAY,
    };
    expect(v1ProxyOrigin(env)).toBeNull();
  });

  it("プレビューは、本番の `/v1` を読む", () => {
    const env = { VERCEL_ENV: "preview", VERCEL_PROJECT_PRODUCTION_URL: PRODUCTION_URL };
    expect(v1ProxyOrigin(env)).toBe(`https://${PRODUCTION_URL}`);
    expect(v1ProxyOrigin({ VERCEL_ENV: "preview" })).toBeNull();
  });

  it("手元では、頼んだときだけ、手元の中継を読む", () => {
    expect(v1ProxyOrigin({})).toBeNull();
    expect(v1ProxyOrigin({ V1_PROXY_ORIGIN: RELAY })).toBe(RELAY);
    expect(v1ProxyOrigin({ V1_PROXY_ORIGIN: "https://elsewhere.example" })).toBeNull();
  });
});

describe("contentSecurityPolicy", () => {
  it("**通信してよい相手は、このサイトと地図の配り元だけ**", () => {
    const connect = contentSecurityPolicy(false)
      .split("; ")
      .find((line) => line.startsWith("connect-src"));
    expect(connect).toBe(
      "connect-src 'self' https://cyberjapandata.gsi.go.jp https://tiles.openfreemap.org",
    );
  });

  it("`eval` を許すのは、開発のときだけ", () => {
    expect(contentSecurityPolicy(false)).not.toContain("unsafe-eval");
    expect(contentSecurityPolicy(true)).toContain("unsafe-eval");
  });

  it("ほかのサイトの枠の中に、開かせない", () => {
    expect(contentSecurityPolicy(false)).toContain("frame-ancestors 'none'");
  });

  it("現在地を聞けるのは、このサイトだけ", () => {
    const policy = mapHeaders(false).find(({ key }) => key === "Permissions-Policy");
    expect(policy?.value).toContain("geolocation=(self)");
  });
});
