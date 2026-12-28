"use client";
import { useCallback, useEffect, useState } from "react";

/** 出しておく長さ。読むのに足りて、ほかの知らせ（更新の滞りなど）を隠し続けない。 */
const SHOWN_MS = 8_000;

/** ボタンを押した結果の知らせ（現在地が使えない・再生できない）。**少したつと消える。** */
export const useNotice = () => {
  const [notice, setNotice] = useState<{ readonly text: string } | null>(null);
  useEffect(() => {
    if (notice === null) return;
    const timer = setTimeout(() => setNotice(null), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [notice]);
  return {
    notice: notice?.text ?? null,
    notify: useCallback((text: string) => setNotice({ text }), []),
  };
};
