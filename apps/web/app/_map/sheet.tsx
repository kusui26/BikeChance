"use client";
import type { RefObject } from "react";
import type { Texts } from "@/lib/map/copies";
import { pickedAfterTap } from "@/lib/map/outlook";
import {
  changeDeparture,
  changeDestination,
  chooseDestination,
  decideDestination,
} from "@/lib/map/panels";
import { feedOf, portIdOf, type PortId } from "@/lib/map/station-view";
import { Brand } from "./brand";
import { ControlCard } from "./control-card";
import { DestinationPanel } from "./destination-panel";
import { PortList } from "./port-list";
import { PortPanel } from "./port-panel";
import { TripPanel } from "./trip-panel";
import type { Screen } from "./use-screen";
import styles from "./map.module.css";

type Props = {
  readonly texts: Texts;
  readonly now: Date;
  readonly screen: Screen;
  readonly is_list_open: boolean;
  readonly box: RefObject<HTMLDivElement | null>;
  readonly onChoosePort: (id: PortId) => void;
  readonly onAbout: () => void;
};

/** 下の欄（広い画面では左）。**着く時刻 → 開いている欄 → 一覧**の順に積む。 */
export const Sheet = (props: Props) => {
  const { texts, screen } = props;
  const { panel } = screen.choice;
  const showsTime = panel === null || panel.kind === "port";
  const showsList = panel === null || panel.kind === "destination";
  return (
    <div ref={props.box} className={styles.sheet}>
      <Brand texts={texts} />
      {showsTime ? <Controls {...props} is_covered={panel !== null} /> : null}
      <OpenPanel {...props} />
      {showsList ? <List {...props} /> : null}
    </div>
  );
};

/** 着く時刻。狭い画面では、ポートを開いているあいだは隠す（CSS）。 */
const Controls = ({
  texts,
  screen,
  onAbout,
  is_covered,
}: Props & { readonly is_covered: boolean }) => {
  const { choice, data, playback } = screen;
  return (
    <div className={is_covered ? styles.controlsCovered : undefined}>
      <ControlCard
        texts={texts}
        stop_min={choice.stop_min}
        arrival={data.arrival}
        in_min={data.in_min}
        basis={data.basis}
        is_old={screen.is_old}
        is_playing={playback.is_playing}
        is_loading={screen.answer.is_loading}
        shows_numbers={data.pins.length > 0}
        onStop={(stop_min) => {
          playback.stop();
          choice.change({ stop_min });
        }}
        onPlay={playback.toggle}
        onAbout={onAbout}
      />
    </div>
  );
};

const OpenPanel = (props: Props) => {
  const { panel } = props.screen.choice;
  if (panel?.kind === "port") return <Port {...props} />;
  if (panel?.kind === "destination") return <Destination {...props} panel={panel} />;
  if (panel?.kind === "trip") return <Trip {...props} panel={panel} />;
  return null;
};

type PanelOf<Kind> = Extract<Screen["choice"]["panel"], { readonly kind: Kind }>;

const Port = ({ texts, now, screen }: Props) => {
  const { choice, open, picked } = screen;
  const { station, outlook } = open;
  return (
    <PortPanel
      texts={texts}
      station={station}
      feed={open.feed}
      detail={open.detail}
      outlook={outlook}
      intent={choice.intent}
      now={now}
      onTapBar={(bar) => {
        if (outlook !== null) picked.pick(pickedAfterTap(outlook, bar, picked.at));
      }}
      onTrip={() => {
        if (station !== null) choice.changePanels((held) => chooseDestination(held, station));
      }}
      onRetry={open.retry}
      onClose={choice.close}
    />
  );
};

const Destination = ({
  texts,
  now,
  screen,
  panel,
  onAbout,
}: Props & { readonly panel: PanelOf<"destination"> }) => {
  const { choice, data, open } = screen;
  const { origin, candidate } = panel;
  const chosen = candidate === null ? null : portIdOf(candidate);
  // 選んだ後に届いた、新しい行があればそちらを出す
  const latest = data.stations.find((station) => portIdOf(station) === chosen) ?? candidate;
  return (
    <DestinationPanel
      texts={texts}
      candidate={latest}
      feed={feedOf(data.feeds, origin.system_id) ?? open.feed}
      now={now}
      onAbout={onAbout}
      onDecide={() => choice.changePanels(decideDestination)}
      onClose={choice.close}
    />
  );
};

const Trip = ({ texts, screen, panel }: Props & { readonly panel: PanelOf<"trip"> }) => {
  const { choice, trip } = screen;
  return (
    <TripPanel
      texts={texts}
      answer={trip.answer}
      plan={trip.plan}
      trigger={`${portIdOf(panel.destination)}@${panel.departure_min}`}
      departure_min={panel.departure_min}
      onDeparture={(stop) => choice.changePanels((held) => changeDeparture(held, stop))}
      onChangeDestination={() => choice.changePanels(changeDestination)}
      onRetry={trip.retry}
      onClose={choice.close}
    />
  );
};

const List = ({ texts, screen, is_list_open, onChoosePort }: Props) => {
  const { viewport, data, list } = screen;
  const mode = screen.choice.panel === null ? "ports" : "destination";
  const cells_note = data.cells.length > 0 ? texts.ui.cells_note[mode] : null;
  const note = viewport.plan?.kind === "too_wide" ? texts.ui.zoom_in : cells_note;
  return (
    <PortList
      texts={texts}
      rows={list.rows}
      total={list.total}
      note={note}
      is_open={is_list_open}
      onChoose={onChoosePort}
    />
  );
};
