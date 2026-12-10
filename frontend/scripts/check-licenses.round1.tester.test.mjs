// @vitest-environment node
// Tester probes for the SPDX wrapper (T27 round 1, change 2): own cases beyond the developer's list.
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

function project(license, overrides, version = "2.3.4") {
  const d = mkdtempSync(join(tmpdir(), "meteoman-tlic-"));
  dirs.push(d);
  json(join(d, "package.json"), { name: "p", version: "1.0.0", private: true, dependencies: { probepkg: version } });
  mkdirSync(join(d, "node_modules/probepkg"), { recursive: true });
  json(join(d, "node_modules/probepkg/package.json"), { name: "probepkg", version, license });
  if (overrides) json(join(d, "license-overrides.json"), overrides);
  return d;
}
const run = (d) => {
  const r = spawnSync("node", [script, "--start", d], { encoding: "utf8" });
  return { status: r.status, out: `${r.stdout}${r.stderr}` };
};

describe("own pass cases", () => {
  it.each([
    "(MIT OR Apache-2.0) AND ISC",
    "GPL-3.0 OR MIT",
    "MIT OR (GPL-3.0 AND LGPL-3.0)",
    "BSD-3-Clause AND (MIT OR GPL-2.0)",
    "ISC+",
  ])("%s", (license) => {
    const r = run(project(license));
    expect(r.status).toBe(0);
    expect(r.out).not.toContain("probepkg@2.3.4");
  });
});

describe("own fail cases", () => {
  it.each([
    "(MIT OR Apache-2.0) AND GPL-3.0",
    "GPL-3.0 OR LGPL-3.0",
    "MIT AND (GPL-3.0 OR AGPL-3.0)",
    "MIT WITH Classpath-exception-2.0",
    "Proprietary",
    "",
  ])("%j", (license) => {
    const r = run(project(license));
    expect(r.status).toBe(1);
    expect(r.out).toContain("probepkg@2.3.4");
  });

  it("array with one bad entry names the package", () => {
    const r = run(project(["ISC", "AGPL-3.0"]));
    expect(r.status).toBe(1);
    expect(r.out).toContain("probepkg@2.3.4");
  });
});

describe("overrides", () => {
  it("exact name@version override lets a failing package pass", () => {
    const r = run(project("GPL-3.0", { "probepkg@2.3.4": "owner approved" }));
    expect(r.status).toBe(0);
    expect(r.out).not.toContain("probepkg@2.3.4:");
  });
  it("override for a different version does not", () => {
    const r = run(project("GPL-3.0", { "probepkg@2.3.5": "wrong version" }));
    expect(r.status).toBe(1);
    expect(r.out).toContain("probepkg@2.3.4");
  });
});
