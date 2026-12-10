import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StepId } from "../../steps";
import type { JobApi } from "./api";
import { config, stationSel, status } from "./fixtures";
import JobFlow from "./JobFlow";

// Tester check for Cleanup 7 (PR #44 architect m1): an old poll tick that resolves after
// createJob returned must not change what is shown for the new job.
type Status = ReturnType<typeof status>;

function deferred<T>() {
  let resolve: (v: T) => void = () => undefined;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

function mount(jobs: JobApi) {
  const view = (step: StepId) => (
    <JobFlow
      step={step}
      selection={stationSel}
      jobs={jobs}
      loadConfig={() => Promise.resolve(config)}
      upload={vi.fn()}
      pollMs={1500}
      now={() => new Date("2026-12-10T12:00:00")}
    />
  );
  const r = render(view("product"));
  return (s: StepId) => r.rerender(view(s));
}

async function runTwice(
  job: JobApi["job"],
  report: JobApi["report"],
  lateAnswer: () => void,
) {
  const created2 = deferred<{ job_id: string }>();
  const createJob = vi
    .fn()
    .mockResolvedValueOnce({ job_id: "job1" })
    .mockReturnValueOnce(created2.promise);
  const go = mount({ createJob, job, report });
  await flush();
  go("run");
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  await flush();
  go("progress");
  await flush();
  expect(screen.getByText(/Job job1/)).toBeInTheDocument();
  go("run");
  fireEvent.click(screen.getByRole("button", { name: "Run" }));
  await flush();
  // createJob(2) returns and the old tick resolves inside the same act
  await act(async () => {
    created2.resolve({ job_id: "job2" });
    lateAnswer();
    await vi.advanceTimersByTimeAsync(0);
  });
  go("progress");
  await flush();
}

describe("poll guard: a late tick of the previous job", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());

  it("a late FAILED answer of job1 does not mark job2 as failed", async () => {
    const tick1 = deferred<Status>();
    const job = vi.fn((id: string) =>
      id === "job1" ? tick1.promise : new Promise<Status>(() => undefined),
    ) as unknown as JobApi["job"];
    const report = vi.fn().mockResolvedValue({});
    await runTwice(job, report, () =>
      tick1.resolve(status({ job_id: "job1", state: "failed", progress: 0.2 })),
    );
    expect(screen.getByText(/Job job2/)).toBeInTheDocument();
    expect(
      screen.getByText("Waiting for the first status…"),
    ).toBeInTheDocument();
    expect(report).not.toHaveBeenCalledWith("job2");
    expect(screen.queryByText(/failed/i)).toBeNull();
  });

  it("the new job's own answer is still shown afterwards", async () => {
    const tick1 = deferred<Status>();
    const job = vi.fn((id: string) =>
      id === "job1"
        ? tick1.promise
        : Promise.resolve(
            status({ job_id: "job2", state: "running", progress: 0.5 }),
          ),
    ) as unknown as JobApi["job"];
    const report = vi.fn().mockResolvedValue({});
    await runTwice(job, report, () =>
      tick1.resolve(
        status({ job_id: "job1", state: "succeeded", progress: 1 }),
      ),
    );
    await flush();
    expect(screen.getByText(/Job job2/)).toBeInTheDocument();
    expect(
      screen.queryByText("Waiting for the first status…"),
    ).not.toBeInTheDocument();
    expect(report).not.toHaveBeenCalledWith("job2");
  });
});
