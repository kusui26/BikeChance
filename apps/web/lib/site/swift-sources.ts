/**
 * iPhone アプリの Swift のソースを読む（**試験だけが使う**）。
 *
 * ホームページの文は、アプリの画面の言葉や決まりをそのまま書く。アプリだけが変わると、ページは
 * **黙って画面と違うことを案内する**ので、試験でソースと突き合わせる。
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const IOS_ROOT = "../../../ios";
const SOURCE_DIRS = [`${IOS_ROOT}/BikeChance`, `${IOS_ROOT}/BikeChanceCore/Sources`];

const pathOf = (relative: string): string => fileURLToPath(new URL(relative, import.meta.url));

/** 1 つのファイル（`apps/ios` からの相対）。 */
export const iosFile = (path: string): string =>
  readFileSync(pathOf(`${IOS_ROOT}/${path}`), "utf8");

/** アプリと Core の Swift をぜんぶつないだもの（検査のコードは含まない）。 */
export const swiftSources = (): string =>
  SOURCE_DIRS.flatMap((dir) =>
    readdirSync(pathOf(dir), { recursive: true, encoding: "utf8" })
      .filter((path) => path.endsWith(".swift"))
      .map((path) => readFileSync(join(pathOf(dir), path), "utf8")),
  ).join("\n");
