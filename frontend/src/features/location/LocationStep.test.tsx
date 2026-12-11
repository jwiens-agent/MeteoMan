import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConfigOut } from "../../api/client";
import type { NearbyOut, StationOut } from "./api";
import LocationStep from "./LocationStep";
import { nearestWorldLon } from "../../components/worldLon";
import { parseLatLon, REANALYSIS_WARNING } from "./validate";

type LL = {
  lat: number;
  lng: number;
  wrap: () => { lat: number; lng: number };
};
type ClickHandler = (e: { latlng: LL }) => void;

// Leaflet's LatLng.wrap() (wrapNum with includeMax): lng into [-180, 180); +180 stays +180.
const wrapLng = (lng: number) =>
  lng === 180 ? 180 : ((((lng + 180) % 360) + 360) % 360) - 180;
function ll(lat: number, lng: number): LL {
  return { lat, lng, wrap: () => ({ lat, lng: wrapLng(lng) }) };
}

// A mocked Leaflet: records the click handler so tests can click the map, and
// the options and click handler of every circleMarker.
const leaflet = vi.hoisted(() => {
  const state: {
    click: null | ((e: { latlng: LL }) => void);
    circles: {
      latlng: [number, number];
      options: Record<string, unknown>;
      click: null | (() => void);
    }[];
  } = { click: null, circles: [] };
  const chain = () => {
    const o: Record<string, unknown> = {};
    for (const k of ["addTo", "bindTooltip", "setView", "on", "clearLayers"])
      o[k] = () => o;
    return o;
  };
  const map = chain();
  map.on = (ev: string, cb: ClickHandler) => {
    if (ev === "click") state.click = cb;
    return map;
  };
  map.remove = () => undefined;
  map.stop = () => undefined;
  map.getZoom = () => 2;
  const setView = vi.fn();
  map.setView = (...a: unknown[]) => {
    setView(...a);
    return map;
  };
  const circleMarker = (
    latlng: [number, number],
    options: Record<string, unknown>,
  ) => {
    const rec = { latlng, options, click: null as null | (() => void) };
    state.circles.push(rec);
    const c = chain();
    c.bindTooltip = () => c;
    c.on = (ev: string, cb: () => void) => {
      if (ev === "click") rec.click = cb;
      return c;
    };
    return c;
  };
  const tileLayer = vi.fn(() => chain());
  return { state, map, tileLayer, circleMarker, setView };
});
vi.mock("leaflet", () => ({
  default: {
    map: () => leaflet.map,
    tileLayer: leaflet.tileLayer,
    layerGroup: () => leaflet.map,
    circleMarker: leaflet.circleMarker,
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
const near: NearbyOut[] = [
  { distance_km: 12.34, station: station("USW1", "MIDWAY") },
];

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
  leaflet.state.circles.length = 0;
  leaflet.tileLayer.mockClear();
  leaflet.setView.mockClear();
});

describe("LocationStep", () => {
  it("debounces the search, shows results and selecting one sets the location", async () => {
    const { stations, onChange } = setup();
    const box = screen.getByLabelText(/Search stations/);
    fireEvent.change(box, { target: { value: "chi" } });
    fireEvent.change(box, { target: { value: "chic" } });
    expect(stations.searchStations).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(stations.searchStations).toHaveBeenCalledTimes(1),
    );
    expect(stations.searchStations).toHaveBeenCalledWith("chic");
    fireEvent.click(
      await screen.findByRole("button", { name: /CHICAGO OHARE/ }),
    );
    expect(onChange).toHaveBeenLastCalledWith({
      mode: "station",
      station: chicago,
    });
    await waitFor(() =>
      expect(stations.nearbyStations).toHaveBeenCalledWith(41.9, -87.9),
    );
    expect(await screen.findByText("MIDWAY")).toBeInTheDocument();
  });

  it("a map click sets lat/lon and loads nearby stations with POR and completeness", async () => {
    const { stations } = setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(41.5, -87.5) }));
    expect(screen.getByLabelText("Latitude")).toHaveValue("41.5");
    expect(screen.getByLabelText("Longitude")).toHaveValue("-87.5");
    await waitFor(() =>
      expect(stations.nearbyStations).toHaveBeenCalledWith(41.5, -87.5),
    );
    const list = await screen.findByRole("list", { name: "Nearby stations" });
    expect(within(list).getByText(/1973–2025/)).toBeInTheDocument();
    expect(within(list).getByRole("progressbar")).toHaveValue(90);
    expect(within(list).getByText(/12\.3 km/)).toBeInTheDocument();
  });

  it("wraps map clicks into [-180, 180]", async () => {
    const { stations } = setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(10, -273) }));
    expect(screen.getByLabelText("Longitude")).toHaveValue("87");
    await waitFor(() =>
      expect(stations.nearbyStations).toHaveBeenCalledWith(10, 87),
    );
    act(() => leaflet.state.click!({ latlng: ll(10, 190) }));
    expect(screen.getByLabelText("Longitude")).toHaveValue("-170");
    await waitFor(() =>
      expect(stations.nearbyStations).toHaveBeenLastCalledWith(10, -170),
    );
  });

  it("draws station circles that do not bubble clicks to the map", async () => {
    const { onChange } = setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(41.5, -87.5) }));
    await screen.findByText("MIDWAY");
    await waitFor(() => expect(leaflet.state.circles.some((c) => c.options.radius === 6)).toBe(true));
    const circles = leaflet.state.circles.filter((c) => c.options.radius === 6);
    expect(circles.length).toBeGreaterThan(0);
    for (const c of circles) expect(c.options.bubblingMouseEvents).toBe(false);
    // The picked-point marker is a circle too (no icon image to 404).
    expect(leaflet.state.circles.some((c) => c.options.radius !== 6)).toBe(
      true,
    );
    // Clicking a station circle selects that station.
    act(() => circles[circles.length - 1]!.click!());
    expect(onChange).toHaveBeenLastCalledWith({
      mode: "station",
      station: near[0]!.station,
    });
  });

  it("keeps +180 when wrapping, like Leaflet", async () => {
    setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(10, 180) }));
    expect(screen.getByLabelText("Longitude")).toHaveValue("180");
  });

  it("rounds map-click coordinates to 4 decimals", async () => {
    const { stations } = setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(30.35391637229704, -87.19999999) }));
    expect(screen.getByLabelText("Latitude")).toHaveValue("30.3539");
    expect(screen.getByLabelText("Longitude")).toHaveValue("-87.2");
    expect(screen.getByText(/Point: 30\.3539, -87\.2/)).toBeInTheDocument();
    await waitFor(() => expect(stations.nearbyStations).toHaveBeenCalledWith(30.3539, -87.2));
  });

  it("re-centres the map when the point changes, not when stations load", async () => {
    setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(41.5, -87.5) }));
    await screen.findByText("MIDWAY");
    await waitFor(() => expect(leaflet.state.circles.some((c) => c.options.radius === 6)).toBe(true));
    // The nearby answer re-drew the layers; the view was set once, for the click.
    expect(leaflet.setView.mock.calls.filter((c) => c[1] === 6)).toHaveLength(1);
    expect(leaflet.setView).toHaveBeenCalledWith([41.5, -87.5], 6);
  });

  it("draws the picked point before the stations so the stations stay clickable", async () => {
    setup();
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(41.9, -87.9) }));
    await screen.findByText("MIDWAY");
    await waitFor(() => expect(leaflet.state.circles.some((c) => c.options.radius === 6)).toBe(true));
    const last = leaflet.state.circles.slice(-2);
    expect(last[0]!.options.radius).toBe(9);
    expect(last[0]!.options.interactive).toBe(false);
    expect(last[1]!.options.radius).toBe(6);
  });

  it("draws stations across the date line in the world copy nearest the point", async () => {
    const across: NearbyOut[] = [{ distance_km: 20, station: { ...station("FJ1", "TAVEUNI"), lat: -16.8, lon: -179.9 } }];
    const stations = { searchStations: vi.fn(async () => []), nearbyStations: vi.fn(async () => across) };
    render(<LocationStep stations={stations} loadConfig={async () => config} debounceMs={50} />);
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(-16.8, 179.9) }));
    await screen.findByText("TAVEUNI");
    await waitFor(() => expect(leaflet.state.circles.some((c) => c.options.radius === 6)).toBe(true));
    const c = leaflet.state.circles.find((x) => x.options.radius === 6)!;
    expect(c.latlng[1]).toBeCloseTo(180.1, 6);
  });

  it("keeps the newest nearby answer when answers arrive out of order", async () => {
    const resolvers: ((r: NearbyOut[]) => void)[] = [];
    const stations = {
      searchStations: vi.fn(async () => [chicago]),
      nearbyStations: vi.fn(
        () => new Promise<NearbyOut[]>((res) => resolvers.push(res)),
      ),
    };
    render(
      <LocationStep
        stations={stations}
        loadConfig={async () => config}
        debounceMs={50}
      />,
    );
    await waitFor(() => expect(leaflet.state.click).not.toBeNull());
    act(() => leaflet.state.click!({ latlng: ll(1, 1) }));
    await waitFor(() => expect(resolvers).toHaveLength(1));
    act(() => leaflet.state.click!({ latlng: ll(2, 2) }));
    await waitFor(() => expect(resolvers).toHaveLength(2));
    await act(async () =>
      resolvers[1]!([{ distance_km: 5, station: station("NEW", "NEWER") }]),
    );
    await act(async () =>
      resolvers[0]!([{ distance_km: 9, station: station("OLD", "OLDER") }]),
    );
    expect(await screen.findByText("NEWER")).toBeInTheDocument();
    expect(screen.queryByText("OLDER")).not.toBeInTheDocument();
  });

  it("limits the search box to 100 characters and clears a search error when emptied", async () => {
    const stations = {
      searchStations: vi.fn(async () => {
        throw new Error("boom");
      }),
      nearbyStations: vi.fn(async () => near),
    };
    render(
      <LocationStep
        stations={stations}
        loadConfig={async () => config}
        debounceMs={50}
      />,
    );
    const box = screen.getByLabelText(/Search stations/);
    expect(box).toHaveAttribute("maxlength", "100");
    fireEvent.change(box, { target: { value: "chi" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("takes the tile URL and attribution from the config", async () => {
    setup();
    expect(await screen.findByText("© Example Tiles")).toBeInTheDocument();
    expect(leaflet.tileLayer).toHaveBeenCalledWith(
      config.tile_url,
      expect.anything(),
    );
  });

  it.each([
    ["95", "10", /Latitude must be between/],
    ["10", "-181", /Longitude must be between/],
    ["abc", "10", /Latitude must be a number/],
    ["10", "", /Longitude must be a number/],
  ])("rejects lat=%s lon=%s", (lat, lon, msg) => {
    const { stations } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), {
      target: { value: lat },
    });
    fireEvent.change(screen.getByLabelText("Longitude"), {
      target: { value: lon },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Find nearby stations" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(msg);
    expect(stations.nearbyStations).not.toHaveBeenCalled();
  });

  it("accepts valid lat/lon entry", async () => {
    const { stations } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), {
      target: { value: "-33.9" },
    });
    fireEvent.change(screen.getByLabelText("Longitude"), {
      target: { value: "151.2" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Find nearby stations" }),
    );
    await waitFor(() =>
      expect(stations.nearbyStations).toHaveBeenCalledWith(-33.9, 151.2),
    );
  });

  it("the reanalysis choice shows the extremes warning", async () => {
    const { onChange } = setup();
    fireEvent.change(screen.getByLabelText("Latitude"), {
      target: { value: "10" },
    });
    fireEvent.change(screen.getByLabelText("Longitude"), {
      target: { value: "20" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Find nearby stations" }),
    );
    expect(screen.queryByText(REANALYSIS_WARNING)).not.toBeInTheDocument();
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Use reanalysis at this point",
      }),
    );
    expect(screen.getByRole("status")).toHaveTextContent(REANALYSIS_WARNING);
    expect(REANALYSIS_WARNING).toMatch(/smooths local extremes/);
    expect(onChange).toHaveBeenLastCalledWith({
      mode: "reanalysis",
      lat: 10,
      lon: 20,
    });
  });

  it("shows an error when the search fails", async () => {
    const stations = {
      searchStations: vi.fn(async () => {
        throw new Error("boom");
      }),
      nearbyStations: vi.fn(async () => []),
    };
    render(
      <LocationStep
        stations={stations}
        loadConfig={async () => config}
        debounceMs={10}
      />,
    );
    fireEvent.change(screen.getByLabelText(/Search stations/), {
      target: { value: "x" },
    });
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

  it("rejects hex, exponent and other non-decimal forms", () => {
    for (const bad of ["0x1A", "1e1", "1E1", "--1", "1,5", "1 2", "+", "."]) {
      expect(parseLatLon(bad, "0").ok, bad).toBe(false);
      expect(parseLatLon("0", bad).ok, bad).toBe(false);
    }
    expect(parseLatLon("+12.5", "-.5")).toEqual({ ok: true, lat: 12.5, lon: -0.5 });
    expect(parseLatLon("12.", " 7 ")).toEqual({ ok: true, lat: 12, lon: 7 });
  });
});

describe("nearestWorldLon", () => {
  it("shifts a longitude by 360 degrees to the copy nearest the reference", () => {
    expect(nearestWorldLon(-179.9, 179.9)).toBeCloseTo(180.1, 9);
    expect(nearestWorldLon(179.9, -179.9)).toBeCloseTo(-180.1, 9);
    expect(nearestWorldLon(10, 20)).toBe(10);
    expect(nearestWorldLon(-100, 0)).toBe(-100);
  });
});

describe("LocationStep data licensing (T32)", () => {
  const madrid: StationOut = {
    ...chicago,
    id: "SP000003195",
    name: "MADRID",
    country: "SP",
    licence_hint: "may_use_reanalysis",
  };

  it("shows why a non-US station may be partly filled from reanalysis", async () => {
    const stations = {
      searchStations: vi.fn(async () => [madrid]),
      nearbyStations: vi.fn(async () => [{ distance_km: 3, station: madrid }]),
    };
    render(
      <LocationStep
        stations={stations}
        loadConfig={async () => ({ ...config, cc_by_providers: [{ code: 158, name: "Met Éireann" }] })}
        debounceMs={50}
        onChange={vi.fn()}
      />,
    );
    expect(screen.queryByLabelText("Data licensing notice")).toBeNull();
    fireEvent.change(screen.getByLabelText(/Search stations/), {
      target: { value: "madrid" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /MADRID/ }));
    const notice = await screen.findByLabelText("Data licensing notice");
    expect(notice).toHaveTextContent(/outside the US/);
    expect(notice).toHaveTextContent(/open-access or CC BY/);
    expect(notice).toHaveTextContent(/whole run is switched to reanalysis mode/);
    expect(notice).toHaveTextContent(/CC BY providers: Met Éireann \(158\)/);
    expect(notice).not.toHaveTextContent(/replaced by ERA5/);
    const list = await screen.findByRole("list", { name: "Nearby stations" });
    expect(within(list).getByText(/may switch to reanalysis/)).toBeInTheDocument();
  });

  it("v1: a non-US station is shown as running on reanalysis, with no CC BY providers", async () => {
    const adelaide: StationOut = { ...madrid, licence_hint: "reanalysis_only" };
    const stations = {
      searchStations: vi.fn(async () => [adelaide]),
      nearbyStations: vi.fn(async () => [{ distance_km: 3, station: adelaide }]),
    };
    render(
      <LocationStep
        stations={stations}
        loadConfig={async () => ({ ...config, cc_by_providers: [] })}
        debounceMs={50}
        onChange={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByLabelText(/Search stations/), {
      target: { value: "madrid" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /MADRID/ }));
    const notice = await screen.findByLabelText("Data licensing notice");
    expect(notice).toHaveTextContent(/outside the US/);
    expect(notice).toHaveTextContent(/reanalysis mode \(ERA5 and NASA POWER\)/);
    expect(notice).not.toHaveTextContent(/CC BY providers/);
    const list = await screen.findByRole("list", { name: "Nearby stations" });
    expect(within(list).getByText(/runs on reanalysis/)).toBeInTheDocument();
  });

  it("shows no notice for a US station", async () => {
    const stations = {
      searchStations: vi.fn(async () => [
        { ...chicago, licence_hint: "observed" as const },
      ]),
      nearbyStations: vi.fn(async () => near),
    };
    render(
      <LocationStep
        stations={stations}
        loadConfig={async () => config}
        debounceMs={50}
        onChange={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByLabelText(/Search stations/), {
      target: { value: "chic" },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /CHICAGO OHARE/ }),
    );
    await screen.findByText(/Selected station/);
    expect(screen.queryByLabelText("Data licensing notice")).toBeNull();
    expect(screen.queryByText(/partly reanalysis/)).toBeNull();
  });
});
