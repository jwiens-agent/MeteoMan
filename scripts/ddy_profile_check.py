"""AC11 harness: EnergyPlus design-day references for the DDY profile engine (PLAN §17, T36).

Capture part (this task)::

    ENERGYPLUS_DIR=/path/to/EnergyPlus-26.2.0-... \\
        uv run python scripts/ddy_profile_check.py --capture-refs <out-dir>

For each AC11 case file (``tests/fixtures/ddy/ac11/*.ddy``) and each timestep setting (1 and 4
per hour) the script builds a working copy of ``tests/eplus/minimal.idf``, appends the DDY, runs
``energyplus -D`` (design days only) and reads the hourly results of the design-day environments
from ``eplusout.sql`` with the standard library ``sqlite3``. It writes one reference CSV per case
file and timestep setting plus ``manifest.json`` (EnergyPlus version and the sha256 of each input
DDY). The committed references live in ``tests/fixtures/ddy/eplus_reference/``.

Developers cannot run EnergyPlus (x86-64 only, risk R-V2): CI runs this through
``tests/eplus/test_ddy_profiles_eplus.py`` and uploads the fresh files on failure.

The deviation check of one DDY against the profile engine (``<file.ddy>`` argument, exit codes
0/1/2) arrives with T37; until then a file argument exits with status 2.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

_HERE = Path(__file__).resolve().parent
ROOT = _HERE.parent


def _load_eplus_check():
    """Reuse ``eplus_check`` (``energyplus_exe``, ``run_energyplus``, ``parse_err``)."""
    existing = sys.modules.get("eplus_check")
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location("eplus_check", _HERE / "eplus_check.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["eplus_check"] = mod
    spec.loader.exec_module(mod)
    return mod


chk = _load_eplus_check()

CASE_DIR = ROOT / "tests" / "fixtures" / "ddy" / "ac11"
REFERENCE_DIR = ROOT / "tests" / "fixtures" / "ddy" / "eplus_reference"
MANIFEST_NAME = "manifest.json"
REF_OUT_ENV = "METEOMAN_EPLUS_REF_OUT"
#: Timestep settings (per hour) that are captured: 1 is the profile basis (V-D4); 4 is the
#: minimal model's own setting, captured for the informational run.
TIMESTEPS = (1, 4)
CASE_FILES = ("north.ddy", "south.ddy")

#: Short key -> EnergyPlus output variable (PLAN §17.2) and its unit.
VARIABLES: dict[str, tuple[str, str]] = {
    "dry_bulb": ("Site Outdoor Air Drybulb Temperature", "C"),
    "humidity_ratio": ("Site Outdoor Air Humidity Ratio", "kgWater/kgDryAir"),
    "wet_bulb": ("Site Outdoor Air Wetbulb Temperature", "C"),
    "dew_point": ("Site Outdoor Air Dewpoint Temperature", "C"),
    "pressure": ("Site Outdoor Air Barometric Pressure", "Pa"),
    "dni": ("Site Direct Solar Radiation Rate per Area", "W/m2"),
    "dhi": ("Site Diffuse Solar Radiation Rate per Area", "W/m2"),
    "altitude": ("Site Solar Altitude Angle", "deg"),
}
CSV_COLUMNS = ("environment", "hour", *VARIABLES)


class CaptureError(RuntimeError):
    """A run did not produce usable references."""


@dataclass
class CaseCapture:
    """One run: the EnergyPlus result plus ``days[name_lower][key] -> 24 hourly values``."""

    ddy: Path
    timestep: int
    result: object
    days: dict[str, dict[str, list[float]]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)  # lowercase -> name as EnergyPlus wrote it
    rdd_variables: list[str] = field(default_factory=list)

    @property
    def reference_name(self) -> str:
        return reference_name(self.ddy, self.timestep)


def reference_name(ddy: Path, timestep: int) -> str:
    return f"{Path(ddy).stem}_ts{timestep}.csv"


def case_files() -> list[Path]:
    return [CASE_DIR / n for n in CASE_FILES]


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def design_day_names(ddy_text: str) -> list[str]:
    """Names of the ``SizingPeriod:DesignDay`` objects of a DDY, in file order."""
    names = []
    for m in re.finditer(r"SizingPeriod:DesignDay\s*,\s*([^,;!\n]+)", ddy_text, re.I):
        names.append(m.group(1).strip())
    return names


def build_model(timestep: int | None = 1) -> str:
    """Working copy of the minimal model (PLAN §17.1); ``None`` keeps its own ``Timestep, 4``."""
    text = chk.MODEL.read_text(encoding="utf-8")
    if timestep is not None:
        text, n = re.subn(r"^Timestep,\s*4\s*;", f"Timestep, {timestep};", text, flags=re.M)
        if n != 1:
            raise CaptureError("minimal.idf has no 'Timestep, 4;' line to replace")
    extra = ["", "! ---- added by ddy_profile_check ----", "Output:SQLite, Simple;"]
    extra.append("Output:VariableDictionary, Regular;")
    for name, _unit in VARIABLES.values():
        # minimal.idf already asks for the dry bulb; do not request a variable twice.
        if re.search(rf"Output:Variable,\s*Environment,\s*{re.escape(name)}\s*,", text, re.I):
            continue
        extra.append(f"Output:Variable, Environment, {name}, Hourly;")
    return text + "\n".join(extra) + "\n"


def read_rdd_variables(rdd: Path) -> list[str]:
    """Variable names listed in ``eplusout.rdd`` (``Output:Variable,*,<name> [units],...``)."""
    if not rdd.is_file():
        return []
    names = []
    for line in rdd.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*(?:Zone|HVAC),\s*\w+,\s*(.+?)\s*\[[^\]]*\]\s*$", line)
        if m:
            names.append(m.group(1).strip())
    return names


def missing_variables(rdd_names: list[str]) -> list[str]:
    """Variables of §17.2 that ``eplusout.rdd`` does not list (compared without case)."""
    have = {n.lower() for n in rdd_names}
    return [name for name, _ in VARIABLES.values() if name.lower() not in have]


def read_sql(sql_path: Path) -> tuple[dict[str, dict[str, list[float]]], dict[str, str]]:
    """Hourly values of every environment that has results.

    Returns ``(days, names)``: ``days[env_name_lower][key]`` is the list of hourly values in time
    order; ``names`` maps the lowercase name to the name as written by EnergyPlus.
    """
    by_name = {name.lower(): key for key, (name, _u) in VARIABLES.items()}
    con = sqlite3.connect(f"file:{sql_path}?mode=ro", uri=True)
    try:
        dd = {}
        for idx, name, freq in con.execute(
            "SELECT ReportDataDictionaryIndex, Name, ReportingFrequency "
            "FROM ReportDataDictionary WHERE KeyValue = 'Environment'"
        ):
            if str(freq).lower() == "hourly" and name.lower() in by_name:
                dd[idx] = by_name[name.lower()]
        envs = {
            i: n
            for i, n in con.execute(
                "SELECT EnvironmentPeriodIndex, EnvironmentName FROM EnvironmentPeriods"
            )
        }
        rows = con.execute(
            "SELECT t.EnvironmentPeriodIndex, r.ReportDataDictionaryIndex, r.Value "
            "FROM ReportData r JOIN Time t ON t.TimeIndex = r.TimeIndex "
            "WHERE COALESCE(t.WarmupFlag, 0) = 0 "
            "ORDER BY t.EnvironmentPeriodIndex, r.ReportDataDictionaryIndex, t.TimeIndex"
        ).fetchall()
    finally:
        con.close()
    days: dict[str, dict[str, list[float]]] = {}
    names: dict[str, str] = {}
    for env_idx, dd_idx, value in rows:
        if dd_idx not in dd or env_idx not in envs:
            continue
        name = envs[env_idx]
        low = name.lower()
        names[low] = name
        days.setdefault(low, {}).setdefault(dd[dd_idx], []).append(float(value))
    return days, names


def run_case(
    eplus_dir: str | os.PathLike[str], ddy: Path, work_dir: Path, timestep: int | None
) -> CaseCapture:
    """Run one DDY at one timestep setting (``None``: the minimal model's own setting)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    idf = work_dir / f"{Path(ddy).stem}_ts{timestep or 'model'}.idf"
    ddy_text = Path(ddy).read_text(encoding="utf-8", errors="replace")
    idf.write_text(
        build_model(timestep) + "\n! ---- appended DDY ----\n" + ddy_text + "\n", encoding="utf-8"
    )
    result = chk.run_energyplus(
        eplus_dir, idf, work_dir / "out", f"{Path(ddy).name} ts={timestep}", design_days_only=True
    )
    cap = CaseCapture(Path(ddy), timestep or 0, result)
    cap.rdd_variables = read_rdd_variables(result.out_dir / "eplusout.rdd")
    sql = result.out_dir / "eplusout.sql"
    if sql.is_file():
        cap.days, cap.names = read_sql(sql)
    return cap


def check_capture(cap: CaseCapture) -> list[str]:
    """Problems of one capture (empty when it is usable as a reference)."""
    problems = []
    r = cap.result
    if r.severe or r.fatal or not r.completed or r.returncode != 0:
        problems.append(chk.summary([r]))
    missing = missing_variables(cap.rdd_variables) if cap.rdd_variables else []
    if missing:
        problems.append(f"{cap.ddy.name}: not listed in eplusout.rdd: {missing}")
    names = design_day_names(cap.ddy.read_text(encoding="utf-8", errors="replace"))
    for name in names:
        day = cap.days.get(name.lower())
        if day is None:
            problems.append(
                f"{cap.ddy.name}: no environment named {name!r}; found {sorted(cap.names.values())}"
            )
            continue
        for key, (var, _u) in VARIABLES.items():
            n = len(day.get(key, []))
            if n != 24:
                problems.append(f"{cap.ddy.name} / {name}: {var} has {n} hourly values, not 24")
    return problems


INTEGRITY_TOLERANCE = 1e-9  # absolute, in the unit of each variable


def _fmt(x: float) -> str:
    return repr(float(x))


def reference_rows(cap: CaseCapture) -> list[list[str]]:
    """CSV rows in file order of the DDY's days: environment, hour 1..24, the variables."""
    rows = []
    for name in design_day_names(cap.ddy.read_text(encoding="utf-8", errors="replace")):
        day = cap.days[name.lower()]
        for h in range(24):
            rows.append([name, str(h + 1), *[_fmt(day[k][h]) for k in VARIABLES]])
    return rows


def write_reference_csv(cap: CaseCapture, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(CSV_COLUMNS)
        w.writerows(reference_rows(cap))


def read_reference_csv(path: Path) -> dict[str, dict[str, list[float]]]:
    """``{environment name lowercase: {key: 24 values}}`` from a reference CSV.

    Values are read by their declared ``hour`` column. Each environment must be one contiguous
    block of rows whose hour labels are exactly 1..24 in order; otherwise ``ValueError`` names
    the file, the environment and the row.
    """
    out: dict[str, dict[str, list[float]]] = {}
    closed: set[str] = set()
    current: str | None = None
    with Path(path).open(newline="", encoding="utf-8") as fh:
        for rownum, row in enumerate(csv.DictReader(fh), start=2):
            env = row["environment"].lower()
            where = f"{Path(path).name}, environment {row['environment']!r}, row {rownum}"
            if env != current:
                if current is not None:
                    closed.add(current)
                if env in closed:
                    raise ValueError(f"{where}: rows of this environment are not contiguous")
                current = env
            day = out.setdefault(env, {k: [] for k in VARIABLES})
            expected = len(day["dry_bulb"]) + 1
            if expected > 24 or row["hour"].strip() != str(expected):
                raise ValueError(
                    f"{where}: hour label {row['hour']!r}, expected {expected} "
                    "(hours must be 1..24 in order)"
                )
            for k in VARIABLES:
                day[k].append(float(row[k]))
    for env, day in out.items():
        if len(day["dry_bulb"]) != 24:
            raise ValueError(
                f"{Path(path).name}, environment {env!r}: {len(day['dry_bulb'])} rows, expected 24"
            )
    return out


def compare_days(
    committed: dict[str, dict[str, list[float]]],
    fresh: dict[str, dict[str, list[float]]],
    label: str,
    tolerance: float = INTEGRITY_TOLERANCE,
) -> list[str]:
    """Problems where ``committed`` differs from ``fresh`` by more than ``tolerance`` (absolute)."""
    problems = []
    if sorted(committed) != sorted(fresh):
        problems.append(f"{label}: days differ: {sorted(committed)} != {sorted(fresh)}")
    for env in sorted(set(committed) & set(fresh)):
        for key in VARIABLES:
            ref, now = committed[env].get(key, []), fresh[env].get(key, [])
            if len(ref) != 24 or len(now) != 24:
                problems.append(
                    f"{label} / {env} / {key}: {len(ref)} and {len(now)} values, not 24"
                )
                continue
            for h, (a, b) in enumerate(zip(ref, now, strict=True), start=1):
                if not abs(a - b) <= tolerance:
                    problems.append(
                        f"{label} / {env} / {key} hour {h}: committed {a!r}, fresh {b!r}, "
                        f"difference {abs(a - b):.3g} > {tolerance:g}"
                    )
    return problems


def build_manifest(version: str, ddys: list[Path], references: list[str]) -> dict:
    return {
        "energyplus_version": version,
        "inputs": {Path(p).name: sha256_of(p) for p in ddys},
        "references": sorted(references),
    }


def write_manifest(manifest: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def capture_all(
    eplus_dir: str | os.PathLike[str],
    work_dir: Path,
    out_dir: Path | None = None,
    ddys: list[Path] | None = None,
) -> list[CaseCapture]:
    """Run every case file at every timestep; write references and manifest when ``out_dir``."""
    ddys = ddys if ddys is not None else case_files()
    caps = []
    for ddy in ddys:
        for ts in TIMESTEPS:
            caps.append(run_case(eplus_dir, ddy, work_dir / f"{Path(ddy).stem}_ts{ts}", ts))
    if out_dir is not None:
        good = [c for c in caps if not check_capture(c)]
        for c in good:
            write_reference_csv(c, out_dir / c.reference_name)
        if len(good) == len(caps):
            write_manifest(
                build_manifest(chk.version_line(eplus_dir), ddys, [c.reference_name for c in caps]),
                out_dir / MANIFEST_NAME,
            )
    return caps


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AC11 harness: EnergyPlus references for DDY days.")
    ap.add_argument("ddy", nargs="?", type=Path, help="deviation check of one DDY (T37)")
    ap.add_argument("--capture-refs", type=Path, metavar="DIR", help="write fresh references here")
    args = ap.parse_args(argv)
    eplus_dir = os.environ.get(chk.ENV_VAR)
    if not eplus_dir:
        print(f"error: set {chk.ENV_VAR} to an EnergyPlus 26.2 install folder", file=sys.stderr)
        return 2
    try:
        chk.energyplus_exe(eplus_dir)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.ddy is not None:
        print("error: the deviation check needs the profile engine (T37)", file=sys.stderr)
        return 2
    if args.capture_refs is None:
        ap.print_usage(sys.stderr)
        return 2
    print(chk.version_line(eplus_dir))
    with tempfile.TemporaryDirectory(prefix="ddy_profile_") as tmp:
        caps = capture_all(eplus_dir, Path(tmp), args.capture_refs)
    bad = False
    for c in caps:
        problems = check_capture(c)
        print(f"{c.reference_name}: {'OK' if not problems else 'FAILED'}")
        for p in problems:
            bad = True
            print(f"  {p}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
