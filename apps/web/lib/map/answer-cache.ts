/** 取った応答の控え。**少しのあいだだけ**使い回す（時刻の目盛りを行き来しても、待たせない）。 */
import type { V1Path } from "./v1-url";

type Entry<T> = { readonly value: T; readonly at_ms: number };

export type AnswerCache<T> = {
  readonly remember: (path: V1Path, value: T) => void;
  /** 新しい控えがあれば返す。無いか、古ければ null。 */
  readonly recall: (path: V1Path) => T | null;
};

/** 控えを使い回す長さ。CDN の控え（60 秒）と同じ。 */
export const CACHE_MS = 60_000;
/** 持っておく数。超えたら、古く入れたものから捨てる。 */
const MAX_ENTRIES = 24;

export const createAnswerCache = <T>(now_ms: () => number): AnswerCache<T> => {
  const entries = new Map<V1Path, Entry<T>>();
  return {
    remember: (path, value) => {
      entries.delete(path);
      entries.set(path, { value, at_ms: now_ms() });
      const oldest = entries.keys().next();
      if (entries.size > MAX_ENTRIES && oldest.done !== true) entries.delete(oldest.value);
    },
    recall: (path) => {
      const entry = entries.get(path);
      const isFresh = entry !== undefined && now_ms() - entry.at_ms < CACHE_MS;
      return isFresh ? entry.value : null;
    },
  };
};
