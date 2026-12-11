import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import type { StepId } from "../../steps";
import type { LocationSelection } from "../location/LocationStep";
import type { JobApi } from "./api";
import { config, stationSel, status } from "./fixtures";
import JobFlow from "./JobFlow";

// Cleanup 6: the T29 follow-ups (PR #42, architect items 1-8).
const UPLOAD_ID = "b".repeat(32);
const typicalUpload = {
  upload_id: UPLOAD_ID,
  years: [2001],
  site: {
    name: "X",
    country: "US",
    lat: 1,
    lon: 2,
    elevation_m: 3,
    tz_offset_h: -6,
    wmo: "1",
  },
  typical: { is_typical: true, reasons: ["months come from different years"] },
};

function setup(
  selection: LocationSelection = stationSel,
  over: Partial<JobApi> = {},
) {
  const jobs: JobApi = {
    createJob: vi.fn().mockResolvedValue({ job_id: "job1" }),
    job: vi.fn().mockResolvedValue(status({ state: "running", progress: 0.4 })),
    report: vi.fn().mockResolvedValue({}),
    ...over,
  };
  const upload = vi.fn();
  const view = (step: StepId) => (
    <JobFlow
      step={step}
      selection={selection}
      jobs={jobs}
      loadConfig={() => Promise.resolve(config)}
      upload={upload}
      pollMs={1500}
      now={() => new Date("2026-12-10T12:00:00")}
    />
  );
  const r = render(view("product"));
  return { jobs, upload, go: (s: StepId) => r.rerender(view(s)) };
}

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

describe("T29 follow-ups: form", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());

  it("#1 a refused run's message goes away when the form changes", async () => {
    const { go } = setup(stationSel, {
      createJob: vi
        .fn()
        .mockRejectedValue(
          new ApiError(422, "the period ends after the newest data"),
        ),
    });
    await flush();
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await flush();
    expect(
      screen.getByText(/The job was not started: the period ends/),
    ).toBeInTheDocument();
    go("options");
    fireEvent.change(screen.getByLabelText("First day"), {
      target: { value: "2025-02-01" },
    });
    go("run");
    expect(screen.queryByText(/The job was not started/)).toBeNull();
  });

  it("#2 the upload stays on the Product step with the D1 warning, and Remove clears it", async () => {
    const { go, upload } = setup(null);
    upload.mockResolvedValue(typicalUpload);
    await flush();
    fireEvent.click(screen.getByLabelText(/DDY from an uploaded/));
    fireEvent.change(screen.getByLabelText(/EPW file/), {
      target: { files: [new File(["x"], "a.epw")] },
    });
    await flush();
    expect(screen.getByText(/File accepted/)).toBeInTheDocument();
    go("run");
    expect(screen.getByText(/File: X, years 2001/)).toBeInTheDocument();
    go("product");
    // Back on Product: the file and the typical-year warning are still shown.
    expect(screen.getByText(/File accepted/)).toBeInTheDocument();
    expect(screen.getByText(/Warning: typical-year file/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove file" }));
    expect(screen.queryByText(/File accepted/)).toBeNull();
    expect(screen.queryByText(/Warning: typical-year file/)).toBeNull();
    go("run");
    expect(screen.getByText(/File: none uploaded/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    expect(screen.getByText("Upload an EPW file first.")).toBeInTheDocument();
  });

  it("#3 a weight sum other than 1 blocks Run and the running sum is shown", async () => {
    const { go } = setup();
    await flush();
    fireEvent.click(screen.getByLabelText(/TMY – typical/));
    go("options");
    expect(screen.getByLabelText("Weight sum")).toHaveTextContent(
      "Sum: 1 (OK)",
    );
    fireEvent.change(screen.getByLabelText("Weight ghi"), {
      target: { value: "0.5" },
    });
    expect(screen.getByLabelText("Weight sum")).toHaveTextContent(
      "Sum: 1.25 (must be 1)",
    );
    expect(
      screen.getByText("TMY weights must sum to 1; they sum to 1.25."),
    ).toBeInTheDocument();
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    go("options");
    fireEvent.change(screen.getByLabelText("Weight dni"), {
      target: { value: "0" },
    });
    expect(screen.getByLabelText("Weight sum")).toHaveTextContent(
      "Sum: 1 (OK)",
    );
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeEnabled();
  });

  it("#7 the year inputs are bounded 1900-2100 and 1800 is refused", async () => {
    const { go } = setup();
    await flush();
    fireEvent.click(screen.getByLabelText(/TMY – typical/));
    go("options");
    const first = screen.getByLabelText("First year");
    expect(first).toHaveAttribute("min", "1900");
    expect(first).toHaveAttribute("max", "2100");
    expect(screen.getByLabelText("Last year")).toHaveAttribute("max", "2100");
    fireEvent.change(first, { target: { value: "1800" } });
    expect(
      screen.getByText("Years must be between 1900 and 2100."),
    ).toBeInTheDocument();
    go("run");
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  });
});

describe("T29 follow-ups: job and report", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());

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

  it("#5 says the summary is unavailable when report.json cannot be read", async () => {
    const { go } = await started({
      job: vi
        .fn()
        .mockResolvedValue(status({ state: "succeeded", progress: 1 })),
      report: vi.fn().mockRejectedValue(new Error("404")),
    });
    go("download");
    await flush();
    expect(
      screen.getByText("Summary unavailable, see report.md."),
    ).toBeInTheDocument();
  });

  it("#5 says it too when report.json is not an object", async () => {
    const { go } = await started({
      job: vi
        .fn()
        .mockResolvedValue(status({ state: "succeeded", progress: 1 })),
      report: vi.fn().mockResolvedValue("not json"),
    });
    go("download");
    await flush();
    expect(
      screen.getByText("Summary unavailable, see report.md."),
    ).toBeInTheDocument();
  });

  it("#5 shows no such note when the report loads", async () => {
    const { go } = await started({
      job: vi
        .fn()
        .mockResolvedValue(status({ state: "succeeded", progress: 1 })),
      report: vi.fn().mockResolvedValue({}),
    });
    go("download");
    await flush();
    expect(screen.queryByText(/Summary unavailable/)).toBeNull();
  });

  it("#6 a late answer of the previous job is ignored after the next job was created", async () => {
    // job1's first tick is still pending when the user starts job2. It resolves right after
    // createJob returned and before the polling effect of job2 took over (same act).
    type Status = ReturnType<typeof status>;
    let answerJob1: (s: Status) => void = () => undefined;
    const job1Tick = new Promise<Status>((resolve) => {
      answerJob1 = resolve;
    });
    let created2: (v: { job_id: string }) => void = () => undefined;
    const createJob2 = new Promise<{ job_id: string }>((resolve) => {
      created2 = resolve;
    });
    const job = vi.fn((id: string) =>
      id === "job1" ? job1Tick : new Promise<Status>(() => undefined),
    );
    const report = vi.fn().mockResolvedValue({});
    const createJob = vi
      .fn()
      .mockResolvedValueOnce({ job_id: "job1" })
      .mockReturnValueOnce(createJob2);
    const { go } = await started({ job, report, createJob });
    expect(screen.getByText(/Job job1/)).toBeInTheDocument();
    go("run");
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    await flush();
    await act(async () => {
      created2({ job_id: "job2" });
      answerJob1(status({ job_id: "job1", state: "succeeded", progress: 1 }));
      await vi.advanceTimersByTimeAsync(0);
    });
    go("progress");
    await flush();
    expect(screen.getByText(/Job job2/)).toBeInTheDocument();
    expect(
      screen.getByText("Waiting for the first status…"),
    ).toBeInTheDocument();
    expect(report).not.toHaveBeenCalledWith("job2");
  });

  it("#8 shows the site name and the data mode from the report", async () => {
    const { go } = await started({
      job: vi
        .fn()
        .mockResolvedValue(status({ state: "succeeded", progress: 1 })),
      report: vi
        .fn()
        .mockResolvedValue({
          site: { name: "CHICAGO OHARE" },
          mode: "station",
        }),
    });
    go("download");
    await flush();
    expect(
      screen.getByText("Site: CHICAGO OHARE, data mode: station."),
    ).toBeInTheDocument();
  });
});
