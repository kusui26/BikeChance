"use client";
import { useEffect, useRef, useSyncExternalStore } from "react";

/** 「N 分前の観測」を進める刻み（iPhone と同じ 30 秒）。 */
const TICK_MS = 30_000;

const clock: { now: Date | null } = { now: null };

const subscribe = (listener: () => void): (() => void) => {
  const tick = (): void => {
    clock.now = new Date();
    listener();
  };
  tick();
  const timer = setInterval(tick, TICK_MS);
  document.addEventListener("visibilitychange", tick);
  return () => {
    clearInterval(timer);
    document.removeEventListener("visibilitychange", tick);
  };
};

/** いま。**サーバーで描くときと、はじめの 1 回は null**（時刻の字が食い違わないように）。 */
export const useNow = (): Date | null =>
  useSyncExternalStore(
    subscribe,
    () => clock.now,
    () => null,
  );

/**
 * `every_ms` ごとに呼ぶ。**画面が裏にあるあいだは止め、表に戻ったとき、間が空いていればすぐ呼ぶ。**
 * 切れていた通信が戻ったときも、すぐ呼ぶ。
 */
export const useEvery = (every_ms: number, callback: () => void): void => {
  const latest = useRef(callback);
  const called_at_ms = useRef(0);
  useEffect(() => {
    latest.current = callback;
  }, [callback]);
  useEffect(() => {
    called_at_ms.current = Date.now();
    const call = (): void => {
      called_at_ms.current = Date.now();
      latest.current();
    };
    const callIfDue = (): void => {
      if (!document.hidden && Date.now() - called_at_ms.current >= every_ms) call();
    };
    // 境目で 1 周ぶん遅れないように、刻みは間隔の 6 分の 1 にする
    const timer = setInterval(callIfDue, every_ms / 6);
    document.addEventListener("visibilitychange", callIfDue);
    window.addEventListener("online", call);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", callIfDue);
      window.removeEventListener("online", call);
    };
  }, [every_ms]);
};
