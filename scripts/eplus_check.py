"""EnergyPlus acceptance check for generated weather files (SPEC AC4, D6).

    ENERGYPLUS_DIR=/path/to/EnergyPlus-26.2.0-... uv run python scripts/eplus_check.py <epw> <ddy>

Runs the minimal model ``tests/eplus/minimal.idf`` twice and fails when EnergyPlus reports a
severe or fatal error (``eplusout.err``) or does not finish:

1. sizing run: the DDY's ``Site:Location`` and ``SizingPeriod:DesignDay`` objects are appended
   to the model and run with ``energyplus -D`` (design days only);
2. annual run: the same model plus the EPW (``energyplus -w <epw>``): the sizing periods and the
   Jan 1 - Dec 31 ``RunPeriod``.

Exit status: 0 = both runs clean, 1 = severe/fatal error or incomplete run, 2 = bad usage or
no EnergyPlus install. Warnings are counted and listed but do not fail the check.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ENV_VAR = "ENERGYPLUS_DIR"
MODEL = Path(__file__).resolve().parents[1] / "tests" / "eplus" / "minimal.idf"
#: Wall-clock limit for one EnergyPlus run (an annual run of the minimal model takes seconds).
RUN_TIMEOUT_S = 600


@dataclass
class RunResult:
    """Outcome of one EnergyPlus run."""

    name: str
    returncode: int
    out_dir: Path
    severe: list[str] = field(default_factory=list)
    fatal: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    completed: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and self.completed and not self.severe and not self.fatal


def energyplus_exe(eplus_dir: str | os.PathLike[str]) -> Path:
    """The ``energyplus`` executable of an install, or ``FileNotFoundError``."""
    exe = Path(eplus_dir) / "energyplus"
    if not exe.is_file():
        raise FileNotFoundError(f"no energyplus executable in {eplus_dir} (set {ENV_VAR})")
    return exe


def parse_err(text: str) -> tuple[list[str], list[str], list[str], bool]:
    """Split an ``eplusout.err`` into (severe, fatal, warnings, completed) message lists.

    A message is its first line (``   ** Severe  ** text``) plus the ``   **   ~~~   **``
    continuation lines that follow it.
    """
    buckets: dict[str, list[str]] = {"Severe": [], "Fatal": [], "Warning": []}
    current: str | None = None
    completed = False
    for line in text.splitlines():
        s = line.strip()
        if "EnergyPlus Completed Successfully" in s:
            completed = True
        if s.startswith("**"):
            parts = s.split("**")
            kind = parts[1].strip() if len(parts) > 2 else ""
            body = "**".join(parts[2:]).strip()
            if kind in buckets:
                buckets[kind].append(body)
                current = kind
            elif kind == "~~~" and current is not None:
                buckets[current][-1] += " | " + body
            else:
                current = None
        else:
            current = None
    return buckets["Severe"], buckets["Fatal"], buckets["Warning"], completed


def run_energyplus(
    eplus_dir: str | os.PathLike[str],
    idf: Path,
    out_dir: Path,
    name: str,
    *,
    epw: Path | None = None,
    design_days_only: bool = False,
) -> RunResult:
    """Run EnergyPlus on ``idf`` and parse ``eplusout.err``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(energyplus_exe(eplus_dir)),
        "-d",
        str(out_dir),
        "-i",
        str(Path(eplus_dir) / "Energy+.idd"),
    ]
    if design_days_only:
        cmd.append("-D")
    if epw is not None:
        cmd += ["-w", str(epw)]
    cmd.append(str(idf))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=RUN_TIMEOUT_S)
    err_file = out_dir / "eplusout.err"
    err_text = err_file.read_text(encoding="utf-8", errors="replace") if err_file.exists() else ""
    severe, fatal, warnings, completed = parse_err(err_text)
    if not err_text:
        fatal = [f"no eplusout.err written; stderr: {proc.stderr.strip()[-300:]}"]
    return RunResult(name, proc.returncode, out_dir, severe, fatal, warnings, completed)


def run_check(
    epw: str | os.PathLike[str],
    ddy: str | os.PathLike[str],
    eplus_dir: str | os.PathLike[str],
    work_dir: str | os.PathLike[str],
) -> list[RunResult]:
    """Sizing run with the DDY, then annual run with the EPW. Returns both results."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    model = MODEL.read_text(encoding="utf-8")
    ddy_text = Path(ddy).read_text(encoding="utf-8", errors="replace")
    idf = work / "model_with_ddy.idf"
    idf.write_text(model + "\n! ---- appended DDY ----\n" + ddy_text + "\n", encoding="utf-8")
    sizing = run_energyplus(
        eplus_dir, idf, work / "sizing", "sizing run (DDY)", design_days_only=True
    )
    annual = run_energyplus(
        eplus_dir, idf, work / "annual", "annual run (EPW)", epw=Path(epw).resolve()
    )
    return [sizing, annual]


def version_line(eplus_dir: str | os.PathLike[str]) -> str:
    """First line of ``energyplus --version`` (for the summary header)."""
    proc = subprocess.run(
        [str(energyplus_exe(eplus_dir)), "--version"], capture_output=True, text=True, timeout=60
    )
    return (proc.stdout.strip().splitlines() or ["EnergyPlus (version unknown)"])[0]


def summary(results: list[RunResult], limit: int = 10) -> str:
    """Human-readable error summary."""
    lines = []
    for r in results:
        status = "OK" if r.ok else "FAILED"
        lines.append(
            f"{r.name}: {status} (exit {r.returncode}, {len(r.severe)} severe, "
            f"{len(r.fatal)} fatal, {len(r.warnings)} warnings, "
            f"{'completed' if r.completed else 'did not complete'})"
        )
        for label, msgs in (("SEVERE", r.severe), ("FATAL", r.fatal), ("warning", r.warnings)):
            for m in msgs[: limit if label == "warning" else None]:
                lines.append(f"  {label}: {m}")
        if len(r.warnings) > limit:
            lines.append(
                f"  ... {len(r.warnings) - limit} more warnings in {r.out_dir}/eplusout.err"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run EnergyPlus on a generated EPW and DDY.")
    ap.add_argument("epw", type=Path)
    ap.add_argument("ddy", type=Path)
    ap.add_argument("--work-dir", type=Path, help="keep the run folders here (default: temporary)")
    args = ap.parse_args(argv)
    eplus_dir = os.environ.get(ENV_VAR)
    if not eplus_dir:
        print(f"error: set {ENV_VAR} to an EnergyPlus 26.2 install folder", file=sys.stderr)
        return 2
    for p in (args.epw, args.ddy):
        if not p.is_file():
            print(f"error: no such file: {p}", file=sys.stderr)
            return 2
    try:
        energyplus_exe(eplus_dir)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(version_line(eplus_dir))
    if args.work_dir:
        results = run_check(args.epw, args.ddy, eplus_dir, args.work_dir)
    else:
        with tempfile.TemporaryDirectory(prefix="eplus_check_") as tmp:
            results = run_check(args.epw, args.ddy, eplus_dir, tmp)
            print(summary(results))
            return 0 if all(r.ok for r in results) else 1
    print(summary(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
