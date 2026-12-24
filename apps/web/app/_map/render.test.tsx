/**
 * 画面に**必ず出すもの**の試験（D-61）。見た目ではなく、約束を守っているかを見る。
 *
 *   * 出典・ODPT の通知文・地図の出典（表示は義務。開発プラン §3.7）
 *   * 予測には予測の時刻、台数には観測の時刻（CLAUDE.md §2 の 7）
 *   * 掛け算の数には、独立とみなした注記（W4-24）
 */
import {
  ATTRIBUTIONS,
  ODPT_NOTICE_LINES,
  formatCredit,
  type StationCurrent,
} from "@bikechance/shared";
import type { ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MAP_CREDITS } from "@/lib/map/base-map";
import { addMinutes } from "@/lib/map/clock";
import { textsOf } from "@/lib/map/copies";
import type { LoadState } from "@/lib/map/loader";
import { makeOutlook } from "@/lib/map/outlook";
import { portPins } from "@/lib/map/pins";
import {
  TEST_NOW,
  testCells,
  testDetail,
  testFeed,
  testStation,
  testStations,
  testTrip,
} from "@/lib/map/test-data";
import { makeTrip } from "@/lib/map/trip";
import { AboutDialog } from "./about-dialog";
import { Announcer } from "./announcer";
import { ControlCard } from "./control-card";
import { DestinationPanel } from "./destination-panel";
import { portRow } from "./list-rows";
import { MapCredit } from "./map-credit";
import { PortList } from "./port-list";
import { PortPanel } from "./port-panel";
import { StatusLine } from "./status-line";
import { TripPanel } from "./trip-panel";

const JA = textsOf("ja");
const EN = textsOf("en");
const ARRIVAL = addMinutes(TEST_NOW, 30);
const FEED = testFeed("docomo-cycle");
const nothing = (): void => undefined;

/** 画面の字だけにする（印と改行を落とす）。 */
const textOf = (element: ReactElement): string =>
  renderToStaticMarkup(element)
    .replace(/<[^>]+>/g, "")
    .replaceAll("&amp;", "&");

const EMPTY = {
  path: null,
  value: null,
  is_loading: false,
  failure: null,
  is_behind: false,
} as const;
const loaded = <T,>(value: T): LoadState<T> => ({ ...EMPTY, path: "/v1/x", value });

const portPanel = (texts = JA, detail = testDetail()) => (
  <PortPanel
    texts={texts}
    station={detail.station}
    feed={FEED}
    detail={loaded(detail)}
    outlook={makeOutlook({
      station: detail.station,
      feed: FEED,
      arrival: ARRIVAL,
      detail: { kind: "loaded", response: detail },
      intent: "borrow",
      picked: null,
      now: TEST_NOW,
    })}
    intent="borrow"
    now={TEST_NOW}
    onTapBar={nothing}
    onTrip={nothing}
    onRetry={nothing}
    onClose={nothing}
  />
);

describe("ポートの画面", () => {
  it("**台数には観測の時刻、確率には着く時刻と予測の基の時刻**を添える", () => {
    const text = textOf(portPanel());
    expect(text).toContain("借りられる3台");
    expect(text).toContain("1 分前の観測");
    expect(text).toContain("20:51 到着");
    expect(text).toContain("借りられる可能性 90%");
    expect(text).toContain("20:15 時点の観測にもとづく予測です。棒のない時刻は予測していません。");
  });

  it("**そのポートの事業者の出典を出す**（英語の画面でも、日本語の正式な文のまま）", () => {
    const credit = ATTRIBUTIONS.find((one) => one.system_id === "docomo-cycle");
    expect(credit).toBeDefined();
    for (const texts of [JA, EN]) {
      const html = renderToStaticMarkup(portPanel(texts));
      expect(html).toContain(credit === undefined ? "" : formatCredit(credit));
      expect(html).toContain('lang="ja"');
    }
  });

  it("**NOLL は公式サイトへ、HELLO は、そのポートのページへ**進む", () => {
    expect(renderToStaticMarkup(portPanel())).toContain('href="https://docomo-cycle.jp/"');
    const hello = testDetail({
      official_app: {
        target: "port",
        service_name: "HELLO CYCLING",
        url: "https://hello.example/5",
      },
    });
    const html = renderToStaticMarkup(portPanel(JA, hello));
    expect(html).toContain('href="https://hello.example/5"');
    expect(textOf(portPanel(JA, hello))).toContain("HELLO CYCLING で、このポートを開きます");
  });

  it("公式アプリの欄が無い応答でも、ほかは出す（サーバーが先に新しくなるとは限らない）", () => {
    const { official_app: _official_app, ...older } = testDetail();
    const text = textOf(
      <PortPanel
        texts={JA}
        station={older.station}
        feed={FEED}
        detail={loaded({ ...older, official_app: null })}
        outlook={null}
        intent="borrow"
        now={TEST_NOW}
        onTapBar={nothing}
        onTrip={nothing}
        onRetry={nothing}
        onClose={nothing}
      />,
    );
    expect(text).toContain("ここから行程をチェック");
    expect(text).not.toContain("公式アプリ");
  });

  it("開けなかったときは、理由と「もう一度」を出す（読み込み中のままにしない）", () => {
    const failure = {
      kind: "server",
      status: 404,
      detail: "ポートが見つかりません。",
      code: "station_not_found",
    } as const;
    const text = textOf(
      <PortPanel
        texts={JA}
        station={null}
        feed={undefined}
        detail={{ ...EMPTY, path: "/v1/x", failure }}
        outlook={null}
        intent="borrow"
        now={TEST_NOW}
        onTapBar={nothing}
        onTrip={nothing}
        onRetry={nothing}
        onClose={nothing}
      />,
    );
    expect(text).toContain("ポートを開けませんでした");
    expect(text).toContain("ポートが見つかりません。");
    expect(text).toContain("もう一度読み込む");
    expect(text).not.toContain("読み込み中");
  });
});

describe("行程の画面", () => {
  const panel = (answer = testTrip()) => (
    <TripPanel
      texts={JA}
      answer={loaded(answer)}
      plan={makeTrip(answer, TEST_NOW)}
      departure_min={5}
      trigger="docomo-cycle/2@5"
      onDeparture={nothing}
      onChangeDestination={nothing}
      onRetry={nothing}
      onClose={nothing}
    />
  );

  it("**掛け合わせた数には、必ず注記を添える**", () => {
    const text = textOf(panel());
    expect(text).toContain("両方うまくいく可能性 20%");
    expect(text).toContain("掛け合わせた値です。");
    expect(text).toContain("20:15 時点の観測にもとづく予測");
  });

  it("両端の時刻・確率・台数と、代わりのポートを距離つきで出す", () => {
    const text = textOf(panel());
    expect(text).toContain("20:26 出発 → 20:38 到着");
    expect(text).toContain("借りられる可能性 90%");
    expect(text).toContain("返せる可能性 20%");
    expect(text).toContain("代わり徒歩 120 m20%");
    expect(text).toContain("自転車 12 分");
    expect(text).toContain("直線距離からの概算です");
  });

  it("片方の予測が無ければ、掛け合わせた数を出さない", () => {
    const text = textOf(panel(testTrip({ to: testStation({ station_id: "2", forecast: null }) })));
    expect(text).not.toContain("両方うまくいく可能性");
    expect(text).toContain("借りられる可能性 90%");
  });

  it("**出典は、その行程の事業者のぶんだけ**", () => {
    const text = textOf(panel());
    expect(text).toContain("ドコモ・バイクシェア バイクシェア関連情報");
    expect(text).not.toContain("ハローサイクリング");
  });
});

describe("行き先を選ぶ欄", () => {
  const panel = (candidate: StationCurrent | null) => (
    <DestinationPanel
      texts={JA}
      candidate={candidate}
      feed={FEED}
      now={TEST_NOW}
      onDecide={nothing}
      onAbout={nothing}
      onClose={nothing}
    />
  );

  it("**どの欄からも、出典へ進める**（iPhone の行き先の欄と同じ決まり）", () => {
    expect(textOf(panel(null))).toContain("データについて");
  });

  it("候補を選ぶまで、「このポートに返す」は押せない", () => {
    expect(renderToStaticMarkup(panel(null))).toContain("disabled");
    expect(renderToStaticMarkup(panel(testStation()))).not.toContain("disabled");
    expect(textOf(panel(testStation()))).toContain("テスト返せる5台1 分前の観測");
  });
});

describe("読み上げの知らせ", () => {
  it("**開いたときは言わない。行程の答えだけは、はじめの 1 回も言う**", () => {
    expect(textOf(<Announcer trigger="30" text="20:51 に着いたら" />)).toBe("");
    expect(textOf(<Announcer trigger="a@5" text="両方うまくいく" says_first />)).toBe(
      "両方うまくいく",
    );
    expect(textOf(<Announcer trigger="a@5" text={null} says_first />)).toBe("");
  });
});

describe("着く時刻の欄", () => {
  const card = (arrival: Date | null, shows_numbers = true, is_old = false, in_min = 30) => (
    <ControlCard
      texts={JA}
      stop_min={30}
      arrival={arrival}
      in_min={in_min}
      basis={arrival === null ? null : addMinutes(TEST_NOW, -6)}
      is_old={is_old}
      is_playing={false}
      is_loading={false}
      shows_numbers={shows_numbers}
      onStop={nothing}
      onPlay={nothing}
      onAbout={nothing}
    />
  );

  it("数字がいつの話かと、何時の観測に基づくかを言う", () => {
    const text = textOf(card(ARRIVAL));
    expect(text).toContain("20:51 に着いたら30 分後");
    expect(text).toContain("20:15 時点の観測にもとづく予測");
    expect(text).toContain("数字は確率（%）");
  });

  it("**「何分後」は、目盛りではなく、数字の時刻から言う**（サーバーは 5 分きざみに丸める）", () => {
    expect(textOf(card(ARRIVAL, true, false, 35))).toContain("20:51 に着いたら35 分後");
  });

  it("予測がまだ無いときは、時刻を作らない", () => {
    const text = textOf(card(null));
    expect(text).toContain("30 分後に着いたら");
    expect(text).not.toMatch(/\d+:\d+/);
  });

  it("取り直せずにいる間は、「30 分後」と言わない（もう 30 分後ではない）", () => {
    const text = textOf(card(ARRIVAL, true, true));
    expect(text).toContain("20:51 に着いたら");
    expect(text).not.toContain("30 分後");
  });

  it("**ポートの数を出しているときは、「%」と書かず、再生もしない**", () => {
    expect(textOf(card(ARRIVAL, false))).not.toContain("%");
    expect(renderToStaticMarkup(card(ARRIVAL, false))).toMatch(/<button[^>]*disabled=""[^>]*>/);
    expect(renderToStaticMarkup(card(ARRIVAL))).not.toContain("disabled");
  });
});

describe("一覧", () => {
  it("**地図の印と同じ中身を、字で持つ**（読み上げは、確率と段の言葉）", () => {
    const pins = portPins({
      stations: [testStation()],
      feeds: [FEED],
      intent: "borrow",
      arrival: ARRIVAL,
    });
    const rows = pins.map((pin) =>
      portRow(pin, "borrow", { feeds: [FEED], now: TEST_NOW, texts: JA }),
    );
    const list = (
      <PortList texts={JA} rows={rows} total={9} note={null} is_open onChoose={nothing} />
    );
    const text = textOf(list);
    expect(text).toContain("9 か所のうち、真ん中に近い 1 か所");
    expect(text).toContain("借りられる可能性 90%、ほぼ大丈夫");
    expect(text).toContain("テストNOLL（ドコモ・バイクシェア）借りられる3台1 分前の観測");
  });
});

describe("データについて", () => {
  const dialog = (texts = JA, contact: string | null = "support@example.com") => (
    <AboutDialog texts={texts} is_open={false} contact_email={contact} onClose={nothing} />
  );

  it("**出典と ODPT の通知文を、ぜんぶそのまま出す**（日本語でも英語でも）", () => {
    for (const texts of [JA, EN]) {
      const text = textOf(dialog(texts));
      for (const line of [...ATTRIBUTIONS.map(formatCredit), ...ODPT_NOTICE_LINES]) {
        expect(text).toContain(line);
      }
      expect(text).toContain("support@example.com");
    }
  });

  it("問い合わせ先がビルドに無ければ、架空の宛先を出さない", () => {
    expect(textOf(dialog(JA, null))).toContain("お問い合わせ先は準備中です。");
  });

  it("**地図の出典は、下に敷く 2 つとも載せ、地図の上には使っているほうを出す**", () => {
    const text = textOf(dialog());
    for (const credit of Object.values(MAP_CREDITS).flat()) {
      expect(text).toContain(credit.label);
    }
    expect(textOf(<MapCredit texts={JA} base_map="gsi" />)).toContain("国土地理院");
    expect(textOf(<MapCredit texts={JA} base_map="openfreemap" />)).toContain("OpenStreetMap");
    expect(textOf(<MapCredit texts={JA} base_map={null} />)).toBe("");
  });
});

describe("地図の上の 1 行", () => {
  const line = (overrides: Partial<Parameters<typeof StatusLine>[0]>) =>
    textOf(
      <StatusLine
        texts={JA}
        plan={null}
        answer={EMPTY}
        is_preparing={false}
        count={0}
        old_min={null}
        mode="ports"
        has_map
        notice={null}
        onRetry={nothing}
        {...overrides}
      />,
    );

  it("何も言うことが無ければ、何も出さない", () => {
    expect(line({})).toBe("");
  });

  it("再生の準備を待っている間は、そう出す", () => {
    expect(line({ is_preparing: true })).toBe("読み込み中…");
  });

  it("失敗は理由と「もう一度」。**失敗のほうを、ほかの知らせより先に言う**", () => {
    const failure = { kind: "rate_limited" } as const;
    const answer = { ...EMPTY, path: "/v1/x", failure } as const;
    const text = line({ answer, notice: "現在地を取得できませんでした。" });
    expect(text).toContain("混み合っています");
    expect(text).toContain("もう一度読み込む");
    expect(text).not.toContain("現在地");
  });

  it("**取り直せずにいる予測は、何分前のものかを添えて残す**", () => {
    const answer = loaded(testStations());
    expect(line({ answer, count: 1 })).toBe("");
    const text = line({ answer, count: 1, old_min: 7 });
    expect(text).toContain("新しい予測を取れていません。7 分前のものを出しています。");
    expect(text).toContain("もう一度読み込む");
  });

  it("**止まっている事業者を、名前で言う**", () => {
    const feeds = [testFeed("docomo-cycle", true), testFeed("hellocycling")];
    const text = line({ answer: loaded(testStations({ feeds })), count: 1 });
    expect(text).toBe("NOLL（ドコモ・バイクシェア）のデータの更新が滞っています。");
  });

  it("広すぎるときは、拡大するように言う", () => {
    expect(line({ plan: { kind: "too_wide" } })).toContain("地図を拡大すると");
  });

  it("**行程を見ている間は、範囲やポートの数のことを言わない**（地図の数字は、代わりの確率）", () => {
    const answer = loaded(testCells());
    expect(line({ answer, count: 3 })).toContain("数字はポートの数です");
    expect(line({ answer, count: 3, mode: "destination" })).toContain("行き先を選べます");
    expect(line({ answer, count: 3, mode: "trip" })).toBe("");
    expect(line({ plan: { kind: "too_wide" }, mode: "trip" })).toBe("");
  });

  it("**地図が出ない端末でも、更新の滞りのほうを先に言う**", () => {
    const feeds = [testFeed("docomo-cycle", true)];
    const text = line({ answer: loaded(testStations({ feeds })), count: 1, has_map: false });
    expect(text).toContain("更新が滞っています");
    expect(line({ answer: loaded(testStations()), count: 1, has_map: false })).toContain(
      "地図を出せません",
    );
  });
});
