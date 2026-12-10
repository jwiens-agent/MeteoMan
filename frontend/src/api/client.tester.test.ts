import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./client";

function stub(status: number, body: string) {
  const fn = vi.fn(async () => new Response(body, { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("tester: api client", () => {
  it("returns parsed JSON from /api/health", async () => {
    const fn = stub(200, '{"status":"ok","version":"0.1.0"}');
    await expect(api.health()).resolves.toEqual({ status: "ok", version: "0.1.0" });
    expect((fn.mock.calls as unknown as string[][])[0]![0]).toBe("/api/health");
  });

  it("throws ApiError carrying status and string detail", async () => {
    stub(404, '{"detail":"no such job"}');
    const err = await api.job("x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(404);
    expect((err as ApiError).message).toBe("no such job");
  });

  it("keeps non-JSON error bodies as detail and encodes job ids", async () => {
    const fn = stub(502, "bad gateway");
    const err = (await api.job("a/b c").catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(502);
    expect(err.detail).toBe("bad gateway");
    expect((fn.mock.calls as unknown as string[][])[0]![0]).toBe("/api/jobs/a%2Fb%20c");
  });
});
