// Generate src/api/types.ts from ../schemas/openapi.json (the only source of API types).
// `--check` regenerates into a temp file and fails if the committed file differs.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const schema = resolve(root, "../schemas/openapi.json");
const target = resolve(root, "src/api/types.ts");
const bin = resolve(root, "node_modules/.bin/openapi-typescript");
const check = process.argv.includes("--check");

const dir = check ? mkdtempSync(join(tmpdir(), "meteoman-types-")) : null;
const out = dir ? join(dir, "types.ts") : target;
try {
  execFileSync(bin, [schema, "-o", out], { stdio: ["ignore", "ignore", "inherit"] });
  if (check) {
    if (readFileSync(out, "utf8") !== readFileSync(target, "utf8")) {
      console.error("src/api/types.ts is stale: run `npm run gen:types` and commit the result.");
      process.exit(1);
    }
    console.log("src/api/types.ts is up to date.");
  } else {
    console.log("wrote src/api/types.ts");
  }
} finally {
  if (dir) rmSync(dir, { recursive: true, force: true });
}
