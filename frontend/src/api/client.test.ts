import { afterEach, expect, it, vi } from "vitest";
import { api, ApiError } from "./client";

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
