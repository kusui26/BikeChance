/** 一覧の行。**地図の印と同じ中身を、字で持つ**（読み上げと、地図を描けない端末のため）。 */
import type { FeedStatus, StationCurrent } from "@bikechance/shared";
import type { Chance, Intent } from "@/lib/map/chance";
import type { Texts } from "@/lib/map/copies";
import { BAND_COLORS, NO_FORECAST_COLOR, type PinColor } from "@/lib/map/pin-images";
import type { PortPin, ReturnPin } from "@/lib/map/pins";
import {
  countView,
  feedOf,
  freshnessOf,
  type CountView,
  type Freshness,
  type PortId,
} from "@/lib/map/station-view";
import { RETURN_COLORS, RETURN_MARKS, returnKey } from "./pin-shapes";

export type ListRow = {
  readonly id: PortId;
  readonly name: string;
  readonly service: string;
  /** 左の丸（地図の印と同じ字と色）。 */
  readonly badge: { readonly text: string; readonly color: PinColor; readonly spoken: string };
  readonly count: CountView;
  readonly freshness: Freshness;
};

type Around = {
  readonly feeds: readonly FeedStatus[];
  readonly now: Date;
  readonly texts: Texts;
};

const rowOf = (
  station: StationCurrent,
  id: PortId,
  intent: Intent,
  badge: ListRow["badge"],
  { feeds, now, texts }: Around,
): ListRow => {
  const feed = feedOf(feeds, station.system_id);
  const freshness = freshnessOf(station, feed, now);
  return {
    id,
    name: station.name ?? texts.copy.unnamed,
    service: feed === undefined ? "" : texts.copy.service(feed),
    badge,
    count: countView(station, intent, freshness),
    freshness,
  };
};

const spokenChance = (chance: Chance, intent: Intent, { copy }: Texts): string =>
  [copy.chance(intent, chance.percent), copy.band[chance.band]].join(
    copy.lang === "ja" ? "、" : ", ",
  );

export const portRow = (pin: PortPin, intent: Intent, around: Around): ListRow => {
  const { chance } = pin;
  const badge =
    chance === null
      ? { text: "–", color: NO_FORECAST_COLOR, spoken: around.texts.ui.no_forecast }
      : {
          text: `${chance.percent}`,
          color: BAND_COLORS[chance.band],
          spoken: spokenChance(chance, intent, around.texts),
        };
  return rowOf(pin.station, pin.id, intent, badge, around);
};

export const returnRow = (pin: ReturnPin, around: Around): ListRow => {
  const key = returnKey(pin.can_return);
  const { ui } = around.texts;
  const spoken = { yes: ui.can_return, no: ui.cannot_return, unknown: ui.unknown_return }[key];
  const badge = { text: RETURN_MARKS[key], color: RETURN_COLORS[key], spoken };
  return rowOf(pin.station, pin.id, "return", badge, around);
};
