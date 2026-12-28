import { describe, expect, it, vi } from "vitest";
import { CACHE_MS } from "./answer-cache";
import { BACKOFF_MS, createLoader } from "./loader";
import type { V1Result } from "./v1-fetch";
import type { V1Path } from "./v1-url";

type Pending = {
  readonly path: V1Path;
  readonly signal: AbortSignal;
  readonly answer: (result: V1Result<string>) => Promise<void>;
};

const ok = (value: string): V1Result<string> => ({ ok: true, value });
const offline: V1Result<string> = { ok: false, failure: { kind: "offline" } };
const busy: V1Result<string> = { ok: false, failure: { kind: "rate_limited" } };

/** 時計と通信を手で進められる置き場。 */
const setup = (keeps_previous = true) => {
  const clock = { now_ms: 1_000_000 };
  const pending: Pending[] = [];
  const read = vi.fn(
    (path: V1Path, signal: AbortSignal) =>
      new Promise<V1Result<string>>((resolve) => {
        pending.push({
          path,
          signal,
          answer: async (result) => {
            resolve(result);
            await new Promise((done) => setTimeout(done, 0));
          },
        });
      }),
  );
  const loader = createLoader({
    read,
    now_ms: () => clock.now_ms,
    keeps_previous,
    made_at: (value) => value.slice(1),
  });
  const last = (): Pending => {
    const one = pending.at(-1);
    if (one === undefined) throw new Error("要求が無い");
    return one;
  };
  return { loader, clock, read, last, pending };
};

const never = new AbortController().signal;
const A: V1Path = "/v1/a";
const B: V1Path = "/v1/b";

describe("読み込みの置き場", () => {
  it("頼んで、届いたら出す。変わるたびに知らせる", async () => {
    const { loader, last } = setup();
    const listener = vi.fn();
    loader.subscribe(listener);
    loader.show(A);
    expect(loader.snapshot()).toMatchObject({
      path: A,
      value: null,
      is_loading: true,
      failure: null,
    });
    await last().answer(ok("a1"));
    expect(loader.snapshot()).toMatchObject({
      path: A,
      value: "a1",
      is_loading: false,
      failure: null,
    });
    expect(listener).toHaveBeenCalledTimes(2);
  });

  it("**見るものを替えたら、前の要求はやめる。遅れて届いた答えで上書きしない**", async () => {
    const { loader, pending, last } = setup();
    loader.show(A);
    loader.show(B);
    expect(pending[0]?.signal.aborted).toBe(true);
    await last().answer(ok("b1"));
    await pending[0]?.answer(ok("a1"));
    expect(loader.snapshot().value).toBe("b1");
  });

  it("地図は届くまで前の値を出しておく。ポートは消す（別のポートの数を見せない）", async () => {
    for (const [keeps, expected] of [
      [true, "a1"],
      [false, null],
    ] as const) {
      const { loader, last } = setup(keeps);
      loader.show(A);
      await last().answer(ok("a1"));
      loader.show(B);
      expect(loader.snapshot()).toMatchObject({ path: B, value: expected, is_loading: true });
    }
  });

  it("**静かな取り直しは、失敗しても前の値を消さず、失敗も見せない**", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(ok("a1"));
    loader.refresh();
    expect(loader.snapshot().is_loading).toBe(false);
    await last().answer(offline);
    expect(loader.snapshot()).toMatchObject({ value: "a1", failure: null });
    loader.refresh();
    await last().answer(ok("a2"));
    expect(loader.snapshot().value).toBe("a2");
  });

  it("時計が進んで URL が変わっても、静かに取り直す（読み込み中にしない）", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(ok("a1"));
    loader.refresh(B);
    expect(loader.snapshot()).toMatchObject({ value: "a1", is_loading: false });
    expect(last().path).toBe(B);
    await last().answer(ok("b2"));
    expect(loader.snapshot()).toMatchObject({ path: B, value: "b2" });
  });

  it("**取り直して、前より古い応答が返ったら捨てる**", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(ok("a5"));
    loader.refresh();
    await last().answer(ok("a4"));
    expect(loader.snapshot().value).toBe("a5");
  });

  it("静かな取り直しに失敗している間は、そう分かる。届いたら消える", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(ok("a1"));
    expect(loader.snapshot().is_behind).toBe(false);
    loader.refresh();
    await last().answer({ ok: false, failure: { kind: "offline" } });
    expect(loader.snapshot()).toMatchObject({ value: "a1", is_behind: true, failure: null });
    loader.refresh();
    await last().answer(ok("a2"));
    expect(loader.snapshot()).toMatchObject({ value: "a2", is_behind: false });
  });

  it("**片づけた後に同じものを見せたら、取り直す**（読み込み中のまま止まらない）", async () => {
    const { loader, last, pending } = setup();
    loader.show(A);
    loader.dispose();
    loader.show(A);
    expect(pending).toHaveLength(2);
    await last().answer(ok("a1"));
    expect(loader.snapshot()).toMatchObject({ value: "a1", is_loading: false });
  });

  it("はじめの失敗は見せ、「もう一度」で取り直す。静かな取り直しで直れば、失敗も消える", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(offline);
    expect(loader.snapshot()).toMatchObject({ value: null, failure: { kind: "offline" } });
    loader.refresh();
    await last().answer(offline);
    expect(loader.snapshot().failure).toEqual({ kind: "offline" });
    loader.retry();
    expect(loader.snapshot()).toMatchObject({ is_loading: true, failure: null });
    await last().answer(ok("a1"));
    expect(loader.snapshot()).toMatchObject({ value: "a1", failure: null });
  });

  it("混み合っていると言われたら、しばらく取り直さない", async () => {
    const { loader, last, read, clock } = setup();
    loader.show(A);
    await last().answer(ok("a1"));
    loader.refresh();
    await last().answer(busy);
    expect(read).toHaveBeenCalledTimes(2);
    clock.now_ms += BACKOFF_MS - 1;
    loader.refresh();
    expect(read).toHaveBeenCalledTimes(2);
    clock.now_ms += 1;
    loader.refresh();
    expect(read).toHaveBeenCalledTimes(3);
  });

  it("控えが新しければ、頼まずにすぐ出す。古ければ頼む", async () => {
    const { loader, last, read, clock } = setup();
    loader.show(A);
    await last().answer(ok("a1"));
    loader.show(B);
    await last().answer(ok("b1"));
    loader.show(A);
    expect(loader.snapshot()).toMatchObject({ value: "a1", is_loading: false });
    expect(read).toHaveBeenCalledTimes(2);
    clock.now_ms += CACHE_MS;
    loader.show(B);
    expect(loader.snapshot().is_loading).toBe(true);
    expect(read).toHaveBeenCalledTimes(3);
  });

  it("先に取っておける。1 つでも取れなければ false", async () => {
    const { loader, pending, read } = setup();
    const both = loader.prefetch([A, B], never);
    await pending[0]?.answer(ok("a1"));
    await pending[1]?.answer(ok("b1"));
    expect(await both).toBe(true);
    loader.show(B);
    expect(loader.snapshot()).toMatchObject({ value: "b1", is_loading: false });
    expect(read).toHaveBeenCalledTimes(2);
    const missing = loader.prefetch(["/v1/c"], never);
    await pending[2]?.answer(offline);
    expect(await missing).toBe(false);
  });

  it("**先に取るのは、途中でやめられる**（再生の途中で地図を動かしたとき）", () => {
    const { loader, pending } = setup();
    const controller = new AbortController();
    void loader.prefetch([A, B], controller.signal);
    controller.abort();
    expect(pending.map((one) => one.signal.aborted)).toEqual([true, true]);
  });

  it("**別の範囲の残りの値と比べて捨てない・控えない**（地図を動かした先で失敗し、後から届いたとき）", async () => {
    const { loader, last, clock } = setup();
    loader.show(A);
    await last().answer(ok("a9"));
    loader.show(B);
    await last().answer(offline);
    expect(loader.snapshot()).toMatchObject({ path: B, value: "a9" });
    loader.refresh();
    await last().answer(ok("b5"));
    expect(loader.snapshot()).toMatchObject({ path: B, value: "b5", failure: null });
    loader.show(A);
    clock.now_ms += 1;
    loader.show(B);
    expect(loader.snapshot().value).toBe("b5");
  });

  it("**取り直せずにいる印は、選び直しても「もう一度」を押しても、届くまで消さない**", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(ok("a1"));
    loader.refresh();
    await last().answer(offline);
    loader.show(B);
    expect(loader.snapshot()).toMatchObject({ value: "a1", is_behind: true, is_loading: true });
    await last().answer(offline);
    loader.retry();
    expect(loader.snapshot()).toMatchObject({ is_behind: true, failure: null });
    await last().answer(ok("b2"));
    expect(loader.snapshot()).toMatchObject({ value: "b2", is_behind: false });
  });

  it("「もう一度」は、時計が進んで変わった URL で頼み直せる", async () => {
    const { loader, last } = setup();
    loader.show(A);
    await last().answer(offline);
    loader.retry(B);
    expect(last().path).toBe(B);
    await last().answer(ok("b1"));
    expect(loader.snapshot()).toMatchObject({ path: B, value: "b1", is_loading: false });
  });

  it("読み込んでいるあいだは、取り直しを重ねない。空なら何もしない", () => {
    const { loader, read } = setup();
    loader.refresh();
    loader.retry();
    expect(read).not.toHaveBeenCalled();
    loader.show(A);
    loader.refresh();
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("片付けたら、届いても知らせない", async () => {
    const { loader, last } = setup();
    const listener = vi.fn();
    loader.subscribe(listener);
    loader.show(A);
    listener.mockClear();
    loader.dispose();
    await last().answer(ok("a1"));
    expect(listener).not.toHaveBeenCalled();
  });
});
