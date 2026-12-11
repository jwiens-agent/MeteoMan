import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConfigOut } from "../../api/client";
import type { NearbyOut, StationOut } from "./api";
import LocationStep from "./LocationStep";

type Click = (e: { latlng: { lat: number; lng: number; wrap: () => { lat: number; lng: number } } }) => void;
const lf = vi.hoisted(() => {
  const state: { click: null | ((e: { latlng: { lat: number; lng: number; wrap: () => { lat: number; lng: number } } }) => void) } = { click: null };
  const map: Record<string, unknown> = {};
  for (const k of ["addTo", "bindTooltip", "setView", "clearLayers"]) map[k] = () => map;
  map.on = (ev: string, cb: Click) => {
    if (ev === "click") state.click = cb;
    return map;
  };
  map.remove = () => undefined;
  map.stop = () => undefined;
  map.getZoom = () => 2;
  const tileLayer = vi.fn(() => map);
  return { state, map, tileLayer };
});
vi.mock("leaflet", () => ({
  default: {
    map: () => lf.map,
    tileLayer: lf.tileLayer,
    layerGroup: () => lf.map,
    circleMarker: () => lf.map,
    marker: () => lf.map,
  },
}));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const cfg = { tile_url: "https://t.test/{z}/{x}/{y}.png", tile_attribution: "© Tester Tiles" } as ConfigOut;
const st = (id: string, name: string): StationOut => ({
  id, name, lat: 40.1, lon: -88.2, country: "US", por_start: 1950, por_end: 2020, mean_completeness: 0.75,
});
const hit = st("USW00000001", "SPRINGFIELD AP");
const near: NearbyOut[] = [{ distance_km: 5.55, station: st("USW00000002", "NEARBY ONE") }];

function setup() {
  const stations = {
    searchStations: vi.fn(async (q: string) => {
      void q;
      return [hit];
    }),
    nearbyStations: vi.fn(async () => near),
  };
  const onChange = vi.fn();
  render(<LocationStep stations={stations} loadConfig={async () => cfg} debounceMs={40} onChange={onChange} />);
  return { stations, onChange };
}

beforeEach(() => {
  lf.state.click = null;
  lf.tileLayer.mockClear();
});

describe("T28 acceptance (tester)", () => {
  it("debounced search then select result", async () => {
    const { stations, onChange } = setup();
    const box = screen.getByLabelText(/Search stations/);
    fireEvent.change(box, { target: { value: "spr" } });
    fireEvent.change(box, { target: { value: "spri" } });
    fireEvent.change(box, { target: { value: "sprin" } });
    expect(stations.searchStations).not.toHaveBeenCalled();
    await waitFor(() => expect(stations.searchStations).toHaveBeenCalledTimes(1));
    expect(stations.searchStations).toHaveBeenCalledWith("sprin");
    fireEvent.click(await screen.findByRole("button", { name: /SPRINGFIELD AP/ }));
    expect(onChange).toHaveBeenLastCalledWith({ mode: "station", station: hit });
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(40.1, -88.2));
  });

  it("map click fills lat/lon and lists nearby stations with POR and completeness", async () => {
    const { stations } = setup();
    await waitFor(() => expect(lf.state.click).not.toBeNull());
    act(() => lf.state.click!({ latlng: { lat: 12.5, lng: 99.25, wrap() { return this; } } }));
    expect(screen.getByLabelText("Latitude")).toHaveValue("12.5");
    expect(screen.getByLabelText("Longitude")).toHaveValue("99.25");
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(12.5, 99.25));
    const list = await screen.findByRole("list", { name: "Nearby stations" });
    expect(within(list).getByText(/1950–2020/)).toBeInTheDocument();
    expect(within(list).getByRole("progressbar")).toHaveValue(75);
  });

  it.each([
    ["95", "10"],
    ["10", "-181"],
    ["abc", "10"],
    ["10", "xyz"],
    ["10", ""],
  ])("invalid lat/lon %s,%s shows an error and makes no call", async (la, lo) => {
    const { stations } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: la } });
    fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: lo } });
    fireEvent.click(screen.getByRole("button", { name: /Find nearby stations/ }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(stations.nearbyStations).not.toHaveBeenCalled();
  });

  it("valid entry queries nearby stations", async () => {
    const { stations } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: "-90" } });
    fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: "180" } });
    fireEvent.click(screen.getByRole("button", { name: /Find nearby stations/ }));
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(-90, 180));
  });

  it("reanalysis choice shows the F3 warning (only after choosing)", async () => {
    const { onChange } = setup();
    await waitFor(() => expect(lf.state.click).not.toBeNull());
    act(() => lf.state.click!({ latlng: { lat: 30, lng: 20, wrap() { return this; } } }));
    expect(screen.queryByText(/smooths local extremes/)).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /Use reanalysis at this point/ }));
    expect(screen.getByRole("status")).toHaveTextContent(/smooths local extremes/);
    expect(onChange).toHaveBeenLastCalledWith({ mode: "reanalysis", lat: 30, lon: 20 });
  });

  it("tile layer and footer attribution come from /api/config", async () => {
    setup();
    await waitFor(() => expect(lf.tileLayer).toHaveBeenCalled());
    expect(lf.tileLayer.mock.calls[0] as unknown[]).toContain(cfg.tile_url);
    expect(screen.getByRole("contentinfo")).toHaveTextContent("© Tester Tiles");
  });

  it("search failure shows an alert", async () => {
    const stations = { searchStations: vi.fn(async () => { throw new Error("boom"); }), nearbyStations: vi.fn(async () => near) };
    render(<LocationStep stations={stations} loadConfig={async () => cfg} debounceMs={20} />);
    fireEvent.change(screen.getByLabelText(/Search stations/), { target: { value: "abc" } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/boom/);
  });
});
