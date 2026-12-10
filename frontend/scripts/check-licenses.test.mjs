// @vitest-environment node
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it } from "vitest";

const script = resolve(dirname(fileURLToPath(import.meta.url)), "check-licenses.mjs");
const dirs = [];
afterEach(() => dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true })));

const json = (p, o) => writeFileSync(p, JSON.stringify(o));

/** A throwaway project with one production dependency `fake@1.0.0` carrying `license`. */
function project(license, overrides) {
  const d = mkdtempSync(join(tmpdir(), "meteoman-lic-"));
  dirs.push(d);
  json(join(d, "package.json"), { name: "p", version: "1.0.0", private: true, dependencies: { fake: "1.0.0" } });
  mkdirSync(join(d, "node_modules/fake"), { recursive: true });
  json(join(d, "node_modules/fake/package.json"), { name: "fake", version: "1.0.0", license });
  if (overrides) json(join(d, "license-overrides.json"), overrides);
  return d;
}

const run = (d) => {
  const r = spawnSync("node", [script, "--start", d], { encoding: "utf8" });
  return { status: r.status, out: `${r.stdout}${r.stderr}` };
};

describe("licences that pass", () => {
  it.each(["MIT", "(MIT OR GPL-3.0)", "MIT AND Apache-2.0", "Apache-2.0+"])("%s", (license) => {
    const r = run(project(license));
    expect(r.status).toBe(0);
    expect(r.out).not.toContain("fake@1.0.0");
  });
});

describe("licences that fail", () => {
  it.each([
    "GPL-3.0",
    "MIT AND GPL-3.0",
    "(MIT AND GPL-3.0)",
    "Apache-2.0 AND LGPL-3.0",
    "MIT*",
    "MPL-2.0-no-copyleft-exception",
    "Apache-2.0 WITH LLVM-exception",
    "UNKNOWN",
    "UNLICENSED",
  ])("%s", (license) => {
    const r = run(project(license));
    expect(r.status).toBe(1);
    expect(r.out).toContain("fake@1.0.0");
  });

  it("tells the user to check a guessed licence and add an override", () => {
    const r = run(project("MIT*"));
    expect(r.out).toMatch(/check the licence and add an override/);
  });

  it("fails an array of licences unless every entry passes", () => {
    const r = run(project(["MIT", "GPL-3.0"]));
    expect(r.status).toBe(1);
    expect(r.out).toContain("fake@1.0.0");
    expect(run(project(["MIT", "ISC"])).status).toBe(0);
  });
});

describe("overrides", () => {
  it("exclude a failing package by name@version", () => {
    const d = project("GPL-3.0", { "fake@1.0.0": "owner-approved test exception" });
    const r = run(d);
    expect(r.status).toBe(0);
    expect(r.out).not.toContain("GPL");
  });

  it("do not exclude another version", () => {
    const r = run(project("GPL-3.0", { "fake@2.0.0": "other version" }));
    expect(r.status).toBe(1);
    expect(r.out).toContain("fake@1.0.0");
  });
});
