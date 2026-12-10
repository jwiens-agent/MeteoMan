// Licence check for production npm dependencies (PLAN §5, D25).
// Usage: node scripts/check-licenses.mjs [--start <dir>]
// Lists production packages with license-checker-rseidelsohn (--json) and evaluates every
// licence here, with the same rules as scripts/check_licenses.py::expression_ok:
//   - SPDX `AND`, `OR` and parentheses are evaluated; `WITH` and ids outside ALLOWED fail;
//   - UNKNOWN / UNLICENSED fail; a trailing `*` (licence guessed from a file) fails;
//   - an array of licences passes only when every entry passes.
// Packages named in <start>/license-overrides.json ("name@version") are skipped.
// Exits 1 and prints each failing `name@version: licence` when any package fails.
import { spawnSync } from "node:child_process";
import { readFileSync, existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const ALLOWED = new Set([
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
]);

/** Evaluate a simple SPDX expression (AND, OR, parentheses; WITH is unsupported). */
export function expressionOk(expr) {
  const tokens = expr.match(/\(|\)|[^\s()]+/g) ?? [];
  let pos = 0;
  const isOp = (op) => pos < tokens.length && tokens[pos].toUpperCase() === op;

  function parseOr() {
    let value = parseAnd();
    while (isOp("OR")) {
      pos += 1;
      value = parseAnd() || value;
    }
    return value;
  }

  function parseAnd() {
    let value = parseAtom();
    while (isOp("AND")) {
      pos += 1;
      value = parseAtom() && value;
    }
    return value;
  }

  function parseAtom() {
    if (pos >= tokens.length) return false;
    const tok = tokens[pos];
    pos += 1;
    if (tok === "(") {
      const value = parseOr();
      if (pos < tokens.length && tokens[pos] === ")") pos += 1;
      return value;
    }
    return ALLOWED.has(tok.replace(/\+$/, "")) || ALLOWED.has(tok);
  }

  const result = parseOr();
  return result && pos === tokens.length;
}

/** Why a package's licence field fails, or null when it passes. */
export function licenseProblem(licenses) {
  const entries = Array.isArray(licenses) ? licenses : [licenses];
  if (entries.length === 0) return "no licence found";
  for (const entry of entries) {
    const text = String(entry ?? "").trim();
    if (text.endsWith("*")) {
      return "licence guessed from a file; check the licence and add an override";
    }
    if (!text || !expressionOk(text)) return "not on the allow-list";
  }
  return null;
}

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const i = args.indexOf("--start");
const start = i >= 0 && args[i + 1] ? resolve(args[i + 1]) : root;

let overridden = new Set();
const overridesFile = resolve(start, "license-overrides.json");
if (existsSync(overridesFile)) {
  // Owner-approved exceptions: { "pkg@1.2.3": "one-line justification" }.
  overridden = new Set(Object.keys(JSON.parse(readFileSync(overridesFile, "utf8"))));
}

const bin = resolve(root, "node_modules/.bin/license-checker-rseidelsohn");
const r = spawnSync(bin, ["--production", "--excludePrivatePackages", "--json", "--start", start], {
  encoding: "utf8",
  maxBuffer: 64 * 1024 * 1024,
});
if (r.status !== 0) {
  process.stderr.write(r.stderr || `license-checker failed (${r.error ?? r.status})\n`);
  process.exit(1);
}

const packages = JSON.parse(r.stdout);
const failures = [];
let checked = 0;
for (const [id, info] of Object.entries(packages)) {
  if (overridden.has(id)) continue;
  checked += 1;
  const problem = licenseProblem(info.licenses);
  if (problem) {
    const shown = Array.isArray(info.licenses) ? `[${info.licenses.join(", ")}]` : info.licenses;
    failures.push(`${id}: ${shown} (${problem})`);
  }
}

if (failures.length) {
  console.error(`Licence check FAILED for ${failures.length} package(s):`);
  for (const line of failures) console.error(`  ${line}`);
  process.exit(1);
}
console.log(`Licence check passed: ${checked} production package(s), ${overridden.size} override(s).`);
