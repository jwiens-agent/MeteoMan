import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StepId } from "../../steps";
import type { JobApi } from "./api";
import { config, stationSel, status } from "./fixtures";
import JobFlow from "./JobFlow";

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

describe("tester Cleanup 8 round 1: report panel for a switched run", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());
  const tick = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  async function download(report: unknown) {
    const jobs: JobApi = {
      createJob: vi.fn().mockResolvedValue({ job_id: "jobR1" }),
      job: vi.fn().mockResolvedValue(
        status({ job_id: "jobR1", state: "succeeded", progress: 1, files: [{ name: "x.epw", size_bytes: 10 }] }),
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

  it("all-open non-US run (switched, nothing restricted): v1 reason, no empty list", async () => {
    await download({
      sources: [],
      licensing: { non_us_rule: true, switched_to_reanalysis: true, restricted: [], cc_by_providers: [] },
    });
    expect(screen.getByRole("heading", { name: "Data licensing" })).toBeInTheDocument();
    expect(screen.getByText(/uses no GHCNh observations from stations outside the US/)).toBeInTheDocument();
    expect(screen.queryByText(/does not allow use here/)).toBeNull();
    expect(screen.queryByRole("list", { name: "Licence restricted hours" })).toBeNull();
  });

  it("restricted run (TOML flag flipped): T32 text and its list", async () => {
    await download({
      sources: [],
      licensing: {
        non_us_rule: true,
        switched_to_reanalysis: true,
        restricted: [{ variable: "dry_bulb_c", hours: 12 }],
        cc_by_providers: [],
      },
    });
    expect(screen.getByText(/does not allow use here/)).toBeInTheDocument();
    expect(screen.queryByText(/uses no GHCNh observations/)).toBeNull();
    const list = screen.getByRole("list", { name: "Licence restricted hours" });
    expect(within(list).getByText(/dry_bulb_c: 12 hours/)).toBeInTheDocument();
  });
});
