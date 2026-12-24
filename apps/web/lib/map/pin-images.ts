/**
 * ピンの絵の決まり（色・大きさ・字）。描くのは画面側（`draw-pins.ts`）で、ここは形だけを決める。
 *
 * **色だけに頼らない**（数字を必ず添える）。白い字との濃さの比は 4.5 以上（iPhone の標準の緑・赤の
 * ままだと 2.2・3.6 で、数字が読みにくい）。
 */
import type { Band } from "./chance";

export type PinColor = { readonly fill: string; readonly ink: string };

export const BAND_COLORS: Readonly<Record<Band, PinColor>> = {
  high: { fill: "#17803f", ink: "#ffffff" },
  medium: { fill: "#f5b800", ink: "#2e2300" },
  low: { fill: "#d3291f", ink: "#ffffff" },
};
/**
 * **数字を添えられない印**（ふだんの傾向のマス、引いた地図の点）の色。上の緑と赤は明るさが同じで、
 * 赤と緑を見分けにくい人には同じ色に見える（2 型の色覚で ΔE 7.6）。明るさを変えて 16.0 にした。
 */
export const BAND_PLAIN_COLORS: Readonly<Record<Band, string>> = {
  high: "#3f9d66",
  medium: "#f7c12e",
  low: "#a3190f",
};
export const NO_FORECAST_COLOR: PinColor = { fill: "#6b7280", ink: "#ffffff" };
export const ORIGIN_COLOR: PinColor = { fill: "#17212b", ink: "#ffffff" };

/** 文字に使う色。**中を濃い黄土色にする**（黄の字は、白地で読めない）。 */
export const BAND_TEXT_COLORS: Readonly<Record<Band, string>> = {
  high: "#17803f",
  medium: "#8a5a00",
  low: "#c9251b",
};

/** 色の濃さの比（WCAG）。試験で 4.5 以上を守る。 */
export const contrastRatio = (left: string, right: string): number => {
  const [high, low] = [luminance(left), luminance(right)].sort((a, b) => b - a);
  return ((high ?? 0) + 0.05) / ((low ?? 0) + 0.05);
};

const luminance = (hex: string): number => {
  const [r, g, b] = [1, 3, 5]
    .map((at) => Number.parseInt(hex.slice(at, at + 2), 16) / 255)
    .map((value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4));
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
};
