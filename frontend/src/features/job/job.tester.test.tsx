import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StepId } from "../../steps";
import type { LocationSelection } from "../location/LocationStep";
import UploadPanel from "../upload/UploadPanel";
import type { JobApi } from "./api";
import { bundleUrl, fileUrl } from "./api";
import { config, pointSel, station, stationSel, status } from "./fixtures";
import JobFlow from "./JobFlow";
import { defaultForm, validate } from "./request";

const NOW = new Date("2026-12-10T12:00:00");
const UPLOAD_ID = "d".repeat(32);

function form(over: Partial<ReturnType<typeof defaultForm>>) {
  return { ...defaultForm(config.defaults, NOW), ...over };
}

describe("tester: JobRequest per product (validate)", () => {
  it("AMY station", () => {
    const v = validate(form({ amyStart: "2024-03-15", amyEnd: "2024-04-15" }), stationSel, null, config);
    expect(v.errors).toEqual([]);
    expect(v.request).toEqual({
      product: "amy",
      mode: "station",
      location: { station_id: station.id },
      period: { start: "2024-03-15", end: "2024-04-15" },
    });
  });

  it("AMY point uses reanalysis mode with lat/lon", () => {
    const v = validate(form({}), pointSel, null, config);
    expect(v.request).toEqual({
      product: "amy",
      mode: "reanalysis",
      location: { lat: 48.1, lon: 11.6 },
      period: { start: "2025-01-01", end: "2025-12-31" },
    });
  });

  it("TMY with a changed weight sends tmy_weights; unchanged sends no options", () => {
    const plain = validate(form({ product: "tmy" }), stationSel, null, config);
    expect(plain.request).toEqual({
      product: "tmy",
      mode: "station",
      location: { station_id: station.id },
      period: { start_year: 2011, end_year: 2025 },
    });
    const f = form({ product: "tmy" });
    f.options = { ...f.options, weights: { ...f.options.weights, ghi: "0.3", dni: "0.2" } };
    const v = validate(f, stationSel, null, config);
    expect(v.request?.options).toEqual({ tmy_weights: { ...config.defaults.tmy_weights, ghi: 0.3, dni: 0.2 } });
  });

  it("DDY with changed cooling percentiles and clearness", () => {
    const f = form({ product: "ddy" });
    f.options = { ...f.options, cooling: "0.4, 2", clearness: "0.9" };
    const v = validate(f, pointSel, null, config);
    expect(v.request).toEqual({
      product: "ddy",
      mode: "reanalysis",
      location: { lat: 48.1, lon: 11.6 },
      period: { start_year: 2011, end_year: 2025 },
      options: { cooling_percentiles: [0.4, 2], clearness: 0.9 },
    });
  });

  it("ddy_upload is only the upload id, even with a location chosen", () => {
    const v = validate(form({ product: "ddy_upload" }), stationSel, UPLOAD_ID, config);
    expect(v.request).toEqual({ product: "ddy_upload", upload_id: UPLOAD_ID });
    expect(validate(form({ product: "ddy_upload" }), stationSel, null, config).request).toBeNull();
  });
});

describe("tester: year-count thresholds (TMY and DDY)", () => {
  for (const product of ["tmy", "ddy"] as const) {
    const cases: [number, "block" | "warn" | "ok"][] = [
      [1, "block"],
      [2, "block"],
      [3, "warn"],
      [9, "warn"],
      [10, "ok"],
      [15, "ok"],
    ];
    for (const [n, expected] of cases) {
      it(`${product} with ${n} years -> ${expected}`, () => {
        const v = validate(form({ product, startYear: String(2025 - n + 1), endYear: "2025" }), stationSel, null, config);
        if (expected === "block") {
          expect(v.request).toBeNull();
          expect(v.errors.join(" ")).toMatch(/at least 3 years/);
        } else {
          expect(v.errors).toEqual([]);
          expect(v.request).not.toBeNull();
          expect(v.warnings.length).toBe(expected === "warn" ? 1 : 0);
        }
      });
    }
  }
});

function setup(selection: LocationSelection, over: Partial<JobApi> = {}) {
  const jobs: JobApi = {
    createJob: vi.fn().mockResolvedValue({ job_id: "jobZ" }),
    job: vi.fn().mockResolvedValue(status({ job_id: "jobZ", state: "running", progress: 0.2 })),
    report: vi.fn().mockResolvedValue({}),
    ...over,
  };
  const upload = vi.fn();
  const view = (step: StepId) => (
    <JobFlow
      step={step}
      selection={selection}
      onNavigate={vi.fn()}
      jobs={jobs}
      loadConfig={() => Promise.resolve(config)}
      upload={upload}
      pollMs={1500}
      now={() => NOW}
    />
  );
  const r = render(view("product"));
  return { jobs, upload, go: (s: StepId) => r.rerender(view(s)), ...r };
}

describe("tester: UI gating", () => {
  beforeEach(() => vi.useRealTimers());

  it("DDY with 2 years disables Run; 3 years enables Run and shows a warning", async () => {
    const { go } = setup(stationSel);
    await screen.findByRole("group", { name: "Product" });
    fireEvent.click(screen.getByLabelText(/^DDY – design/));
    go("options");
    fireEvent.change(screen.getByLabelText("First year"), { target: { value: "2024" } });
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    go("options");
    fireEvent.change(screen.getByLabelText("First year"), { target: { value: "2023" } });
    expect(screen.getByRole("status", { name: "" })).toHaveTextContent("Only 3 years");
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeEnabled();
  });

  it("10 years shows no warning", async () => {
    const { go } = setup(stationSel);
    await screen.findByRole("group", { name: "Product" });
    fireEvent.click(screen.getByLabelText(/TMY – typical/));
    go("options");
    fireEvent.change(screen.getByLabelText("First year"), { target: { value: "2016" } });
    expect(screen.queryByText(/Only \d+ years/)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("tester: upload typical-year warning", () => {
  const site = { name: "Oslo", country: "NO", lat: 59, lon: 10, elevation_m: 5, tz_offset_h: 1, wmo: "1" };
  it("typical file -> alert with reasons; non-typical -> none", async () => {
    const upload = vi
      .fn()
      .mockResolvedValueOnce({ upload_id: UPLOAD_ID, years: [1999], site, typical: { is_typical: true, reasons: ["reason A", "reason B"] } })
      .mockResolvedValueOnce({ upload_id: UPLOAD_ID, years: [2020], site, typical: { is_typical: false, reasons: [] } });
    render(<UploadPanel maxBytes={1024} onChange={vi.fn()} upload={upload} />);
    const input = screen.getByLabelText(/EPW file/);
    fireEvent.change(input, { target: { files: [new File(["x"], "t.epw")] } });
    const alert = (await screen.findByText(/Warning: typical-year file/)).closest("[role=alert]")!;
    expect(alert).toHaveTextContent("reason A");
    expect(alert).toHaveTextContent("reason B");
    fireEvent.change(input, { target: { files: [new File(["y"], "u.epw")] } });
    await waitFor(() => expect(screen.queryByText(/Warning: typical-year file/)).toBeNull());
    await screen.findByText(/File accepted/);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("tester: polling and downloads", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());
  const tick = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  async function started(jobs: Partial<JobApi>) {
    const s = setup(stationSel, jobs);
    await tick(0);
    s.go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await tick(0);
    s.go("progress");
    await tick(0);
    return s;
  }

  it("polls the id returned by createJob and stops after failure with the verbatim error", async () => {
    const job = vi
      .fn()
      .mockResolvedValueOnce(status({ job_id: "jobZ", state: "running", progress: 0.3 }))
      .mockResolvedValue(status({ job_id: "jobZ", state: "failed", error: "Odd <b>error</b> & more" }));
    await started({ job });
    expect(job).toHaveBeenCalledWith("jobZ");
    await tick(1500);
    expect(screen.getByRole("alert")).toHaveTextContent("Job failed: Odd <b>error</b> & more");
    await tick(30000);
    expect(job).toHaveBeenCalledTimes(2);
  });

  it("stops polling after success and unmount leaves no pending calls", async () => {
    const job = vi
      .fn()
      .mockResolvedValueOnce(status({ job_id: "jobZ", state: "running", progress: 0.3 }))
      .mockResolvedValue(status({ job_id: "jobZ", state: "succeeded", progress: 1 }));
    const s = await started({ job });
    await tick(1500);
    await tick(30000);
    expect(job).toHaveBeenCalledTimes(2);
    s.unmount();
    await tick(30000);
    expect(job).toHaveBeenCalledTimes(2);
  });

  it("download links point at the job's files and bundle, names are URL-encoded", async () => {
    const job = vi.fn().mockResolvedValue(
      status({
        job_id: "jobZ",
        state: "succeeded",
        progress: 1,
        files: [{ name: "a b#c.epw", size_bytes: 5 }, { name: "x.ddy", size_bytes: 5 }],
      }),
    );
    const s = await started({ job });
    s.go("download");
    await tick(0);
    expect(screen.getByRole("link", { name: "a b#c.epw" })).toHaveAttribute("href", "/api/jobs/jobZ/files/a%20b%23c.epw");
    expect(screen.getByRole("link", { name: "x.ddy" })).toHaveAttribute("href", "/api/jobs/jobZ/files/x.ddy");
    expect(screen.getByRole("link", { name: /zip/ })).toHaveAttribute("href", "/api/jobs/jobZ/bundle.zip");
    expect(fileUrl("jobZ", "x.ddy")).toBe("/api/jobs/jobZ/files/x.ddy");
    expect(bundleUrl("jobZ")).toBe("/api/jobs/jobZ/bundle.zip");
  });
});
