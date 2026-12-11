import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

// The whole web flow against the real server on fake sources (AC9): search a station, run AMY,
// TMY and DDY, download the files, then upload an EPW and run DDY from it.

const repoRoot = resolve(import.meta.dirname, "..", "..");
const MARKER = "SYNTHETIC DEMO DATA, not real weather";
// The EPW writer puts the marker on a comma separated header line, so its comma becomes ";".
const EPW_MARKER = MARKER.replace(",", ";");
const REAL_PROVIDERS = /NOAA|NASA|Copernicus|ECMWF/;
const UPLOAD_FIXTURE = resolve(
  repoRoot,
  "tests",
  "fixtures",
  "epw",
  "tmyx_small.epw",
);

interface EpwCheck {
  rows?: number;
  names?: string[];
  epws?: Record<string, { rows: number }>;
}

/** Parse a downloaded file with the real `read_epw` (a small Python step). */
function checkWithReadEpw(path: string): EpwCheck {
  const out = execFileSync(
    process.env.E2E_UV ?? "uv",
    ["run", "python", resolve(import.meta.dirname, "check_epw.py"), path],
    { cwd: repoRoot, encoding: "utf-8" },
  );
  return JSON.parse(out) as EpwCheck;
}

/** Demo output says so, and credits no real provider (Cleanup 7). */
function expectMarked(path: string, marker: string) {
  const text = readFileSync(path, "utf-8");
  expect(text, path).toContain(marker);
  expect(text, path).not.toMatch(REAL_PROVIDERS);
}

async function goToStep(page: Page, label: string) {
  await page
    .getByRole("navigation", { name: "Steps" })
    .getByRole("button", { name: new RegExp(`^\\d\\. ${label}$`) })
    .click();
}

async function pickStation(page: Page) {
  await page.goto("/");
  await expect(page.getByLabel("Demo data")).toContainText(MARKER);
  await page.getByLabel(/Search stations/).fill("chicago");
  await page
    .getByRole("list", { name: "Search results" })
    .getByRole("button", { name: /CHICAGO OHARE INTL AP \(USW00094846/ })
    .click();
}

async function choose(page: Page, productLabel: RegExp) {
  await goToStep(page, "Product");
  await page.getByRole("radio", { name: productLabel }).check();
  await goToStep(page, "Date range and options");
}

async function runAndWait(page: Page) {
  await goToStep(page, "Run");
  const run = page.getByRole("button", { name: "Run", exact: true });
  await expect(run).toBeEnabled();
  await run.click();
  await expect(page.getByRole("region", { name: "Progress" })).toBeVisible();
  const toDownloads = page.getByRole("button", { name: "Go to downloads" });
  await expect(toDownloads).toBeVisible({ timeout: 90_000 });
  await toDownloads.click();
  await expect(
    page
      .getByRole("region", { name: "Download" })
      .getByRole("heading", { name: "Files" }),
  ).toBeVisible();
}

/** Download every file link and the bundle; return saved paths by link text. */
async function downloadAll(page: Page, dir: string) {
  const links = page
    .getByRole("region", { name: "Download" })
    .getByRole("link");
  const count = await links.count();
  expect(count).toBeGreaterThanOrEqual(2);
  const saved: Record<string, string> = {};
  for (let i = 0; i < count; i++) {
    const link = links.nth(i);
    const label = ((await link.textContent()) ?? `file${i}`).trim();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      link.click(),
    ]);
    const path = resolve(dir, `${i}-${download.suggestedFilename()}`);
    await download.saveAs(path);
    saved[label.startsWith("Download everything") ? "bundle.zip" : label] =
      path;
  }
  return saved;
}

test("search → AMY → downloads (EPW passes read_epw)", async ({
  page,
}, info) => {
  await pickStation(page);
  await choose(page, /^AMY/);
  await page.getByLabel("First day").fill("2023-01-01");
  await page.getByLabel("Last day").fill("2023-01-07");
  await runAndWait(page);
  const saved = await downloadAll(page, info.outputDir);
  const epwName = Object.keys(saved).find((n) => n.endsWith(".epw"));
  expect(
    epwName,
    `an .epw among ${Object.keys(saved).join(", ")}`,
  ).toBeTruthy();
  expect(readFileSync(saved[epwName!]!, "utf-8").startsWith("LOCATION,")).toBe(
    true,
  );
  expect(checkWithReadEpw(saved[epwName!]!).rows).toBeGreaterThan(0);
  expectMarked(saved[epwName!]!, EPW_MARKER);
  const reportName = Object.keys(saved).find((n) => n.includes("report.json"));
  expect(
    reportName,
    `report.json among ${Object.keys(saved).join(", ")}`,
  ).toBeTruthy();
  expectMarked(saved[reportName!]!, MARKER);
  const bundle = checkWithReadEpw(saved["bundle.zip"]!);
  expect(bundle.names).toEqual(
    expect.arrayContaining([epwName!, "report.json"]),
  );
});

test("search → TMY → downloads", async ({ page }, info) => {
  await pickStation(page);
  await choose(page, /^TMY/);
  await page.getByLabel(/First year/).fill("2018");
  await page.getByLabel(/Last year/).fill("2022");
  await runAndWait(page);
  const saved = await downloadAll(page, info.outputDir);
  const epwName = Object.keys(saved).find((n) => n.endsWith(".epw"));
  expect(epwName).toBeTruthy();
  expect(checkWithReadEpw(saved[epwName!]!).rows).toBe(8760);
  expectMarked(saved[epwName!]!, EPW_MARKER);
});

test("search → DDY → downloads", async ({ page }, info) => {
  await pickStation(page);
  await choose(page, /^DDY – design days/);
  await page.getByLabel(/First year/).fill("2018");
  await page.getByLabel(/Last year/).fill("2022");
  await runAndWait(page);
  const saved = await downloadAll(page, info.outputDir);
  const ddyName = Object.keys(saved).find((n) => n.endsWith(".ddy"));
  expect(ddyName).toBeTruthy();
  expect(readFileSync(saved[ddyName!]!, "utf-8")).toContain(
    "SizingPeriod:DesignDay",
  );
  expectMarked(saved[ddyName!]!, MARKER);
});

test("upload an EPW → DDY from the upload", async ({ page }, info) => {
  await page.goto("/");
  await goToStep(page, "Product");
  await page.getByRole("radio", { name: /^DDY from an uploaded EPW/ }).check();
  await page.getByLabel(/EPW file/).setInputFiles(UPLOAD_FIXTURE);
  await expect(page.getByText(/File accepted/)).toBeVisible();
  await runAndWait(page);
  const saved = await downloadAll(page, info.outputDir);
  const ddyName = Object.keys(saved).find((n) => n.endsWith(".ddy"));
  expect(ddyName).toBeTruthy();
  expect(readFileSync(saved[ddyName!]!, "utf-8")).toContain(
    "SizingPeriod:DesignDay",
  );
});
