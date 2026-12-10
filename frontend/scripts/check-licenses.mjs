// Licence check for production npm dependencies (PLAN §5, D25).
// Usage: node scripts/check-licenses.mjs [--start <dir>]
// Exits non-zero if any production package has a licence outside the allow-list.
import { spawnSync } from "node:child_process";
import { readFileSync, existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const ALLOWED = [
  "MIT",
  "BSD-2-Clause",
  "BSD-3-Clause",
  "Apache-2.0",
  "ISC",
  "0BSD",
  "PSF-2.0",
  "Python-2.0",
  "MPL-2.0",
  "Unlicense",
  "CC0-1.0",
  "CC-BY-4.0",
  "BlueOak-1.0.0",
];

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const i = args.indexOf("--start");
const start = i >= 0 && args[i + 1] ? resolve(args[i + 1]) : root;

const cli = ["--production", "--excludePrivatePackages", "--summary", "--start", start, "--onlyAllow", ALLOWED.join(";")];
const overrides = resolve(start, "license-overrides.json");
if (existsSync(overrides)) {
  // Owner-approved exceptions: { "pkg@1.2.3": "one-line justification" }.
  const names = Object.keys(JSON.parse(readFileSync(overrides, "utf8")));
  if (names.length) cli.push("--excludePackages", names.join(";"));
}
const bin = resolve(root, "node_modules/.bin/license-checker-rseidelsohn");
const r = spawnSync(bin, cli, { stdio: "inherit" });
process.exit(r.status ?? 1);
