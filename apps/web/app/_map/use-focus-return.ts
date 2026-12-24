"use client";
import { useCallback, useEffect, useRef, type RefObject } from "react";

type Opener = { readonly element: Element | null; readonly port_id: string };

const rowOf = (sheet: HTMLElement | null, port_id: string): HTMLElement | null =>
  sheet?.querySelector<HTMLElement>(`[data-port="${CSS.escape(port_id)}"]`) ?? null;

/**
 * 欄を閉じたら、開く前に居た所へ焦点を戻す。**一覧から開いたなら、その行へ**（一覧は開いている間は
 * 描かないので、行を ID で探し直す）。戻さないと、キーボードと読み上げの人は、ページの頭からになる。
 */
export const useFocusReturn = (
  sheet: RefObject<HTMLElement | null>,
  is_open: boolean,
): ((port_id: string) => void) => {
  const opener = useRef<Opener | null>(null);
  useEffect(() => {
    if (is_open || opener.current === null) return;
    const { element, port_id } = opener.current;
    opener.current = null;
    if (element instanceof HTMLElement && element.isConnected) {
      element.focus({ preventScroll: true });
      return;
    }
    const row = rowOf(sheet.current, port_id);
    row?.focus({ preventScroll: true });
    row?.scrollIntoView({ block: "center" });
  }, [is_open, sheet]);
  return useCallback((port_id) => {
    opener.current = { element: document.activeElement, port_id };
  }, []);
};
