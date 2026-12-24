"use client";
import { formatCredit } from "@bikechance/shared";
import type { DepartureStop } from "@/lib/map/arrival";
import type { Intent } from "@/lib/map/chance";
import { clockText } from "@/lib/map/clock";
import { failureText, type Texts } from "@/lib/map/copies";
import type { LoadState } from "@/lib/map/loader";
import { BAND_TEXT_COLORS } from "@/lib/map/pin-images";
import type { ChanceOrReason, TripAlternative, TripEndpoint, TripPlan } from "@/lib/map/trip";
import { Announcer } from "./announcer";
import { CountText, FreshnessText } from "./chance-text";
import { DepartureChoice } from "./choices";
import { BikeIcon } from "./icons";
import { Failure, PanelFrame } from "./panel-frame";
import type { TripAnswer } from "./use-loader";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly answer: LoadState<TripAnswer>;
  readonly plan: TripPlan | null;
  readonly departure_min: DepartureStop;
  /** 選んでいる行き先と出発。替わったときだけ、答えを読み上げる。 */
  readonly trigger: string;
  readonly onDeparture: (stop: DepartureStop) => void;
  readonly onChangeDestination: () => void;
  readonly onRetry: () => void;
  readonly onClose: () => void;
};

/** 行程チェック：出発で借りられて、到着で返せるか。 */
export const TripPanel = (props: Props) => {
  const { texts, answer, plan } = props;
  return (
    <PanelFrame texts={texts} title={texts.ui.trip_title} onClose={props.onClose}>
      <DepartureChoice
        texts={texts}
        departure_min={props.departure_min}
        onChoose={props.onDeparture}
      />
      {answer.failure === null ? null : (
        <Failure
          text={failureText(answer.failure, texts)}
          retry_label={texts.ui.retry}
          onRetry={props.onRetry}
        />
      )}
      {answer.is_loading ? <p className={styles.muted}>{texts.ui.loading}</p> : null}
      <Announcer
        trigger={props.trigger}
        text={plan === null || answer.is_loading ? null : spokenOf(texts, plan)}
        is_async
        says_first
      />
      {plan === null ? null : <Plan texts={texts} plan={plan} />}
      <button type="button" className={styles.secondary} onClick={props.onChangeDestination}>
        {texts.ui.change_destination}
      </button>
      {answer.value === null ? null : <Credit texts={texts} answer={answer.value} />}
    </PanelFrame>
  );
};

const Plan = ({ texts, plan }: { readonly texts: Texts; readonly plan: TripPlan }) => (
  <>
    <Outcome texts={texts} plan={plan} />
    <Endpoint texts={texts} label={texts.ui.origin} endpoint={plan.from} />
    <Ride texts={texts} ride={plan.ride} />
    <Endpoint texts={texts} label={texts.ui.destination} endpoint={plan.to} />
  </>
);

const windowOf = ({ copy }: Texts, { from, to }: TripPlan): string =>
  copy.trip.window(clockText(from.at), clockText(to.at));

const spokenOf = (texts: Texts, plan: TripPlan): string => {
  const { copy } = texts;
  const { outcome } = plan;
  const answer =
    outcome === null
      ? copy.trip.unavailable
      : `${copy.trip.outcome(outcome.percent)} ${copy.band[outcome.band]}`;
  return `${windowOf(texts, plan)} ${answer}`;
};

const Outcome = ({ texts, plan }: { readonly texts: Texts; readonly plan: TripPlan }) => {
  const { copy } = texts;
  const { outcome } = plan;
  return (
    <section className={styles.block}>
      <p className={styles.headlineWhen}>{windowOf(texts, plan)}</p>
      {outcome === null ? (
        <p className={styles.muted}>{copy.trip.unavailable}</p>
      ) : (
        <>
          <p className={styles.headline} style={{ color: BAND_TEXT_COLORS[outcome.band] }}>
            {copy.trip.outcome(outcome.percent)}
          </p>
          <p className={styles.headlineBand}>
            {copy.band[outcome.band]}
            {outcome.is_reference ? <span className={styles.badge}>{copy.reference}</span> : null}
          </p>
          <p className={styles.fine}>{copy.trip.notice(outcome.notice)}</p>
        </>
      )}
      {plan.basis === null ? null : (
        <p className={styles.fine}>{copy.basis(clockText(plan.basis))}</p>
      )}
    </section>
  );
};

/** 自転車の区間。**概算のときは、そう言う**（到着の時刻が、ここで決まるため）。 */
const Ride = ({ texts, ride }: { readonly texts: Texts; readonly ride: TripPlan["ride"] }) => (
  <p className={styles.ride}>
    <BikeIcon />
    <span>
      {texts.copy.trip.ride(ride.minutes)}
      {ride.is_estimated ? <small>{texts.copy.trip.ride_estimated}</small> : null}
    </span>
  </p>
);

const Endpoint = ({
  texts,
  label,
  endpoint,
}: {
  readonly texts: Texts;
  readonly label: string;
  readonly endpoint: TripEndpoint;
}) => (
  <section className={styles.card}>
    <h3 className={styles.cardTitle}>
      <small>
        {label} {clockText(endpoint.at)}
      </small>
      {endpoint.station.name ?? texts.copy.unnamed}
    </h3>
    <ChanceLine texts={texts} chance={endpoint.chance} intent={endpoint.intent} />
    <p className={styles.cardNow}>
      <span>{texts.ui.now}</span>
      <CountText texts={texts} view={endpoint.count} />
      <FreshnessText texts={texts} freshness={endpoint.freshness} />
    </p>
    <Alternatives texts={texts} endpoint={endpoint} />
  </section>
);

const ChanceLine = ({
  texts,
  chance,
  intent,
}: {
  readonly texts: Texts;
  readonly chance: ChanceOrReason;
  readonly intent: Intent;
}) =>
  typeof chance === "string" ? (
    <p className={styles.muted}>{texts.copy.bars[chance]}</p>
  ) : (
    <p className={styles.cardChance} style={{ color: BAND_TEXT_COLORS[chance.band] }}>
      {texts.copy.chance(intent, chance.percent)}
      <small>{texts.copy.band[chance.band]}</small>
    </p>
  );

const Alternatives = ({
  texts,
  endpoint,
}: {
  readonly texts: Texts;
  readonly endpoint: TripEndpoint;
}) =>
  endpoint.alternatives.length === 0 ? null : (
    <>
      <h4 className={styles.altTitle}>{texts.ui.alternatives}</h4>
      <ul className={styles.alternatives}>
        {endpoint.alternatives.map((one) => (
          <Alternative key={one.station.station_id} texts={texts} alternative={one} />
        ))}
      </ul>
    </>
  );

const Alternative = ({
  texts,
  alternative,
}: {
  readonly texts: Texts;
  readonly alternative: TripAlternative;
}) => {
  const { chance, station, distance_m } = alternative;
  return (
    <li>
      <span>
        {station.name ?? texts.copy.unnamed}
        <small>
          {texts.ui.walk} {texts.copy.trip.walk(distance_m)}
        </small>
      </span>
      {typeof chance === "string" ? (
        <b>—</b>
      ) : (
        <b style={{ color: BAND_TEXT_COLORS[chance.band] }}>{chance.percent}%</b>
      )}
    </li>
  );
};

/** **出典の表示は義務**（CC BY 4.0）。この行程の事業者のぶんだけ。 */
const Credit = ({ texts, answer }: { readonly texts: Texts; readonly answer: TripAnswer }) => (
  <section className={styles.block}>
    <h3 className={styles.sectionTitle}>{texts.ui.credit_title}</h3>
    <p className={styles.fine} lang="ja">
      {answer.attribution_preface}
      {answer.attribution
        .filter((one) => one.system_id === answer.system_id)
        .map(formatCredit)
        .join("、")}
    </p>
  </section>
);
