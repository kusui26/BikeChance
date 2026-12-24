/**
 * 事業者の公式アプリへの行き先（`/v1/stations/{system}/{station_id}` の `official_app`。D-60）。
 *
 * このアプリでは予約も貸し出しもできないので、予報を見た人がそのまま公式アプリへ進めるようにする。
 * **行き先と名前はサーバーが決める**——事業者がページや名前を変えたときに、アプリを出し直さずに直せる
 * （ドコモ・バイクシェアは 2026-11-24 にサービスの名前を NOLL に変えた）。
 *
 * * HELLO CYCLING：**ポートのページ**。GBFS の `rental_uris.ios` と同じ形で組む（2026-12-24 に
 *   16,061 ポートすべてで一致）。公式アプリが入っていれば、アプリのそのポートが開く
 * * NOLL：ポートを名指しで開く口が公開されていないので、**App Store のページ**
 */
import type { OfficialApp } from "./api";
import type { SystemId } from "./constants";

const HELLO_PORT_URL = "https://www.hellocycling.jp/app/port/detail/";
/** 事業者がオープンデータ経由の利用を見分ける印（GBFS の `rental_uris.ios` に付いている値）。 */
const HELLO_REFERRER = "?referrer=odpt";
const NOLL_STORE_URL = "https://apps.apple.com/jp/app/id1475196715";

const OFFICIAL_APPS: Readonly<Record<SystemId, (station_id: string) => OfficialApp>> = {
  hellocycling: (station_id) => ({
    target: "port",
    service_name: "HELLO CYCLING",
    url: `${HELLO_PORT_URL}${encodeURIComponent(station_id)}${HELLO_REFERRER}`,
  }),
  "docomo-cycle": () => ({ target: "store", service_name: "NOLL", url: NOLL_STORE_URL }),
};

export const officialAppFor = (system_id: SystemId, station_id: string): OfficialApp =>
  OFFICIAL_APPS[system_id](station_id);
