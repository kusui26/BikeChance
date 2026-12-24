/** 試験で使う応答（**試験だけが読む**）。スキーマを通して作るので、`/v1` の形から外れない。 */
import {
  ATTRIBUTIONS,
  stationCurrentSchema,
  stationDetailResponseSchema,
  stationsEndpointResponseSchema,
  tripCheckResponseSchema,
  type FeedStatus,
  type StationCurrent,
} from "@bikechance/shared";

export const TEST_NOW = new Date("2026-12-24T11:21:00Z");
const MADE_AT = "2026-12-24T11:21:00.000Z";
const BASIS = "2026-12-24T11:15:00.000Z";

const FORECAST = {
  p_bike: 0.9,
  p_dock: 0.2,
  confidence: 3,
  base_observed_at: BASIS,
  model_version: "m",
};

export const testStation = (overrides: object = {}): StationCurrent =>
  stationCurrentSchema.parse({
    system_id: "docomo-cycle",
    station_id: "1",
    name: "テスト",
    lat: 35.68,
    lon: 139.76,
    capacity: null,
    capacity_est: 10,
    capacity_days: 7,
    capacity_unbounded: false,
    bikes: 3,
    docks: 5,
    is_installed: true,
    is_renting: true,
    is_returning: true,
    is_present: true,
    observed_at: "2026-12-24T11:20:00.000Z",
    last_changed_at: "2026-12-24T11:00:00.000Z",
    forecast: FORECAST,
    ...overrides,
  });

export const testFeed = (system_id: FeedStatus["system_id"], stale = false): FeedStatus => ({
  system_id,
  display_name: system_id === "docomo-cycle" ? "NOLL（ドコモ・バイクシェア）" : "HELLO CYCLING",
  data_updated_at: "2026-12-24T11:20:00.000Z",
  expected_cadence_s: 300,
  stale_after_s: 960,
  stale,
  capacity_is_dynamic: true,
});

const HORIZONS_MIN = [5, 30, 180];

const creditOf = (system_id: FeedStatus["system_id"]) => ({
  ...ATTRIBUTIONS.find((one) => one.system_id === system_id),
});

export const testDetail = (overrides: object = {}) => {
  const station = testStation();
  return stationDetailResponseSchema.parse({
    api_version: "v1",
    generated_at: MADE_AT,
    station,
    feeds: [testFeed(station.system_id)],
    stale: false,
    recent: [],
    forecast_curve: {
      base_observed_at: BASIS,
      generated_at: "2026-12-24T11:20:00.000Z",
      model_version: "m",
      horizons_min: HORIZONS_MIN,
      p_bike: [0.95, 0.7, 0.3],
      p_dock: [0.1, 0.4, 0.9],
      confidence: 3,
    },
    trend: null,
    official_app: { target: "store", service_name: "NOLL", url: "https://apps.example/noll" },
    attribution_preface: "前置き。",
    attribution: [creditOf(station.system_id)],
    ...overrides,
  });
};

export const testStations = (overrides: object = {}) =>
  stationsEndpointResponseSchema.parse({
    api_version: "v1",
    generated_at: MADE_AT,
    aggregation: "station",
    bbox: { west: 139.75, south: 35.67, east: 139.78, north: 35.69 },
    count: 1,
    stale: false,
    forecast_in_min: 30,
    forecast_unavailable: null,
    stations: [testStation()],
    feeds: [testFeed("docomo-cycle"), testFeed("hellocycling")],
    attribution_preface: "前置き。",
    attribution: [creditOf("docomo-cycle")],
    ...overrides,
  });

const CELL = {
  cell: { west: 139.7, south: 35.6, east: 139.71, north: 35.61 },
  n_stations: 3,
  bikes: 10,
  docks: 12,
  stale: false,
  p_bike: 0.9,
  p_dock: 0.8,
  confidence: 3,
  n_forecast: 3,
};

/** 広く見たときの応答（ポートの代わりに、格子ごとの数）。 */
export const testCells = () =>
  stationsEndpointResponseSchema.parse({
    ...testStations(),
    aggregation: "cell",
    cell_deg: 0.01,
    cells: [CELL],
  });

export const testTrip = (overrides: object = {}) =>
  tripCheckResponseSchema.parse({
    api_version: "v1",
    generated_at: MADE_AT,
    system_id: "docomo-cycle",
    depart_in_min: 5,
    ride_min: 12,
    ride_min_estimated: true,
    arrive_in_min: 17,
    from: testStation(),
    to: testStation({ station_id: "2", name: "行き先", lon: 139.77 }),
    stale: false,
    trip: { p_trip: 0.18, confidence: 3, notice: "掛け合わせた値です。" },
    alternatives: {
      from: [],
      to: [
        {
          station: testStation({ station_id: "3", name: "代わり", lon: 139.771 }),
          distance_m: 120,
        },
      ],
    },
    feeds: [testFeed("docomo-cycle")],
    attribution_preface: "前置き。",
    attribution: [creditOf("docomo-cycle"), creditOf("hellocycling")],
    ...overrides,
  });
