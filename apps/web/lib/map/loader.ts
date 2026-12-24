/**
 * `/v1` から取った 1 種類の応答を、画面に出し続けるための置き場（D-61）。
 *
 * iPhone の `StationsModel`・`StationDetailModel` と同じ約束を、画面から離して持つ：
 *
 *   * **見るものを替えたら、前の要求はやめる**（遅れて届いた答えで、いまの画面を上書きしない）
 *   * **取り直しは静かに**：失敗しても前の値を消さない。値が古くなっていくのは、観測の時刻が伝える
 *   * **混み合っていると言われたら、しばらく取り直さない**
 *   * 取った応答は少しのあいだ控えておく（時刻の目盛りを行き来しても、待たせない）
 *
 * React を知らない。`useSyncExternalStore` につなぐ口（`subscribe`・`snapshot`）だけを持つ。
 */
import { createAnswerCache } from "./answer-cache";
import type { V1Failure, V1Result } from "./v1-fetch";
import type { V1Path } from "./v1-url";

export type LoadState<T> = {
  readonly path: V1Path | null;
  /** 出してよい値。見るものを替えた直後は、前の値（`keeps_previous` のとき）か null。 */
  readonly value: T | null;
  readonly is_loading: boolean;
  /** 利用者に見せる失敗。静かな取り直しの失敗は入れない。 */
  readonly failure: V1Failure | null;
  /** 静かな取り直しに失敗していて、値が前のまま。**古くなったら、そう添えて出す。** */
  readonly is_behind: boolean;
};

export type Loader<T> = {
  readonly subscribe: (listener: () => void) => () => void;
  readonly snapshot: () => LoadState<T>;
  /** 見るものを替える。null なら空にする。控えが新しければ、すぐ出す。 */
  readonly show: (path: V1Path | null) => void;
  /** いま見ているものを、静かに取り直す。`next` は、時計が進んで URL が変わったとき。 */
  readonly refresh: (next?: V1Path) => void;
  /** 失敗したあとの「もう一度」。静かにはしない。`next` は、時計が進んで URL が変わったとき。 */
  readonly retry: (next?: V1Path) => void;
  /** 先に取って控えておく。**全部そろったら true**。 */
  readonly prefetch: (paths: readonly V1Path[], signal: AbortSignal) => Promise<boolean>;
  /** 片づける。**また `show` すれば、はじめから使える**（React は、付け外しをやり直すことがある）。 */
  readonly dispose: () => void;
};

type Options<T> = {
  readonly read: (path: V1Path, signal: AbortSignal) => Promise<V1Result<T>>;
  readonly now_ms: () => number;
  /** 見るものを替えたとき、届くまで前の値を出しておくか（地図は出しておく。ポートは消す）。 */
  readonly keeps_previous: boolean;
  /** 値が作られた時刻。**前より古い応答は捨てる**（CDN は、新しい応答の後に古い控えを返しうる）。 */
  readonly made_at: (value: T) => string;
};

/** 混み合っていると言われたあと、取り直さない長さ。 */
export const BACKOFF_MS = 120_000;

const EMPTY = {
  path: null,
  value: null,
  is_loading: false,
  failure: null,
  is_behind: false,
} as const;

export const createLoader = <T>(options: Options<T>): Loader<T> => {
  const listeners = new Set<() => void>();
  const { remember, recall } = createAnswerCache<T>(options.now_ms);
  const current: {
    state: LoadState<T>;
    controller: AbortController;
    quiet_until_ms: number;
    /** 出している値が、いま見ているもの自身の値か（前に見ていたものの残りではなく）。 */
    is_own: boolean;
  } = { state: EMPTY, controller: new AbortController(), quiet_until_ms: 0, is_own: false };

  const publish = (state: LoadState<T>): void => {
    current.state = state;
    listeners.forEach((listener) => listener());
  };

  const noteFailure = (failure: V1Failure): void => {
    if (failure.kind === "rate_limited") current.quiet_until_ms = options.now_ms() + BACKOFF_MS;
  };

  /** 前の要求をやめて、新しい札を渡す。 */
  const renew = (): AbortSignal => {
    current.controller.abort();
    current.controller = new AbortController();
    return current.controller.signal;
  };

  /** ISO 8601 の字は、並べ替えた順がそのまま時刻の順になる。 */
  const newerOf = (next: T, held: T | null): T =>
    held !== null && options.made_at(next) < options.made_at(held) ? held : next;

  const load = async (path: V1Path, is_silent: boolean): Promise<void> => {
    const signal = renew();
    const result = await options.read(path, signal);
    if (signal.aborted || current.state.path !== path) return;
    if (result.ok) {
      // 比べてよいのは、同じものの前の値だけ。別の範囲の残りと比べると、それを控えてしまう
      const value = newerOf(result.value, current.is_own ? current.state.value : null);
      current.is_own = true;
      remember(path, value);
      publish({ ...EMPTY, path, value });
    } else if (result.failure !== null) {
      noteFailure(result.failure);
      const failure = is_silent ? current.state.failure : result.failure;
      publish({ ...current.state, is_loading: false, failure, is_behind: true });
    }
  };

  const show = (path: V1Path | null): void => {
    if (path === current.state.path) return;
    const known = path === null ? null : recall(path);
    current.is_own = known !== null;
    if (path === null || known !== null) {
      renew();
      publish({ ...EMPTY, path, value: known });
      return;
    }
    const { value, is_behind } = options.keeps_previous ? current.state : EMPTY;
    publish({ ...EMPTY, path, value, is_loading: true, is_behind });
    void load(path, false);
  };

  const refresh = (next?: V1Path): void => {
    const { path, is_loading } = current.state;
    if (path === null || is_loading || options.now_ms() < current.quiet_until_ms) return;
    if (next !== undefined && next !== path) current.state = { ...current.state, path: next };
    void load(next ?? path, true);
  };

  const retry = (next?: V1Path): void => {
    const path = next ?? current.state.path;
    if (path === null) return;
    publish({ ...current.state, path, is_loading: true, failure: null });
    void load(path, false);
  };

  const fetchInto = async (path: V1Path, signal: AbortSignal): Promise<boolean> => {
    if (recall(path) !== null) return true;
    const result = await options.read(path, signal);
    if (result.ok) remember(path, result.value);
    else if (result.failure !== null) noteFailure(result.failure);
    return result.ok;
  };

  return {
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    snapshot: () => current.state,
    show,
    refresh,
    retry,
    prefetch: async (paths, signal) => {
      const results = await Promise.all(paths.map((path) => fetchInto(path, signal)));
      return results.every(Boolean);
    },
    dispose: () => {
      renew();
      listeners.clear();
      // 片づけた後にまた `show` されたら、はじめから取り直せるように
      Object.assign(current, { state: EMPTY, is_own: false });
    },
  };
};
