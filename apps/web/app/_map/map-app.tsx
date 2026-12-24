"use client";
import dynamic from "next/dynamic";
import { useEffect, useRef, useState, type RefObject } from "react";
import type { BaseMapId } from "@/lib/map/base-map";
import type { Lang } from "@/lib/map/copy";
import { textsOf, type Texts } from "@/lib/map/copies";
import type { Panel } from "@/lib/map/panels";
import { portIdOf } from "@/lib/map/station-view";
import { formatHash } from "@/lib/map/url-state";
import { AboutDialog } from "./about-dialog";
import { MapBoundary } from "./map-boundary";
import type { MapCanvasProps } from "./map-canvas";
import { MapCredit } from "./map-credit";
import { Sheet } from "./sheet";
import { Shell } from "./shell";
import { StatusLine } from "./status-line";
import { TopBar } from "./top-bar";
import { useChoosePort } from "./use-choose-port";
import { useFocusReturn } from "./use-focus-return";
import { useMapControl } from "./use-map-control";
import { useNotice } from "./use-notice";
import { useNow } from "./use-now";
import { useScreen, type Screen } from "./use-screen";
import { ZoomButtons } from "./zoom-buttons";
import styles from "./map.module.css";

/** 地図の部品は大きいので、後から読む。**予測は、それを待たずに頼み始める。** */
const MapCanvas = dynamic<MapCanvasProps>(
  () =>
    import("./map-canvas").then(
      ({ MapCanvas: Canvas }) => Canvas,
      () => NoMap,
    ),
  { ssr: false },
);

/** 地図の部品が届かなかったとき。**一覧だけで使えるようにする**（画面ごと止めない）。 */
const NoMap = ({ onReady }: MapCanvasProps) => {
  useEffect(() => onReady(null), [onReady]);
  return null;
};

type Props = { readonly lang: Lang; readonly contact_email: string | null };

/** Web アプリの地図の画面（D-61）。 */
export const MapApp = ({ lang, contact_email }: Props) => {
  const now = useNow();
  const texts = textsOf(lang);
  useEffect(() => {
    // ページの枠（`layout.tsx`）は日本語。英語の画面では、ページの言語も英語と伝える
    document.documentElement.lang = lang;
  }, [lang]);
  return now === null ? (
    <Shell texts={texts} />
  ) : (
    <MapScreen texts={texts} now={now} contact_email={contact_email} />
  );
};

type ScreenProps = {
  readonly texts: Texts;
  readonly now: Date;
  readonly contact_email: string | null;
};

const MapScreen = ({ texts, now, contact_email }: ScreenProps) => {
  const { notice, notify } = useNotice();
  const screen = useScreen(texts, now, notify);
  const [sheet, map_box] = [useRef<HTMLDivElement>(null), useRef<HTMLDivElement>(null)];
  const [base_map, setBaseMap] = useState<BaseMapId | null>(null);
  const [is_list_open, setListOpen] = useState(false);
  const [is_about_open, setAboutOpen] = useState(false);
  const control = useMapControl({ ui: texts.ui, screen, sheet, map_box, notify });
  const { view, location } = control;
  const rememberOpener = useSheetFollowsPanel(sheet, screen.choice.panel);
  const { choosePort, tapMarker } = useChoosePort(screen, view, rememberOpener);
  const toggleList = (): void => setListOpen((held) => !held);

  return (
    <main className={styles.app} lang={texts.copy.lang}>
      <div className={styles.overlay}>
        <Top
          texts={texts}
          screen={screen}
          has_map={view !== null}
          is_list_open={is_list_open}
          onLocate={location.locate}
          onList={toggleList}
        />
        <Status texts={texts} screen={screen} has_map={view !== null} notice={notice} />
        <Sheet
          texts={texts}
          now={now}
          screen={screen}
          box={sheet}
          is_list_open={is_list_open || view === null}
          onChoosePort={choosePort}
          onAbout={() => setAboutOpen(true)}
        />
        {view ? <ZoomButtons texts={texts} view={view} /> : null}
        <MapCredit texts={texts} base_map={base_map} />
      </div>
      <div ref={map_box} className={styles.mapArea}>
        <MapBoundary onFail={() => control.setView(null)}>
          <MapCanvas
            lang={texts.copy.lang}
            label={texts.ui.map_label}
            list={screen.markers}
            here={location.here}
            handlers={{
              startAt: control.startAt,
              onMove: control.onMove,
              onTap: tapMarker,
              onBaseMap: setBaseMap,
              coveredPx: control.coveredPx,
            }}
            onReady={control.setView}
          />
        </MapBoundary>
      </div>
      <AboutDialog
        texts={texts}
        is_open={is_about_open}
        contact_email={contact_email}
        onClose={() => setAboutOpen(false)}
      />
    </main>
  );
};

// ── 欄が替わったとき ────────────────────────────────────────────

const panelKey = (panel: Panel | null): string =>
  panel?.kind === "port" ? portIdOf(panel.port) : (panel?.kind ?? "");

/** 欄が替わったら上から見せ、閉じたら、開く前に居た所へ焦点を戻す。 */
const useSheetFollowsPanel = (sheet: RefObject<HTMLElement | null>, panel: Panel | null) => {
  const key = panelKey(panel);
  useEffect(() => {
    if (sheet.current !== null) sheet.current.scrollTop = 0;
  }, [sheet, key]);
  return useFocusReturn(sheet, panel !== null);
};

// ── 上の段 ──────────────────────────────────────────────────────

/** ポートと行程を見ている間は、一覧を出さない。 */
const canList = (panel: Panel | null): boolean => panel === null || panel.kind === "destination";

/** 選んでいるものを持ったまま、もう片方の言語で開く。 */
const otherLangUrl = (texts: Texts, { choice }: Screen): string => {
  const [first] = choice.panels;
  const port = first?.kind === "port" ? first.port : null;
  const path = texts.copy.lang === "ja" ? "/en/map" : "/map";
  return `${path}${formatHash({ ...choice, port })}`;
};

type TopProps = {
  readonly texts: Texts;
  readonly screen: Screen;
  readonly has_map: boolean;
  readonly is_list_open: boolean;
  readonly onLocate: () => void;
  readonly onList: () => void;
};

const Top = ({ screen, has_map, ...rest }: TopProps) => {
  const { choice } = screen;
  return (
    <TopBar
      {...rest}
      intent={choice.intent}
      shows_intent={choice.panel === null || choice.panel.kind === "port"}
      shows_list={has_map && canList(choice.panel)}
      other_lang_url={otherLangUrl(rest.texts, screen)}
      onIntent={(intent) => choice.change({ intent })}
    />
  );
};

// ── 地図の上の 1 行 ─────────────────────────────────────────────

type StatusProps = {
  readonly texts: Texts;
  readonly screen: Screen;
  readonly has_map: boolean;
  readonly notice: string | null;
};

const modeOf = (panel: Panel | null): "ports" | "destination" | "trip" =>
  panel === null || panel.kind === "port" ? "ports" : panel.kind;

const Status = ({ texts, screen, has_map, notice }: StatusProps) => {
  const { data, playback } = screen;
  return (
    <StatusLine
      texts={texts}
      plan={screen.viewport.plan}
      answer={screen.answer}
      is_preparing={playback.is_preparing}
      count={data.pins.length + data.cells.length}
      old_min={screen.old_min}
      mode={modeOf(screen.choice.panel)}
      has_map={has_map}
      notice={notice}
      onRetry={screen.retry}
    />
  );
};
