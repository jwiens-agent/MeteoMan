// @vitest-environment node
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, expect, it } from "vitest";

const script = resolve(dirname(fileURLToPath(import.meta.url)), "check-licenses.mjs");
const dirs = [];
afterEach(() => dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true })));

function project(license) {
  const d = mkdtempSync(join(tmpdir(), "meteoman-lic-"));
  dirs.push(d);
  const json = (p, o) => writeFileSync(p, JSON.stringify(o));
  json(join(d, "package.json"), { name: "p", version: "1.0.0", private: true, dependencies: { fake: "1.0.0" } });
  mkdirSync(join(d, "node_modules/fake"), { recursive: true });
  json(join(d, "node_modules/fake/package.json"), { name: "fake", version: "1.0.0", license });
  return d;
}

const run = (d) => spawnSync("node", [script, "--start", d], { encoding: "utf8" });

it("passes an allow-listed licence", () => {
  expect(run(project("MIT")).status).toBe(0);
});

it("fails a fake GPL-3.0 dependency", () => {
  expect(run(project("GPL-3.0")).status).not.toBe(0);
});
