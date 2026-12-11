import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import type { StepId } from "../../steps";
import type { LocationSelection } from "../location/LocationStep";
import type { JobApi } from "./api";
import { config, pointSel, stationSel, status } from "./fixtures";
import JobFlow from "./JobFlow";

const UPLOAD_ID = "b".repeat(32);

function setup(selection: LocationSelection = stationSel, over: Partial<JobApi> = {}) {
  const jobs: JobApi = {
    createJob: vi.fn().mockResolvedValue({ job_id: "job1" }),
    job: vi.fn().mockResolvedValue(status({ state: "running", progress: 0.4, stage: "downloading" })),
    report: vi.fn().mockResolvedValue({}),
    ...over,
  };
  const upload = vi.fn();
  const onNavigate = vi.fn();
  const view = (step: StepId) => (
    <JobFlow
      step={step}
      selection={selection}
      onNavigate={onNavigate}
      jobs={jobs}
      loadConfig={() => Promise.resolve(config)}
      upload={upload}
      pollMs={1500}
      now={() => new Date("2026-12-10T12:00:00")}
    />
  );
  const r = render(view("product"));
  return { jobs, upload, onNavigate, go: (s: StepId) => r.rerender(view(s)), ...r };
}

async function ready() {
  await screen.findByRole("group", { name: "Product" });
}

describe("JobFlow", () => {
  beforeEach(() => vi.useRealTimers());
  afterEach(() => vi.useRealTimers());

  it("draws nothing on the location steps", () => {
    const { container, go } = setup();
    go("location");
    expect(container).toBeEmptyDOMElement();
  });

  it("submits an AMY request and moves to Progress", async () => {
    const { jobs, onNavigate, go } = setup();
    await ready();
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(onNavigate).toHaveBeenCalledWith("progress"));
    expect(jobs.createJob).toHaveBeenCalledWith({
      product: "amy",
      mode: "station",
      location: { station_id: "USW00094846" },
      period: { start: "2025-01-01", end: "2025-12-31" },
    });
  });

  it("submits a TMY request for a point with default years", async () => {
    const { jobs, go } = setup(pointSel);
    await ready();
    fireEvent.click(screen.getByLabelText(/TMY – typical/));
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(jobs.createJob).toHaveBeenCalled());
    expect(jobs.createJob).toHaveBeenCalledWith({
      product: "tmy",
      mode: "reanalysis",
      location: { lat: 48.1, lon: 11.6 },
      period: { start_year: 2011, end_year: 2025 },
    });
  });

  it("blocks Run with no location", async () => {
    const { go } = setup(null);
    await ready();
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a location");
  });

  it("blocks Run for fewer than 3 years and warns for fewer than 10", async () => {
    const { go } = setup();
    await ready();
    fireEvent.click(screen.getByLabelText(/TMY – typical/));
    go("options");
    fireEvent.change(screen.getByLabelText("First year"), { target: { value: "2024" } });
    expect(screen.getByRole("alert")).toHaveTextContent("at least 3 years");
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    go("options");
    fireEvent.change(screen.getByLabelText("First year"), { target: { value: "2020" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("status", { name: "" })).toHaveTextContent("Only 6 years");
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeEnabled();
  });

  it("shows the server's message when the request is refused (period inside the latency)", async () => {
    const msg = "the period ends 2026-12-31, after the newest available data (2026-08-12): NASA POWER solar data lag about 120 days";
    const { go, onNavigate } = setup(stationSel, {
      createJob: vi.fn().mockRejectedValue(new ApiError(422, msg)),
    });
    await ready();
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(msg);
    expect(onNavigate).not.toHaveBeenCalled();
  });

  it("shows validation detail lists from the server", async () => {
    const { go } = setup(stationSel, {
      createJob: vi.fn().mockRejectedValue(new ApiError(422, [{ msg: "bad weights" }])),
    });
    await ready();
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("bad weights");
  });

  it("DDY options: changed percentiles go into the request", async () => {
    const { jobs, go } = setup();
    await ready();
    fireEvent.click(screen.getByLabelText(/^DDY – design/));
    go("options");
    fireEvent.change(screen.getByLabelText("Heating percentiles"), { target: { value: "99.6" } });
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(jobs.createJob).toHaveBeenCalled());
    expect(jobs.createJob).toHaveBeenCalledWith(
      expect.objectContaining({ product: "ddy", options: { heating_percentiles: [99.6] } }),
    );
  });
});

describe("DDY from upload", () => {
  it("uploads, warns for a typical year, and submits only the upload id", async () => {
    const { jobs, upload, go } = setup(null);
    upload.mockResolvedValue({
      upload_id: UPLOAD_ID,
      years: [2001],
      site: { name: "X", country: "US", lat: 1, lon: 2, elevation_m: 3, tz_offset_h: -6, wmo: "1" },
      typical: { is_typical: true, reasons: ["months come from different years"] },
    });
    await ready();
    fireEvent.click(screen.getByLabelText(/DDY from an uploaded/));
    const file = new File(["x"], "a.epw");
    fireEvent.change(screen.getByLabelText(/EPW file/), { target: { files: [file] } });
    const alert = await screen.findByText(/Warning: typical-year file/);
    expect(alert.closest("[role=alert]")).toHaveTextContent("understate extremes");
    expect(screen.getByText("months come from different years")).toBeInTheDocument();
    go("run");
    expect(screen.getAllByRole("alert")[0]).toHaveTextContent("typical-year");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => expect(jobs.createJob).toHaveBeenCalled());
    expect(jobs.createJob).toHaveBeenCalledWith({ product: "ddy_upload", upload_id: UPLOAD_ID });
  });

  it("a non-typical upload shows no warning", async () => {
    const { upload } = setup(null);
    upload.mockResolvedValue({
      upload_id: UPLOAD_ID,
      years: [2019],
      site: { name: "X", country: "US", lat: 1, lon: 2, elevation_m: 3, tz_offset_h: -6, wmo: "1" },
      typical: { is_typical: false, reasons: [] },
    });
    await ready();
    fireEvent.click(screen.getByLabelText(/DDY from an uploaded/));
    fireEvent.change(screen.getByLabelText(/EPW file/), { target: { files: [new File(["x"], "a.epw")] } });
    await screen.findByText(/File accepted/);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the server's error for a bad file and rejects an oversize file without calling the API", async () => {
    const { upload } = setup(null);
    upload.mockRejectedValue(new ApiError(422, "not an EPW file: line 3 is malformed"));
    await ready();
    fireEvent.click(screen.getByLabelText(/DDY from an uploaded/));
    const input = screen.getByLabelText(/EPW file/);
    fireEvent.change(input, { target: { files: [new File(["x"], "a.epw")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("not an EPW file: line 3 is malformed");
    upload.mockClear();
    const big = new File(["x"], "big.epw");
    Object.defineProperty(big, "size", { value: 10 * 1024 * 1024 + 1 });
    fireEvent.change(input, { target: { files: [big] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("larger than the 10 MB limit");
    expect(upload).not.toHaveBeenCalled();
  });
});

describe("progress and downloads", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());

  async function flush() {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
  }

  async function started(jobs: Partial<JobApi>) {
    const s = setup(stationSel, jobs);
    await flush();
    s.go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await flush();
    s.go("progress");
    await flush();
    return s;
  }

  it("polls every 1.5 s, shows stage and progress, and stops when it succeeds", async () => {
    const job = vi
      .fn()
      .mockResolvedValueOnce(status({ state: "running", progress: 0.25, stage: "downloading" }))
      .mockResolvedValueOnce(status({ state: "running", progress: 0.75, stage: "processing" }))
      .mockResolvedValue(
        status({
          state: "succeeded",
          progress: 1,
          files: [{ name: "x.epw", size_bytes: 2048 }, { name: "report.json", size_bytes: 10 }],
        }),
      );
    const { go } = await started({ job });
    expect(screen.getByRole("status")).toHaveTextContent("running, downloading");
    expect(screen.getByRole("progressbar", { name: "Job progress" })).toHaveValue(0.25);
    expect(job).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1499);
    });
    expect(job).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(job).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("status")).toHaveTextContent("processing");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(job).toHaveBeenCalledTimes(3);
    expect(screen.getByRole("status")).toHaveTextContent("succeeded");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(job).toHaveBeenCalledTimes(3);
    go("download");
    await flush();
  });

  it("stops on failure and shows the error verbatim", async () => {
    const job = vi
      .fn()
      .mockResolvedValueOnce(status({ state: "running", progress: 0.1 }))
      .mockResolvedValue(status({ state: "failed", error: "no data for station USW0001 in 2020" }));
    await started({ job });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(screen.getByText("Job failed: no data for station USW0001 in 2020")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(job).toHaveBeenCalledTimes(2);
  });

  it("stops polling when unmounted", async () => {
    const job = vi.fn().mockResolvedValue(status({ state: "running", progress: 0.5 }));
    const s = await started({ job });
    expect(job).toHaveBeenCalledTimes(1);
    s.unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(job).toHaveBeenCalledTimes(1);
  });

  it("keeps polling after a network error and shows it", async () => {
    const job = vi
      .fn()
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValue(status({ state: "running", progress: 0.5 }));
    await started({ job });
    expect(screen.getByRole("alert")).toHaveTextContent("network down");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(job).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("links downloads to /api/jobs/{id}/files/... and the zip, and summarises report.json", async () => {
    const job = vi.fn().mockResolvedValue(
      status({
        state: "succeeded",
        progress: 1,
        files: [
          { name: "USA_IL_CHICAGO.epw", size_bytes: 1_000_000 },
          { name: "report.json", size_bytes: 1000 },
        ],
      }),
    );
    const report = vi.fn().mockResolvedValue({
      site: { name: "CHICAGO" },
      sources: [{ name: "GHCNh", licence: "NOAA", attribution: "Data: NOAA GHCNh" }],
      warnings: [{ code: "w1", message: "Some months were mostly filled" }],
      tmy: { months: [{ month: 1, source_year: 2014 }, { month: 2, source_year: 2019 }] },
      excluded_months: [{ year: 2016, month: 7, filled_share: 0.55 }],
      licensing: {
        non_us_rule: true,
        switched_to_reanalysis: true,
        restricted: [{ variable: "dry_bulb_c", hours: 120 }],
        excluded_357: [],
        cc_by_providers: [],
      },
    });
    const { go } = await started({ job, report });
    expect(screen.getByRole("button", { name: "Go to downloads" })).toBeInTheDocument();
    go("download");
    await flush();
    const epw = screen.getByRole("link", { name: "USA_IL_CHICAGO.epw" });
    expect(epw).toHaveAttribute("href", "/api/jobs/job1/files/USA_IL_CHICAGO.epw");
    expect(screen.getByRole("link", { name: "report.json" })).toHaveAttribute("href", "/api/jobs/job1/files/report.json");
    expect(screen.getByRole("link", { name: /zip/ })).toHaveAttribute("href", "/api/jobs/job1/bundle.zip");
    expect(report).toHaveBeenCalledWith("job1");
    expect(within(screen.getByRole("list", { name: "Warnings" })).getByText("Some months were mostly filled")).toBeInTheDocument();
    expect(screen.getByText(/Jan 2014, Feb 2019/)).toBeInTheDocument();
    expect(screen.getByText(/Jul 2016 \(55% filled\)/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Attribution" })).toHaveTextContent("Data: NOAA GHCNh");
    expect(screen.getByRole("heading", { name: "Data licensing" })).toBeInTheDocument();
    expect(screen.getByText(/switched to reanalysis mode/)).toHaveTextContent(/no station observation was used/);
    expect(screen.getByRole("list", { name: "Licence restricted hours" })).toHaveTextContent("dry_bulb_c: 120 hours");
    expect(screen.queryByText(/replaced from ERA5/)).toBeNull();
  });

  it("shows the v1 reason and no list when the run was switched with nothing restricted", async () => {
    const job = vi.fn().mockResolvedValue(status({ state: "succeeded", progress: 1 }));
    const report = vi.fn().mockResolvedValue({
      site: { name: "ADELAIDE" },
      licensing: {
        non_us_rule: true,
        switched_to_reanalysis: true,
        restricted: [],
        excluded_357: [],
        cc_by_providers: [],
      },
    });
    const { go } = await started({ job, report });
    go("download");
    await flush();
    expect(screen.getByRole("heading", { name: "Data licensing" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/uses no GHCNh observations from stations outside the US/);
    expect(screen.getByRole("status")).toHaveTextContent(/no station observation was used/);
    expect(screen.queryByText(/does not allow use here/)).toBeNull();
    expect(screen.queryByRole("list", { name: "Licence restricted hours" })).toBeNull();
  });

  it("falls back to the job's warnings when report.json is missing", async () => {
    const job = vi.fn().mockResolvedValue(
      status({ state: "succeeded", progress: 1, warnings: [{ code: "a", message: "from status" }] }),
    );
    const { go } = await started({ job, report: vi.fn().mockRejectedValue(new Error("404")) });
    go("download");
    await flush();
    expect(screen.getByText("from status")).toBeInTheDocument();
  });

  it("an expired job says so", async () => {
    const job = vi.fn().mockResolvedValue(status({ state: "expired" }));
    await started({ job });
    expect(screen.getByRole("alert")).toHaveTextContent("expired");
  });
});
