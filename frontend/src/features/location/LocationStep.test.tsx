import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConfigOut } from "../../api/client";
import type { NearbyOut, StationOut } from "./api";
import LocationStep from "./LocationStep";
import { parseLatLon, REANALYSIS_WARNING } from "./validate";

type ClickHandler = (e: { latlng: { lat: number; lng: number } }) => void;

// A mocked Leaflet: records the click handler so tests can click the map.
const leaflet = vi.hoisted(() => {
  const state: { click: null | ((e: { latlng: { lat: number; lng: number } }) => void) } = {
    click: null,
  };
  const chain = () => {
    const o: Record<string, unknown> = {};
    for (const k of ["addTo", "bindTooltip", "setView", "on", "clearLayers"]) o[k] = () => o;
    return o;
  };
  const map = chain();
  map.on = (ev: string, cb: ClickHandler) => {
    if (ev === "click") state.click = cb;
    return map;
  };
  map.remove = () => undefined;
  map.getZoom = () => 2;
  const tileLayer = vi.fn(() => chain());
  return { state, map, tileLayer };
});
vi.mock("leaflet", () => ({
  default: {
    map: () => leaflet.map,
    tileLayer: leaflet.tileLayer,
    layerGroup: () => leaflet.map,
    circleMarker: () => leaflet.map,
    marker: () => leaflet.map,
  },
}));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const config = {
  tile_url: "https://tiles.example/{z}/{x}/{y}.png",
  tile_attribution: "© Example Tiles",
} as ConfigOut;

function station(id: string, name: string): StationOut {
  return {
    id,
    name,
    lat: 41.9,
    lon: -87.9,
    country: "US",
    por_start: 1973,
    por_end: 2025,
    mean_completeness: 0.9,
  };
}
const chicago = station("USW00094846", "CHICAGO OHARE");
const near: NearbyOut[] = [{ distance_km: 12.34, station: station("USW1", "MIDWAY") }];

function setup() {
  const stations = {
    searchStations: vi.fn(async () => [chicago]),
    nearbyStations: vi.fn(async () => near),
  };
  const onChange = vi.fn();
  render(
    <LocationStep
      stations={stations}
      loadConfig={async () => config}
      debounceMs={50}
      onChange={onChange}
    />,
  );
  return { stations, onChange };
}

beforeEach(() => {
  leaflet.state.click = null;
  leaflet.tileLayer.mockClear();
});

describe("LocationStep", () => {
  it("debounces the search, shows results and selecting one sets the location", async () => {
    const { stations, onChange } = setup();
    const box = screen.getByLabelText(/Search stations/);
    fireEvent.change(box, { target: { value: "chi" } });
    fireEvent.change(box, { target: { value: "chic" } });
    expect(stations.searchStations).not.toHaveBeenCalled();
    await waitFor(() => expect(stations.searchStations).toHaveBeenCalledTimes(1));
    expect(stations.searchStations).toHaveBeenCalledWith("chic");
    fireEvent.click(await screen.findByRole("button", { name: /CHICAGO OHARE/ }));
    expect(onChange).toHaveBeenLastCalledWith({ mode: "station", station: chicago });
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(41.9, -87.9));
    expect(await screen.findByText("MIDWAY")).toBeInTheDocument();
  });

  it("a map click sets lat/lon and loads nearby stations with POR and completeness", async () => {
    const { stations } = setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: { lat: 41.5, lng: -87.5 } }));
    expect(screen.getByLabelText("Latitude")).toHaveValue("41.5");
    expect(screen.getByLabelText("Longitude")).toHaveValue("-87.5");
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(41.5, -87.5));
    const list = await screen.findByRole("list", { name: "Nearby stations" });
    expect(within(list).getByText(/1973–2025/)).toBeInTheDocument();
    expect(within(list).getByRole("progressbar")).toHaveValue(90);
    expect(within(list).getByText(/12\.3 km/)).toBeInTheDocument();
  });

  it("takes the tile URL and attribution from the config", async () => {
    setup();
    expect(await screen.findByText("© Example Tiles")).toBeInTheDocument();
    expect(leaflet.tileLayer).toHaveBeenCalledWith(config.tile_url, expect.anything());
  });

  it.each([
    ["95", "10", /Latitude must be between/],
    ["10", "-181", /Longitude must be between/],
    ["abc", "10", /Latitude must be a number/],
    ["10", "", /Longitude must be a number/],
  ])("rejects lat=%s lon=%s", (lat, lon, msg) => {
    const { stations } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: lat } });
    fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: lon } });
    fireEvent.click(screen.getByRole("button", { name: "Find nearby stations" }));
    expect(screen.getByRole("alert")).toHaveTextContent(msg);
    expect(stations.nearbyStations).not.toHaveBeenCalled();
  });

  it("accepts valid lat/lon entry", async () => {
    const { stations } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: "-33.9" } });
    fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: "151.2" } });
    fireEvent.click(screen.getByRole("button", { name: "Find nearby stations" }));
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(-33.9, 151.2));
  });

  it("the reanalysis choice shows the extremes warning", async () => {
    const { onChange } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Find nearby stations" }));
    expect(screen.queryByText(REANALYSIS_WARNING)).not.toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Use reanalysis at this point" }));
    expect(screen.getByRole("status")).toHaveTextContent(REANALYSIS_WARNING);
    expect(REANALYSIS_WARNING).toMatch(/smooths local extremes/);
    expect(onChange).toHaveBeenLastCalledWith({ mode: "reanalysis", lat: 10, lon: 20 });
  });

  it("shows an error when the search fails", async () => {
    const stations = {
      searchStations: vi.fn(async () => {
        throw new Error("boom");
      }),
      nearbyStations: vi.fn(async () => []),
    };
    render(<LocationStep stations={stations} loadConfig={async () => config} debounceMs={10} />);
    fireEvent.change(screen.getByLabelText(/Search stations/), { target: { value: "x" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });

  it("shows an error when the config cannot be loaded", async () => {
    render(
      <LocationStep
        stations={{ searchStations: vi.fn(), nearbyStations: vi.fn() }}
        loadConfig={async () => {
          throw new Error("down");
        }}
      />,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("down");
  });
});

describe("parseLatLon", () => {
  it("accepts the limits and rejects NaN and out of range", () => {
    expect(parseLatLon("90", "-180")).toEqual({ ok: true, lat: 90, lon: -180 });
    expect(parseLatLon("90.1", "0").ok).toBe(false);
    expect(parseLatLon("Infinity", "0").ok).toBe(false);
    expect(parseLatLon(" ", "0").ok).toBe(false);
  });
});
