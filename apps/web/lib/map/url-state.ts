/**
 * 選んでいるものを、URL の `#` の後ろに書く（D-61）。**そのまま人に送れる。**
 *
 * **`#` の後ろはサーバーに届かない**——開いたページの記録に、どのポートを見たかを残さない。
 * **地図の位置は書かない**：現在地に合わせた地図の位置が、共有した URL に残るのを避ける。
 */
import { SYSTEM_IDS, type SystemId } from "@bikechance/shared";
import { DEFAULT_ARRIVAL_STOP, isArrivalStop, type ArrivalStop } from "./arrival";
import { INTENTS, type Intent } from "./chance";

export type PortRef = { readonly system_id: SystemId; readonly station_id: string };

export type UrlState = {
  readonly intent: Intent;
  readonly stop_min: ArrivalStop;
  readonly port: PortRef | null;
};

export const DEFAULT_URL_STATE: UrlState = {
  intent: "borrow",
  stop_min: DEFAULT_ARRIVAL_STOP,
  port: null,
};

/** ポートの ID の形。HELLO もドコモも英数字だけ（長さは余裕を見る）。 */
const STATION_ID = /^[A-Za-z0-9_-]{1,64}$/;

const parsePort = (text: string | null): PortRef | null => {
  const [system, station_id, ...rest] = (text ?? "").split("/");
  const system_id = SYSTEM_IDS.find((id) => id === system);
  if (system_id === undefined || station_id === undefined || rest.length > 0) return null;
  return STATION_ID.test(station_id) ? { system_id, station_id } : null;
};

/** 読めない所は、はじめの値にする（手で書き換えた URL でも開ける）。 */
export const parseHash = (hash: string): UrlState => {
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  const stop_min = Number(params.get("in"));
  return {
    intent: INTENTS.find((intent) => intent === params.get("go")) ?? DEFAULT_URL_STATE.intent,
    stop_min: isArrivalStop(stop_min) ? stop_min : DEFAULT_URL_STATE.stop_min,
    port: parsePort(params.get("port")),
  };
};

/** はじめの値と同じ所は書かない。何も無ければ空。 */
export const formatHash = (state: UrlState): string => {
  const parts = [
    state.port === null ? null : `port=${state.port.system_id}/${state.port.station_id}`,
    state.stop_min === DEFAULT_URL_STATE.stop_min ? null : `in=${state.stop_min}`,
    state.intent === DEFAULT_URL_STATE.intent ? null : `go=${state.intent}`,
  ].filter((part): part is string => part !== null);
  return parts.length === 0 ? "" : `#${parts.join("&")}`;
};
