import { rmSync } from "node:fs";
import type { FullResult, Reporter } from "@playwright/test/reporter";

/**
 * Removes the temporary data directory after a passing run and keeps it after a failing one (it
 * holds the traces and the server's files). Only a directory the config made is removed: with
 * `E2E_DATA_DIR` set by the caller, `E2E_DATA_DIR_OWNED` is not set and nothing is deleted.
 */
export default class CleanupReporter implements Reporter {
  private readonly dir =
    process.env.E2E_DATA_DIR_OWNED === "1"
      ? process.env.E2E_DATA_DIR
      : undefined;

  private passed = false;

  printsToStdio(): boolean {
    return false;
  }

  onEnd(result: FullResult): void {
    this.passed = result.status === "passed";
  }

  // After Playwright wrote its last file (`.last-run.json`) into the directory.
  async onExit(): Promise<void> {
    if (!this.dir) return;
    if (this.passed) {
      rmSync(this.dir, { recursive: true, force: true });
    } else {
      process.stdout.write(`e2e data kept for inspection: ${this.dir}\n`);
    }
  }
}
