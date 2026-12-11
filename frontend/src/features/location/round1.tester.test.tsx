import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConfigOut } from "../../api/client";
import type { NearbyOut, StationOut } from "./api";
import LocationStep from "./LocationStep";

type Circle = { opts: Record<string, unknown>; click?: () => void };
const lf = vi.hoisted(() => ({
  click: null as null | ((e: unknown) => void),
  circles: [] as Circle[],
  imageMarkers: 0,
}));
vi.mock("leaflet", async () => {
  const actual = await vi.importActual<typeof import("leaflet")>("leaflet");
  const map: Record<string, unknown> = {};
  for (const k of ["addTo", "bindTooltip", "setView", "clearLayers"])
    map[k] = () => map;
  map.on = (ev: string, cb: (e: unknown) => void) => {
    if (ev === "click") lf.click = cb;
    return map;
  };
  map.remove = () => undefined;
  map.stop = () => undefined;
  map.getZoom = () => 2;
  return {
    default: {
      map: () => map,
      tileLayer: () => map,
      layerGroup: () => map,
      marker: () => {
        lf.imageMarkers++;
        return map;
      },
      circleMarker: (_ll: unknown, opts: Record<string, unknown>) => {
        const c: Circle = { opts };
        lf.circles.push(c);
        const m: Record<string, unknown> = { ...map };
        m.on = (ev: string, cb: () => void) => {
          if (ev === "click") c.click = cb;
          return m;
        };
        m.bindTooltip = () => m;
        m.addTo = () => m;
        return m;
      },
      latLng: actual.latLng,
      LatLng: actual.LatLng,
    },
  };
});
vi.mock("leaflet/dist/leaflet.css", () => ({}));

const cfg = {
  tile_url: "https://t.test/{z}/{x}/{y}.png",
  tile_attribution: "x",
} as ConfigOut;
const st = (id: string, name: string): StationOut => ({
  id,
  name,
  lat: 40.1,
  lon: -88.2,
  country: "US",
  por_start: 1950,
  por_end: 2020,
  mean_completeness: 0.75,
});
const near: NearbyOut[] = [
  { distance_km: 5, station: st("USW00000002", "NEARBY ONE") },
];

async function setup(
  search: (q: string) => Promise<StationOut[]> = async () => [st("A", "A")],
) {
  const { default: L } = await import("leaflet");
  const stations = {
    searchStations: vi.fn(search),
    nearbyStations: vi.fn(async () => near),
  };
  const onChange = vi.fn();
  render(
    <LocationStep
      stations={stations}
      loadConfig={async () => cfg}
      debounceMs={10}
      onChange={onChange}
    />,
  );
  await waitFor(() => expect(lf.click).not.toBeNull());
  return { stations, onChange, L };
}

beforeEach(() => {
  lf.click = null;
  lf.circles = [];
  lf.imageMarkers = 0;
});

describe("T28 round 1 (tester)", () => {
  it("wraps real LatLng clicks across the antimeridian", async () => {
    const { stations, L } = await setup();
    act(() => lf.click!({ latlng: L.latLng(10, -273) }));
    expect(screen.getByLabelText("Longitude")).toHaveValue("87");
    await waitFor(() =>
      expect(stations.nearbyStations).toHaveBeenCalledWith(10, 87),
    );
    act(() => lf.click!({ latlng: L.latLng(10, 190) }));
    expect(screen.getByLabelText("Longitude")).toHaveValue("-170");
  });

  it("station circles are non-bubbling; clicking one keeps station mode; picked point is a circle, not an image marker", async () => {
    const { onChange, L } = await setup();
    act(() => lf.click!({ latlng: L.latLng(10, 20) }));
    await screen.findByRole("list", { name: "Nearby stations" });
    await waitFor(() =>
      expect(lf.circles.filter((c) => c.click).length).toBeGreaterThan(0),
    );
    expect(lf.circles.length).toBeGreaterThan(1);
    // Stations never bubble; the picked point is drawn but not interactive (m3).
    for (const c of lf.circles.filter((x) => x.click))
      expect(c.opts.bubblingMouseEvents).toBe(false);
    for (const c of lf.circles.filter((x) => !x.click))
      expect(c.opts.interactive).toBe(false);
    expect(lf.imageMarkers).toBe(0);
    const stationCircle = lf.circles.filter((c) => c.click).pop()!;
    act(() => stationCircle.click!());
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        mode: "station",
        station: expect.objectContaining({ id: "USW00000002" }),
      }),
    );
  });

  it("search box: maxlength 100 and error clears when emptied", async () => {
    await setup(async () => {
      throw new Error("boom");
    });
    const box = screen.getByLabelText(/Search stations/);
    expect(box).toHaveAttribute("maxlength", "100");
    fireEvent.change(box, { target: { value: "abc" } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/boom/);
    fireEvent.change(box, { target: { value: "" } });
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("search keeps the newest answer when answers arrive out of order", async () => {
    const pending: Array<(r: StationOut[]) => void> = [];
    const { stations } = await setup(
      () => new Promise<StationOut[]>((r) => pending.push(r)),
    );
    const box = screen.getByLabelText(/Search stations/);
    fireEvent.change(box, { target: { value: "old" } });
    await waitFor(() =>
      expect(stations.searchStations).toHaveBeenCalledTimes(1),
    );
    fireEvent.change(box, { target: { value: "new" } });
    await waitFor(() =>
      expect(stations.searchStations).toHaveBeenCalledTimes(2),
    );
    await act(async () => pending[1]?.([st("N", "NEWEST")]));
    await act(async () => pending[0]?.([st("O", "OLDEST")]));
    expect(screen.getByText(/NEWEST/)).toBeInTheDocument();
    expect(screen.queryByText(/OLDEST/)).toBeNull();
  });
});
