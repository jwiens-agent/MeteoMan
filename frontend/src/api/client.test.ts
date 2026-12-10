import { afterEach, expect, expectTypeOf, it, vi } from "vitest";
import { api, ApiError } from "./client";
import type { JobCreated, JobRequest, JobStatus } from "./client";
import type { components } from "./types";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

it("returns parsed JSON on success", async () => {
  const fn = mockFetch(200, { status: "ok" });
  await expect(api.health()).resolves.toEqual({ status: "ok" });
  expect(fn).toHaveBeenCalledWith("/api/health", undefined);
});

it("throws ApiError carrying the server's detail", async () => {
  mockFetch(404, { detail: "no such job" });
  const err = await api.job("a/b").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).status).toBe(404);
  expect((err as ApiError).message).toBe("no such job");
});

it("escapes the job id in the path", async () => {
  const fn = mockFetch(200, {});
  await api.job("a/b");
  expect(fn.mock.calls[0]).toEqual(["/api/jobs/a%2Fb", undefined]);
});

it("createJob resolves to JobCreated (the 202 answer), not JobStatus", async () => {
  const fn = mockFetch(202, { job_id: "j1" });
  const created = await api.createJob({} as JobRequest);
  expect(created).toEqual({ job_id: "j1" });
  expect(fn).toHaveBeenCalledWith("/api/jobs", expect.objectContaining({ method: "POST" }));
  // Compile-time checks, enforced by `npm run typecheck`.
  expectTypeOf(created).toEqualTypeOf<JobCreated>();
  expectTypeOf(created).not.toEqualTypeOf<JobStatus>();
  expectTypeOf<JobCreated>().toEqualTypeOf<components["schemas"]["JobCreated"]>();
});
