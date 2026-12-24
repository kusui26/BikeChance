/** ピン 1 つを、絵の名前と形にする。**同じ名前の絵は 1 度しか描かない。** */
import type { Chance } from "@/lib/map/chance";
import {
  BAND_COLORS,
  BAND_PLAIN_COLORS,
  NO_FORECAST_COLOR,
  ORIGIN_COLOR,
  type PinColor,
} from "@/lib/map/pin-images";
import type { ReturnPin } from "@/lib/map/pins";
import type { PinShape } from "./draw-pins";

export type NamedShape = { readonly name: string; readonly shape: PinShape };

const PIN = { radius: 13, font_size: 13 } as const;
const PIN_SELECTED = { radius: 17, font_size: 16 } as const;
const DOT_RADIUS = 5.5;
export const RETURN_COLORS = {
  yes: { fill: "#17803f", ink: "#ffffff" },
  no: { fill: "#d3291f", ink: "#ffffff" },
  unknown: NO_FORECAST_COLOR,
} as const satisfies Record<string, PinColor>;
/** 色が見分けにくくても分かるように、印を添える。 */
export const RETURN_MARKS = { yes: "✓", no: "×", unknown: "?" } as const;

const chanceKey = (chance: Chance | null): string =>
  chance === null ? "none" : `${chance.percent}`;
const chanceColor = (chance: Chance | null): PinColor =>
  chance === null ? NO_FORECAST_COLOR : BAND_COLORS[chance.band];
const chanceLabel = (chance: Chance | null): string =>
  chance === null ? "–" : `${chance.percent}`;

/** 数字の入った丸。 */
export const numberPin = (chance: Chance | null): NamedShape => ({
  name: `pin-${chanceKey(chance)}`,
  shape: { label: chanceLabel(chance), color: chanceColor(chance), ...PIN },
});

/** 選んでいるポート。 */
export const selectedPin = (chance: Chance | null): NamedShape => ({
  name: `pin-${chanceKey(chance)}-selected`,
  shape: {
    label: chanceLabel(chance),
    color: chanceColor(chance),
    ...PIN_SELECTED,
    is_selected: true,
  },
});

const dotColor = (chance: Chance | null): PinColor =>
  chance === null
    ? NO_FORECAST_COLOR
    : { ...NO_FORECAST_COLOR, fill: BAND_PLAIN_COLORS[chance.band] };

/** 引いて見たときの、数字の無い小さな丸。 */
export const dotPin = (chance: Chance | null): NamedShape => ({
  name: `dot-${chance === null ? "none" : chance.band}`,
  shape: { label: "", color: dotColor(chance), radius: DOT_RADIUS, font_size: 0 },
});

export const returnKey = (can_return: boolean | null): keyof typeof RETURN_MARKS => {
  if (can_return === null) return "unknown";
  return can_return ? "yes" : "no";
};

/** 行き先を選ぶ地図の丸。 */
export const returnShape = (pin: ReturnPin, is_selected: boolean): NamedShape => {
  const key = returnKey(pin.can_return);
  return {
    name: `return-${key}${is_selected ? "-selected" : ""}`,
    shape: {
      label: RETURN_MARKS[key],
      color: RETURN_COLORS[key],
      ...(is_selected ? PIN_SELECTED : PIN),
      is_selected,
    },
  };
};

/** 行き先を選ぶ地図を引いて見たときの、小さな丸。 */
export const returnDot = (pin: ReturnPin): NamedShape => {
  const key = returnKey(pin.can_return);
  return {
    name: `return-dot-${key}`,
    shape: { label: "", color: RETURN_COLORS[key], radius: DOT_RADIUS, font_size: 0 },
  };
};

/** 行程の両端（「出発」「到着」）。 */
export const endShape = (label: string): NamedShape => ({
  name: `end-${label}`,
  shape: { label, color: ORIGIN_COLOR, radius: 19, font_size: 12 },
});

/** 広く見たときの、ポートの数。 */
export const countShape = (count: number): NamedShape => ({
  name: `count-${count}`,
  shape: {
    label: `${count}`,
    color: { fill: "#4b5563", ink: "#ffffff" },
    radius: count >= 100 ? 18 : 15,
    font_size: 12.5,
  },
});
