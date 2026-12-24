/**
 * 確率 1 つぶんの見せ方（D-61）。**iPhone の `Forecast.swift` と同じ決まり**で、
 * `fixtures/display/percent.json` を両方の試験が読む。
 *
 *   * **5% 刻みに丸め、100% とは言わない**（上限 99。開発プラン §9.3）
 *   * **段は、丸めた後の数で決める**（「85% と出ているのに『余裕を持って』」を作らない）
 */
import { PROBABILITY_BAND_THRESHOLDS, PROBABILITY_DISPLAY_MAX } from "@bikechance/shared";

/** したいこと。**同じポートでも、見るべき確率が違う。** */
export const INTENTS = ["borrow", "return"] as const;
export type Intent = (typeof INTENTS)[number];

export type Band = "high" | "medium" | "low";

const PERCENT = 100;
const STEP_PERCENT = 5;
const MAX_PERCENT = Math.round(PROBABILITY_DISPLAY_MAX * PERCENT);
const HIGH_FROM_PERCENT = Math.round(PROBABILITY_BAND_THRESHOLDS.high_min * PERCENT);
const MEDIUM_FROM_PERCENT = Math.round(PROBABILITY_BAND_THRESHOLDS.medium_min * PERCENT);

/** これ以下の確度は「参考値」。新設のポート・鮮度の悪いときに落ちる。 */
const REFERENCE_CONFIDENCE = 1;

/**
 * 0〜1 の確率を、5% 刻み・上限 99 の百分率にする。
 *
 * **式の順を変えない**（`× 100 ÷ 5`）。`× 20` と書くと 0.575 が 60% に、`÷ 0.05` と書くと
 * 0.825 が 80% になり、iPhone と段まで食い違う。
 */
export const percentOf = (probability: number): number => {
  const steps = Math.round((probability * PERCENT) / STEP_PERCENT);
  return Math.min(Math.max(steps * STEP_PERCENT, 0), MAX_PERCENT);
};

export const bandOf = (percent: number): Band => {
  if (percent >= HIGH_FROM_PERCENT) return "high";
  return percent >= MEDIUM_FROM_PERCENT ? "medium" : "low";
};

/** 予測 1 つ。**時刻は 2 つある**：この確率が指す到着と、基になった観測。 */
export type Chance = {
  readonly percent: number;
  readonly band: Band;
  readonly arrival: Date;
  readonly basis: Date;
  /** 確度が低い。「参考値」と添える。 */
  readonly is_reference: boolean;
};

export const makeChance = (params: {
  readonly probability: number;
  readonly confidence: number;
  readonly arrival: Date;
  readonly basis: Date;
}): Chance => {
  const percent = percentOf(params.probability);
  return {
    percent,
    band: bandOf(percent),
    arrival: params.arrival,
    basis: params.basis,
    is_reference: params.confidence <= REFERENCE_CONFIDENCE,
  };
};
