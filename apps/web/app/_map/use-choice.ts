"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPanelHistory, type Choice, type HistoryPort } from "@/lib/map/panel-history";
import { topPanel, trimTo, type Panels } from "@/lib/map/panels";

const urlWith = (hash: string): string => `${window.location.pathname}${hash}`;

/** Next.js の案内どおり、素の `pushState`・`replaceState` を使う（ページは読み直されない）。 */
const browserHistory: HistoryPort = {
  state: () => window.history.state,
  hash: () => window.location.hash,
  push: (state, hash) => window.history.pushState({ ...state }, "", urlWith(hash)),
  replace: (state, hash) => window.history.replaceState({ ...state }, "", urlWith(hash)),
};

/** 選んでいるもの。**変えるたびに URL へ書き、「戻る」「進む」で読み直す。** */
export const useChoice = () => {
  const [history] = useState(() => createPanelHistory(browserHistory));
  const [choice, setChoice] = useState<Choice>(() => history.start());
  const held = useRef(choice);

  const apply = useCallback((next: Choice) => {
    held.current = next;
    setChoice(next);
  }, []);

  useEffect(() => {
    const onPop = (): void => apply(history.restore(held.current));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [apply, history]);

  const change = useCallback(
    (part: Partial<Choice>) => {
      const next = { ...held.current, ...part };
      history.save(next, held.current);
      apply(next);
    },
    [apply, history],
  );

  const actions = useMemo(
    () => ({
      change,
      changePanels: (make: (panels: Panels) => Panels) =>
        change({ panels: make(held.current.panels) }),
      close: () => {
        if (history.canGoBack()) window.history.back();
        else change({ panels: trimTo(held.current.panels, held.current.panels.length - 1) });
      },
    }),
    [change, history],
  );

  return { ...choice, ...actions, panel: topPanel(choice.panels) };
};
