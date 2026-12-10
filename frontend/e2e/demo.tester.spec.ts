import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

// Tester checks for Cleanup 7: the demo banner is on every step, and the downloaded files and
// the bundle carry the synthetic marker and credit no real provider.

const MARKER = "SYNTHETIC DEMO DATA, not real weather";
const REAL = /NOAA|NASA|Copernicus|ECMWF/;
const repoRoot = resolve(import.meta.dirname, "..", "..");

function unzipText(zip: string, name: string): string {
  return execFileSync(
    process.env.E2E_UV ?? "uv",
    [
      "run",
      "python",
      "-c",
      "import sys,zipfile;z=zipfile.ZipFile(sys.argv[1]);print(z.read(sys.argv[2]).decode())",
      zip,
      name,
    ],
    { cwd: repoRoot, encoding: "utf-8" },
  );
}

function zipNames(zip: string): string[] {
  return JSON.parse(
    execFileSync(
      process.env.E2E_UV ?? "uv",
      [
        "run",
        "python",
        "-c",
        "import sys,zipfile,json;print(json.dumps(zipfile.ZipFile(sys.argv[1]).namelist()))",
        zip,
      ],
      { cwd: repoRoot, encoding: "utf-8" },
    ),
  ) as string[];
}

test("the demo banner is visible on every step", async ({ page }) => {
  await page.goto("/");
  const steps = page
    .getByRole("navigation", { name: "Steps" })
    .getByRole("button");
  const n = await steps.count();
  expect(n).toBeGreaterThanOrEqual(4);
  for (let i = 0; i < n; i++) {
    await steps.nth(i).click();
    await expect(page.getByLabel("Demo data")).toContainText(MARKER);
  }
});

test("bundle members carry the marker and no real provider", async ({
  page,
}, info) => {
  await page.goto("/");
  await page.getByLabel(/Search stations/).fill("chicago");
  await page
    .getByRole("list", { name: "Search results" })
    .getByRole("button", { name: /CHICAGO OHARE INTL AP \(USW00094846/ })
    .click();
  const nav = page.getByRole("navigation", { name: "Steps" });
  await nav.getByRole("button", { name: /^\d\. Product$/ }).click();
  await page.getByRole("radio", { name: /^DDY – design days/ }).check();
  await nav
    .getByRole("button", { name: /^\d\. Date range and options$/ })
    .click();
  await page.getByLabel(/First year/).fill("2018");
  await page.getByLabel(/Last year/).fill("2022");
  await nav.getByRole("button", { name: /^\d\. Run$/ }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const toDownloads = page.getByRole("button", { name: "Go to downloads" });
  await expect(toDownloads).toBeVisible({ timeout: 90_000 });
  await toDownloads.click();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page
      .getByRole("region", { name: "Download" })
      .getByRole("link", { name: /Download everything/ })
      .click(),
  ]);
  const zip = resolve(info.outputDir, "bundle.zip");
  await download.saveAs(zip);
  const names = zipNames(zip);
  const texty = names.filter((n) => /\.(ddy|epw|md|json)$/.test(n));
  expect(texty.length).toBeGreaterThanOrEqual(2);
  for (const name of texty) {
    const text = unzipText(zip, name);
    expect(text, name).toContain(
      name.endsWith(".epw") ? MARKER.replace(",", ";") : MARKER,
    );
    expect(text, name).not.toMatch(REAL);
  }
  expect(readFileSync(zip).length).toBeGreaterThan(0);
});
