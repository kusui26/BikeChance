import { stationCurrentSchema } from "@bikechance/shared";
import { describe, expect, it } from "vitest";
import {
  changeDeparture,
  changeDestination,
  chooseDestination,
  decideDestination,
  openPort,
  pickCandidate,
  topPanel,
  trimTo,
  type Panels,
} from "./panels";

const station = (station_id: string, system_id = "docomo-cycle") =>
  stationCurrentSchema.parse({
    system_id,
    station_id,
    name: station_id,
    lat: 35.68,
    lon: 139.76,
    capacity: null,
    capacity_est: null,
    capacity_days: null,
    capacity_unbounded: false,
    bikes: 1,
    docks: 1,
    is_installed: true,
    is_renting: true,
    is_returning: true,
    is_present: true,
    observed_at: null,
    last_changed_at: "2026-12-24T11:00:00.000Z",
    forecast: null,
  });

const NONE: Panels = [];
const port = (station_id: string) => ({ system_id: "docomo-cycle", station_id }) as const;
const atPort = openPort(NONE, port("1"));
const choosing = chooseDestination(atPort, station("1"));
const kinds = (panels: Panels) => panels.map((panel) => panel.kind);

describe("欄の重なり", () => {
  it("別のポートを押したら差し替える。重ねない", () => {
    expect(openPort(atPort, port("2"))).toEqual([{ kind: "port", port: port("2") }]);
  });

  it("行き先を選んで決めると、行程に替わる。戻るとポートの画面に帰る", () => {
    const trip = decideDestination(pickCandidate(choosing, station("2")));
    expect(kinds(trip)).toEqual(["port", "trip"]);
    expect(topPanel(trip)).toMatchObject({ departure_min: 5, destination: { station_id: "2" } });
    expect(trimTo(trip, 1)).toEqual(atPort);
  });

  it("**候補を選ばないと決まらない。出発のポートと、よその事業者は選べない**", () => {
    expect(decideDestination(choosing)).toBe(choosing);
    expect(pickCandidate(choosing, station("1"))).toBe(choosing);
    expect(pickCandidate(choosing, station("9", "hellocycling"))).toBe(choosing);
  });

  it("行き先を選び直す・出発を替える", () => {
    const trip = decideDestination(pickCandidate(choosing, station("2")));
    expect(topPanel(changeDeparture(trip, 60))).toMatchObject({ departure_min: 60 });
    expect(topPanel(changeDestination(trip))).toMatchObject({
      kind: "destination",
      candidate: null,
    });
  });

  it("その欄が開いていないときの操作は、何も変えない", () => {
    expect(pickCandidate(atPort, station("2"))).toBe(atPort);
    expect(changeDestination(atPort)).toBe(atPort);
    expect(changeDeparture(atPort, 60)).toBe(atPort);
  });

  it("戻りすぎても、空より減らない", () => {
    expect(trimTo(choosing, 0)).toEqual([]);
    expect(trimTo(choosing, -1)).toEqual([]);
    expect(trimTo(atPort, 5)).toEqual(atPort);
  });
});
