import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ConfigOut } from "../../api/client";
import type { StepId } from "../../steps";
import type { StationOut } from "../location/api";
import LocationStep from "../location/LocationStep";
import type { JobApi } from "./api";
import { config, station, stationSel, status } from "./fixtures";
import JobFlow from "./JobFlow";
import { parseReport } from "./report";

const lf = vi.hoisted(() => {
  const map: Record<string, unknown> = {};
  for (const k of ["addTo", "bindTooltip", "setView", "clearLayers", "on"]) map[k] = () => map;
  map.remove = () => undefined;
  map.stop = () => undefined;
  map.getZoom = () => 2;
  return map;
});
vi.mock("leaflet", () => ({
  default: { map: () => lf, tileLayer: () => lf, layerGroup: () => lf, circleMarker: () => lf, marker: () => lf },
}));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const PROVIDERS = [
  { code: 88, name: "Algeria (Bulletin Meteorologique de Algerie)" },
  { code: 158, name: "Met Éireann" },
  { code: 253, name: "KNMI (Royal Netherlands Meteorological Institute)" },
  { code: 272, name: "National Norwegian meteorological database" },
  { code: 297, name: "Stockholm University" },
  { code: 331, name: "Met Norway" },
  { code: 332, name: "Provider 332 (tester)" },
];

describe("tester T32: report.json parsing", () => {
  it("keeps the licensing block, with counts and every provider", () => {
    const r = parseReport({
      licensing: {
        non_us_rule: true,
        restricted: [
          { variable: "dry_bulb_c", hours: 7 },
          { variable: "wind_speed_ms", hours: 3 },
        ],
        cc_by_providers: PROVIDERS,
      },
    });
    expect(r?.licensing?.nonUsRule).toBe(true);
    expect(r?.licensing?.restricted).toEqual([
      { variable: "dry_bulb_c", hours: 7 },
      { variable: "wind_speed_ms", hours: 3 },
    ]);
    expect(r?.licensing?.ccByProviders).toHaveLength(7);
  });

  it("is null when the report has no licensing block, and tolerates junk", () => {
    expect(parseReport({})?.licensing).toBeNull();
    const r = parseReport({ licensing: { restricted: [1, null, { variable: "x" }], cc_by_providers: ["a"] } });
    expect(r?.licensing).toEqual({
      nonUsRule: false,
      switchedToReanalysis: false,
      restricted: [{ variable: "x", hours: 0 }],
      excluded357: [],
      ccByProviders: [],
    });
  });
});

describe("tester T32: report panel in the download step", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());
  const tick = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  async function download(report: unknown) {
    const jobs: JobApi = {
      createJob: vi.fn().mockResolvedValue({ job_id: "jobL" }),
      job: vi.fn().mockResolvedValue(
        status({ job_id: "jobL", state: "succeeded", progress: 1, files: [{ name: "x.epw", size_bytes: 10 }] }),
      ),
      report: vi.fn().mockResolvedValue(report),
    };
    const view = (step: StepId) => (
      <JobFlow
        step={step}
        selection={stationSel}
        onNavigate={vi.fn()}
        jobs={jobs}
        loadConfig={() => Promise.resolve(config)}
        upload={vi.fn()}
        pollMs={1500}
        now={() => new Date("2026-12-10T12:00:00")}
      />
    );
    const r = render(view("product"));
    await tick(0);
    r.rerender(view("run"));
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await tick(0);
    r.rerender(view("progress"));
    await tick(0);
    r.rerender(view("download"));
    await tick(0);
  }

  it("says the whole run was switched to reanalysis and gives the hours", async () => {
    await download({
      sources: [],
      licensing: {
        non_us_rule: true,
        switched_to_reanalysis: true,
        restricted: [
          { variable: "dry_bulb_c", hours: 41 },
          { variable: "wind_speed_ms", hours: 5 },
        ],
        cc_by_providers: [],
      },
    });
    expect(screen.getByRole("heading", { name: "Data licensing" })).toBeInTheDocument();
    expect(screen.getByText(/switched to reanalysis mode/)).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Licence restricted hours" });
    expect(within(list).getByText(/dry_bulb_c: 41 hours/)).toBeInTheDocument();
    expect(within(list).getByText(/wind_speed_ms: 5 hours/)).toBeInTheDocument();
    expect(screen.queryByText(/replaced from ERA5/)).toBeNull();
  });

  it("a non-US run that kept station mode says so", async () => {
    await download({ sources: [], licensing: { non_us_rule: true, cc_by_providers: PROVIDERS } });
    expect(screen.getByText(/so station mode was kept/)).toBeInTheDocument();
    expect(screen.queryByText(/switched to reanalysis/)).toBeNull();
  });

  it("a US run with source 357 shows the exclusion and no 'outside the US' text", async () => {
    await download({
      sources: [],
      licensing: {
        non_us_rule: false,
        excluded_357: [{ variable: "dry_bulb_c", hours: 9 }],
        cc_by_providers: [],
      },
    });
    expect(screen.getByRole("list", { name: "Excluded source 357 hours" })).toHaveTextContent(/9 hours from source 357/);
    expect(screen.queryByText(/outside the US/)).toBeNull();
    expect(screen.queryByText(/CC BY providers:/)).toBeNull();
  });

  it("no licensing block: no licensing heading", async () => {
    await download({ sources: [] });
    expect(screen.queryByRole("heading", { name: "Data licensing" })).toBeNull();
  });
});

describe("tester T32: station notice in the location step", () => {
  const cfg = { tile_url: "https://t.test/{z}/{x}/{y}.png", tile_attribution: "x" } as ConfigOut;
  const us: StationOut = { ...station, id: "USW00094846", name: "CHICAGO OHARE", licence_hint: "observed" };
  const au: StationOut = { ...station, id: "ASN00023034", name: "ADELAIDE AP", country: "AS", licence_hint: "may_use_reanalysis" };

  function mount(hit: StationOut) {
    const stations = {
      searchStations: vi.fn(async () => [hit]),
      nearbyStations: vi.fn(async () => [{ distance_km: 2, station: hit }]),
    };
    render(<LocationStep stations={stations} loadConfig={async () => cfg} debounceMs={20} onChange={vi.fn()} />);
  }

  async function pick(name: RegExp) {
    fireEvent.change(screen.getByLabelText(/Search stations/), { target: { value: "ab" } });
    fireEvent.click(await screen.findByRole("button", { name }));
  }

  it("a non-US station shows the notice", async () => {
    mount(au);
    await pick(/ADELAIDE/);
    const note = await screen.findByLabelText("Data licensing notice");
    expect(note).toHaveTextContent(/outside the US/);
    expect(note).toHaveTextContent(/switched to reanalysis mode/);
  });

  it("a US station shows no notice", async () => {
    mount(us);
    await pick(/CHICAGO/);
    await screen.findByRole("list", { name: "Nearby stations" });
    expect(screen.queryByLabelText("Data licensing notice")).toBeNull();
  });
});
