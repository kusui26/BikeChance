import { describe, expect, it } from "vitest";
import { officialAppSchema } from "./api";
import { SYSTEM_IDS } from "./constants";
import { officialAppFor } from "./official-app";

describe("公式アプリへの行き先（D-60）", () => {
  it("HELLO CYCLING は、GBFS の rental_uris.ios と同じ形のポートのページ", () => {
    expect(officialAppFor("hellocycling", "6339")).toEqual({
      target: "port",
      service_name: "HELLO CYCLING",
      url: "https://www.hellocycling.jp/app/port/detail/6339?referrer=odpt",
    });
  });

  it("NOLL は、どのポートでも App Store のページ", () => {
    const apps = ["10023", "887"].map((id) => officialAppFor("docomo-cycle", id));
    expect(new Set(apps.map((app) => app.url))).toEqual(
      new Set(["https://apps.apple.com/jp/app/id1475196715"]),
    );
    expect(apps[0]?.target).toBe("store");
  });

  it("ポートの ID は、ページの道筋を変えられない形にして入れる", () => {
    const url = new URL(officialAppFor("hellocycling", "../a?b#c").url);
    expect(url.pathname).toBe("/app/port/detail/..%2Fa%3Fb%23c");
    expect(url.search).toBe("?referrer=odpt");
  });

  it.each(SYSTEM_IDS)("%s の行き先は、応答の型を満たす（https だけ）", (system_id) => {
    expect(officialAppSchema.safeParse(officialAppFor(system_id, "1")).success).toBe(true);
  });

  it("https でない行き先は、応答の型が受けない", () => {
    const app = { ...officialAppFor("docomo-cycle", "1"), url: "noll://open" };
    expect(officialAppSchema.safeParse(app).success).toBe(false);
  });
});
