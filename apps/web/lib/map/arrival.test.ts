import { describe, expect, it } from "vitest";
import { iosFile } from "../site/swift-sources";
import {
  ARRIVAL_STOPS_MIN,
  DEPARTURE_STOPS_MIN,
  arrivalAt,
  griddedArrival,
  isArrivalStop,
} from "./arrival";

const at = (text: string): Date => new Date(`2026-12-24T${text}Z`);
const iso = (date: Date): string => date.toISOString().slice(11, 19);

describe("着く時刻は 5 分の格子に丸める（iPhone と同じ）", () => {
  it.each([
    ["ちょうど", "11:00:00", 30, "11:30:00"],
    ["手前へ", "11:02:29", 30, "11:30:00"],
    ["先へ", "11:02:30", 30, "11:35:00"],
    ["いちばん手前は、5 分より近くならない", "11:02:00", 5, "11:10:00"],
    ["5 分先が格子の上なら、そのまま", "11:00:00", 5, "11:05:00"],
    ["いちばん先は、180 分を超えない", "11:03:00", 180, "14:00:00"],
    ["180 分先が格子の上なら、そのまま", "11:00:00", 180, "14:00:00"],
  ])("%s", (_name, now, minutes, expected) => {
    expect(iso(arrivalAt(minutes, at(now)))).toBe(expected);
  });

  it("1 日のどの秒でも、どの目盛りでも、サーバーが受ける範囲（5〜180 分先）の格子に載る", () => {
    for (const second of Array.from({ length: 24 * 60 }, (_, i) => i * 61)) {
      const now = new Date(Date.UTC(2026, 11, 24) + second * 1000);
      for (const stop of ARRIVAL_STOPS_MIN) {
        const arrival = arrivalAt(stop, now);
        const ahead_min = (arrival.getTime() - now.getTime()) / 60_000;
        expect(arrival.getTime() % 300_000).toBe(0);
        expect(ahead_min).toBeGreaterThanOrEqual(5);
        expect(ahead_min).toBeLessThanOrEqual(180);
      }
    }
  });

  it("過ぎた時刻を渡しても、いちばん手前に収める", () => {
    expect(iso(griddedArrival(at("10:00:00"), at("11:00:00")))).toBe("10:05:00");
  });
});

describe("目盛り", () => {
  it("行程の出発の目盛りは、iPhone と同じ", () => {
    const swift = iosFile("BikeChanceCore/Sources/BikeChanceCore/TripModel.swift");
    expect(swift).toContain(`static let departureChoices = [${DEPARTURE_STOPS_MIN.join(", ")}]`);
  });

  it("目盛りに無い分は受けない", () => {
    expect(isArrivalStop(30)).toBe(true);
    expect(isArrivalStop(45)).toBe(false);
    expect(isArrivalStop(Number.NaN)).toBe(false);
  });
});
