import { mkdtempSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// End-to-end test of the whole web tool (T30). Not part of CI; run it with `npm run e2e`.
// The server is the real one on fake sources (METEOMAN_FAKE_SOURCES=1, no network) with its own
// temporary data directory. It must be reached as 127.0.0.1 or localhost (the server rejects
// other Host headers).

const repoRoot = resolve(import.meta.dirname, "..");
if (!existsSync(join(import.meta.dirname, "dist", "index.html"))) {
  throw new Error(
    "frontend/dist is missing: run `npm run build` first (the server serves it at /).",
  );
}

// The config is loaded again in every worker; env vars keep one port and one data dir per run.
// A random port avoids clashing with another local server; set E2E_PORT to pin one.
process.env.E2E_PORT ??= String(20000 + Math.floor(Math.random() * 30000));
if (!process.env.E2E_DATA_DIR) {
  // Made here (the config is the first code to run), removed by the reporter after a passing run.
  // Deviation from the usual globalSetup/globalTeardown: the webServer env below is a static
  // config value read at config load, before globalSetup runs (Playwright 1.65), so the dir has
  // to exist now. Cleanup therefore runs through the reporter in `reporter` below: a CLI
  // `--reporter`/`--list` override replaces it and leaves the dir behind, silently. The dir is
  // `$TMPDIR/meteoman-e2e-*`; remove it by hand, or set E2E_DATA_DIR to choose your own.
  process.env.E2E_DATA_DIR = mkdtempSync(join(tmpdir(), "meteoman-e2e-"));
  process.env.E2E_DATA_DIR_OWNED = "1";
}
const port = Number(process.env.E2E_PORT);
const dataDir = process.env.E2E_DATA_DIR;

export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*\.spec\.ts/,
  outputDir: join(dataDir, "results"),
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["./e2e/cleanup-reporter.ts"]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    acceptDownloads: true,
    trace: "retain-on-failure",
  },
  webServer: {
    command: `uv run python -m meteoman serve --host 127.0.0.1 --port ${port}`,
    cwd: repoRoot,
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      METEOMAN_FAKE_SOURCES: "1",
      METEOMAN_DATA_DIR: dataDir,
    },
  },
});
