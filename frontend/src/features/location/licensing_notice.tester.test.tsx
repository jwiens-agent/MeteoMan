import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ConfigOut } from "../../api/client";
import { station } from "../job/fixtures";
import type { StationOut } from "./api";
import LocationStep from "./LocationStep";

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

const providers = [
  { code: 158, name: "Met Éireann" },
  { code: 331, name: "Met Norway" },
];
const au: StationOut = { ...station, id: "ASN00023034", name: "ADELAIDE AP", country: "AS", licence_hint: "may_use_reanalysis" };
const us: StationOut = { ...station, id: "USW00094846", name: "CHICAGO OHARE", licence_hint: "observed" };

async function open(hit: StationOut, cfg: Partial<ConfigOut>) {
  const config = { tile_url: "https://t.test/{z}/{x}/{y}.png", tile_attribution: "x", ...cfg } as ConfigOut;
  const stations = {
    searchStations: vi.fn(async () => [hit]),
    nearbyStations: vi.fn(async () => [{ distance_km: 2, station: hit }]),
  };
  render(<LocationStep stations={stations} loadConfig={async () => config} debounceMs={20} onChange={vi.fn()} />);
  fireEvent.change(screen.getByLabelText(/Search stations/), { target: { value: "ab" } });
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(hit.name, "i") }));
}

describe("tester T32 round 1: notice before the run", () => {
  it("names each CC BY provider with its code, and states the whole-run switch", async () => {
    await open(au, { cc_by_providers: providers } as Partial<ConfigOut>);
    const note = await screen.findByLabelText("Data licensing notice");
    expect(note).toHaveTextContent("Met Éireann (158)");
    expect(note).toHaveTextContent("Met Norway (331)");
    expect(note).toHaveTextContent(/switched to reanalysis mode/);
    expect(note).not.toHaveTextContent(/replaced by ERA5/);
  });

  it("does not invent providers when the config has none", async () => {
    await open(au, {});
    const note = await screen.findByLabelText("Data licensing notice");
    expect(note).not.toHaveTextContent(/CC BY providers:/);
  });

  it("a US station has no notice even when providers are configured", async () => {
    await open(us, { cc_by_providers: providers } as Partial<ConfigOut>);
    await screen.findByRole("list", { name: "Nearby stations" });
    expect(screen.queryByLabelText("Data licensing notice")).toBeNull();
  });
});
