"use client";
import {
  formatCredit,
  type FeedStatus,
  type OfficialApp,
  type StationCurrent,
} from "@bikechance/shared";
import { useMemo, type ReactNode } from "react";
import type { Chance, Intent } from "@/lib/map/chance";
import { clockText } from "@/lib/map/clock";
import { failureText, type Texts } from "@/lib/map/copies";
import type { LoadState } from "@/lib/map/loader";
import type { Outlook } from "@/lib/map/outlook";
import { capacityOf, countView, freshnessOf } from "@/lib/map/station-view";
import { makeTrend } from "@/lib/map/trend";
import { ChanceHeadline, CountText, FreshnessText } from "./chance-text";
import { ForecastBars } from "./forecast-bars";
import { NextIcon, OutIcon, RouteIcon } from "./icons";
import { Failure, PanelFrame } from "./panel-frame";
import { TrendHeat } from "./trend-heat";
import type { StationDetail } from "./use-loader";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly station: StationCurrent | null;
  readonly feed: FeedStatus | undefined;
  readonly detail: LoadState<StationDetail>;
  readonly outlook: Outlook | null;
  readonly intent: Intent;
  readonly now: Date;
  readonly onTapBar: (point: Chance) => void;
  readonly onTrip: () => void;
  readonly onRetry: () => void;
  readonly onClose: () => void;
};

/**
 * ポートの画面。**上から「いま → これから 3 時間 → 次にすること → ふだん」**（iPhone と同じ並び。D-58）。
 */
export const PortPanel = (props: Props) => {
  const { texts, station, detail } = props;
  return (
    <PanelFrame
      texts={texts}
      title={titleOf(props)}
      subtitle={props.feed === undefined ? undefined : texts.copy.service(props.feed)}
      onClose={props.onClose}
    >
      {station === null ? <Waiting {...props} /> : <Body {...props} station={station} />}
      {detail.value === null ? null : <Credit texts={texts} detail={detail.value} />}
    </PanelFrame>
  );
};

const titleOf = ({ texts, station, detail }: Props): string => {
  if (station !== null) return station.name ?? texts.copy.unnamed;
  return detail.failure === null ? texts.ui.loading : texts.ui.port_unavailable;
};

/** 地図に無いポートを、URL から直に開いたとき（詳細が届くまで、名前も分からない）。 */
const Waiting = ({ texts, detail, onRetry }: Props) =>
  detail.failure === null ? (
    <p className={styles.muted}>{texts.ui.loading}</p>
  ) : (
    <Failure
      text={failureText(detail.failure, texts)}
      retry_label={texts.ui.retry}
      onRetry={onRetry}
    />
  );

const Body = (props: Props & { readonly station: StationCurrent }) => (
  <>
    <NowRow {...props} />
    <OutlookBlock {...props} />
    <NextSteps {...props} />
    <TrendBlock {...props} />
    <Facts {...props} />
  </>
);

type BodyProps = Props & { readonly station: StationCurrent };

const NowRow = ({ texts, station, feed, now }: BodyProps) => {
  const freshness = freshnessOf(station, feed, now);
  return (
    <div className={styles.now}>
      <span className={styles.nowTitle}>{texts.ui.now}</span>
      <CountText texts={texts} view={countView(station, "borrow", freshness)} />
      <CountText texts={texts} view={countView(station, "return", freshness)} />
      <FreshnessText texts={texts} freshness={freshness} />
    </div>
  );
};

const OutlookBlock = ({ texts, intent, outlook, onTapBar, onRetry }: BodyProps) => {
  if (outlook === null) return null;
  const { headline } = outlook;
  const footnote = texts.copy.footnote(outlook.footnote, clockText);
  return (
    <section className={styles.block}>
      <h3 className={styles.sectionTitle}>{texts.ui.outlook_title}</h3>
      {headline === null ? null : <ChanceHeadline texts={texts} intent={intent} {...headline} />}
      {outlook.count_has_changed ? (
        <p className={styles.caution}>{texts.copy.count_changed}</p>
      ) : null}
      <Bars texts={texts} intent={intent} outlook={outlook} onTap={onTapBar} onRetry={onRetry} />
      {footnote === null ? null : <p className={styles.fine}>{footnote}</p>}
    </section>
  );
};

const Bars = ({
  texts,
  intent,
  outlook,
  onTap,
  onRetry,
}: {
  readonly texts: Texts;
  readonly intent: Intent;
  readonly outlook: Outlook;
  readonly onTap: (point: Chance) => void;
  readonly onRetry: () => void;
}) => {
  const { bars, headline } = outlook;
  // 棒と同じ高さを取っておく（届いたときに、下の欄が動かない）
  if (bars.kind === "loading") return <div className={styles.barsWaiting}>{texts.ui.loading}</div>;
  if (bars.kind === "failed") {
    return <Failure text={bars.message} retry_label={texts.ui.retry} onRetry={onRetry} />;
  }
  if (bars.kind === "unavailable") {
    return <p className={styles.muted}>{texts.copy.bars[bars.reason]}</p>;
  }
  return (
    <ForecastBars
      texts={texts}
      intent={intent}
      points={bars.timeline.points}
      shown={headline === null || headline.is_map_arrival ? null : headline.chance.arrival}
      mark_index={outlook.map_mark_index}
      onTap={onTap}
    />
  );
};

/** NOLL の公式サイト。**App Store は iPhone でしか使えない**ので、Web では公式サイトへ進む。 */
const NOLL_SITE_URL = "https://docomo-cycle.jp/";

const NextSteps = ({ texts, detail, onTrip }: BodyProps) => {
  const app = detail.value?.official_app ?? null;
  return (
    <ul className={styles.steps}>
      <li>
        <button type="button" className={styles.step} onClick={onTrip}>
          <StepLabel icon={<RouteIcon />} note={texts.ui.check_trip_note}>
            {texts.ui.check_trip}
          </StepLabel>
          <NextIcon />
        </button>
      </li>
      {app === null ? null : <OfficialAppStep texts={texts} app={app} />}
    </ul>
  );
};

const OfficialAppStep = ({ texts, app }: { readonly texts: Texts; readonly app: OfficialApp }) => {
  const opens_port = app.target === "port";
  return (
    <li>
      <a
        className={styles.step}
        href={opens_port ? app.url : NOLL_SITE_URL}
        target="_blank"
        rel="noreferrer"
      >
        <StepLabel
          icon={<OutIcon />}
          note={texts.ui.official_app_note(app.service_name, opens_port)}
        >
          {texts.ui.official_app}
        </StepLabel>
        <OutIcon />
      </a>
    </li>
  );
};

type StepLabelProps = {
  readonly icon: ReactNode;
  readonly note: string;
  readonly children: string;
};

const StepLabel = ({ icon, note, children }: StepLabelProps) => (
  <>
    <span className={styles.stepIcon}>{icon}</span>
    <span className={styles.stepText}>
      {children}
      <small>{note}</small>
    </span>
  </>
);

const TrendBlock = ({ texts, intent, detail, now }: BodyProps) => {
  const trend = detail.value?.trend ?? null;
  const view = useMemo(() => makeTrend(trend, intent, now), [trend, intent, now]);
  if (detail.value === null) return null;
  return (
    <section className={styles.block}>
      <h3 className={styles.sectionTitle}>{texts.copy.trend.title(intent)}</h3>
      <TrendHeat texts={texts} view={view} />
    </section>
  );
};

/** 容量は、固定のラック数を公開している事業者だけに出す（動く数を「容量」と書かない）。 */
const Facts = ({ texts, station, feed }: BodyProps) => {
  const capacity = capacityOf(station, feed);
  if (capacity.kind === "unknown") return null;
  return (
    <section className={styles.block}>
      <h3 className={styles.sectionTitle}>{texts.ui.station_facts}</h3>
      <p className={styles.fact}>
        <span>{texts.ui.capacity}</span>
        <span>{texts.copy.count(capacity).value}</span>
      </p>
      {capacity.kind === "unbounded" ? (
        <p className={styles.fine}>{texts.ui.unbounded_note}</p>
      ) : null}
    </section>
  );
};

/** **出典の表示は義務**（CC BY 4.0）。そのポートの事業者のぶんだけを出す。文は日本語のまま。 */
const Credit = ({ texts, detail }: { readonly texts: Texts; readonly detail: StationDetail }) => (
  <section className={styles.block}>
    <h3 className={styles.sectionTitle}>{texts.ui.credit_title}</h3>
    <p className={styles.fine} lang="ja">
      {detail.attribution_preface}
      {detail.attribution.map(formatCredit).join("、")}
    </p>
  </section>
);
