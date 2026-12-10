import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest";
import { api } from "./client";
import type { JobCreated, JobRequest, JobStatus } from "./client";
import type { paths } from "./types";

afterEach(() => vi.unstubAllGlobals());

describe("createJob typing and behaviour (T27 round 1, change 1)", () => {
  it("JobCreated is the 202 body from paths, not JobStatus", () => {
    expectTypeOf<JobCreated>().toEqualTypeOf<
      paths["/api/jobs"]["post"]["responses"]["202"]["content"]["application/json"]
    >();
    expectTypeOf<JobCreated>().not.toEqualTypeOf<JobStatus>();
    expectTypeOf(api.createJob).returns.resolves.toEqualTypeOf<JobCreated>();
    expectTypeOf(api.createJob).parameter(0).toEqualTypeOf<JobRequest>();
  });

  it("posts JSON and resolves to the parsed 202 body", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ job_id: "abc" }), { status: 202 }));
    vi.stubGlobal("fetch", fetchMock);
    const req = {} as JobRequest;
    const out = await api.createJob(req);
    expect(out).toEqual({ job_id: "abc" });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/jobs");
    expect(init.method).toBe("POST");
  });
});
