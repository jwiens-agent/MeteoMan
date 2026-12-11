import { expect, test } from "@playwright/test";

// Tester checks: server host guard, and the upload step rejects a file that is not an EPW.

test("health endpoint answers on 127.0.0.1", async ({ request }) => {
  const res = await request.get("/api/health");
  expect(res.ok()).toBe(true);
});

test("server rejects a foreign Host header", async ({ request }) => {
  const res = await request.get("/api/health", { headers: { Host: "evil.example.com" } });
  expect(res.status()).toBeGreaterThanOrEqual(400);
});

test("upload of a non-EPW file is not accepted", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("navigation", { name: "Steps" })
    .getByRole("button", { name: /^\d\. Product$/ })
    .click();
  await page.getByRole("radio", { name: /DDY from an uploaded EPW/ }).check();
  await page.locator('input[type="file"]').setInputFiles({
    name: "junk.epw",
    mimeType: "text/plain",
    buffer: Buffer.from("this is not an epw file\n"),
  });
  await expect(page.getByText("File accepted")).toHaveCount(0, { timeout: 10_000 });
  await expect(page.getByRole("alert").first()).toBeVisible();
});
