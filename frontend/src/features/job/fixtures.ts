import type { ConfigOut, JobStatus } from "../../api/client";
import type { StationOut } from "../location/api";
import type { LocationSelection } from "../location/LocationStep";

export const config: ConfigOut = {
  cds_configured: true,
  fake_sources: true,
  sources: [],
  tile_url: "https://tiles.example/{z}/{x}/{y}.png",
  tile_attribution: "© Example",
  defaults: {
    short_gap_hours: 6,
    max_fill_share: 0.3,
    tmy_weights: { dry_bulb: 0.2, ghi: 0.5 },
    cooling_percentiles: [0.4, 1, 2],
    heating_percentiles: [99.6, 99],
    clearness: 1,
  },
  limits: {
    amy_max_years: 30,
    tmy_min_years: 3,
    tmy_max_years: 40,
    ddy_max_years: 40,
    upload_max_bytes: 10 * 1024 * 1024,
  },
};

export const station: StationOut = {
  id: "USW00094846",
  name: "CHICAGO OHARE",
  lat: 41.9,
  lon: -87.9,
  country: "US",
  por_start: 1973,
  por_end: 2025,
  mean_completeness: 0.9,
};

export const stationSel: LocationSelection = { mode: "station", station };
export const pointSel: LocationSelection = { mode: "reanalysis", lat: 48.1, lon: 11.6 };

export function status(over: Partial<JobStatus> = {}): JobStatus {
  return {
    job_id: "job1",
    product: "amy",
    state: "queued",
    progress: 0,
    files: [],
    warnings: [],
    ...over,
  };
}
