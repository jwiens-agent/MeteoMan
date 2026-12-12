# ruff: noqa: E501
"""Reference-station validation (PLAN T33; SPEC AC1, AC2, AC5, AC7 on real data).

    uv run python scripts/validate_reference.py run     --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"
    uv run python scripts/validate_reference.py check   --out ...        # AC1, AC2, AC7, AC5 CSV, EnergyPlus
    uv run python scripts/validate_reference.py doc     --out ...        # rewrite docs/VALIDATION.md
    uv run python scripts/validate_reference.py all     --out ...        # the three stages in turn

Stages
------
``run``    real AMY (one year), TMY (2008-2022) and DDY (2008-2022) for each station through the
           product runners; one station at a time, one product at a time. Resumable: a product
           that has a ``DONE.json`` with the same request is skipped, and the raw-data cache
           (``<external>/cache``, per source, the normal cache rules) serves every source year that
           was already downloaded. Needs the network and ``CDSAPI_KEY``.
``check``  offline (cache hits only): AC1 on the AMY file, AC2 against the TMYx files in
           ``<external>/comparison``, AC7 on the AMY file, the AC5 CSV, ``eplus_check.py`` on every
           EPW and DDY. Writes ``results.json`` into the run folder.
``doc``    rewrites the generated part of ``docs/VALIDATION.md`` from ``results.json`` (numbers
           only; no third-party data).

Everything the script writes goes to the external drive. The CDS key is read from the environment
by the ERA5 adapter and never written anywhere; messages are scrubbed of it anyway.
"""

from __future__ import annotations

import argparse
import calendar
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXTERNAL = "/Volumes/Samsung USB/hermes/data/MeteoMan"
DOC_BEGIN = "<!-- BEGIN GENERATED (scripts/validate_reference.py doc) -->"
DOC_END = "<!-- END GENERATED -->"

AMY_YEAR = 2022
TMY_YEARS = (2008, 2022)
DDY_YEARS = (2008, 2022)
MIN_YEARS_FOR_TMYX = 1
_B = "https://climate.onebuilding.org/WMO_Region"
TMYX_PERIOD = "2011-2025"

#: The three reference stations (Q4). ``tmyx`` is the file stem of the independent TMY (Q3).
STATIONS: dict[str, dict[str, Any]] = {
    "chicago": {
        "label": "Chicago O'Hare",
        "ghcnh_id": "USW00094846",
        "climate": "US, humid continental",
        "tmyx": f"USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.{TMYX_PERIOD}",
        "tmyx_url": f"{_B}_4_North_and_Central_America/USA_United_States_of_America/IL_Illinois/"
        f"USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.{TMYX_PERIOD}.zip",
    },
    "frankfurt": {
        "label": "Frankfurt Main",
        "ghcnh_id": "GMI0000EDDF",
        "climate": "Europe, temperate oceanic",
        "tmyx": f"DEU_HE_Frankfurt.AP.106370_TMYx.{TMYX_PERIOD}",
        "tmyx_url": f"{_B}_6_Europe/DEU_Germany/HE_Hessen/"
        f"DEU_HE_Frankfurt.AP.106370_TMYx.{TMYX_PERIOD}.zip",
    },
    "singapore": {
        "label": "Singapore Changi",
        "ghcnh_id": "SNI0000WSSS",
        "climate": "tropical, equatorial",
        "tmyx": f"SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.{TMYX_PERIOD}",
        "tmyx_url": f"{_B}_5_Southwest_Pacific/SGP_Singapore/"
        f"SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.{TMYX_PERIOD}.zip",
    },
}
ORDER = ("chicago", "frankfurt", "singapore")

#: AC2 tolerances (PLAN T33). Never widened.
TOL = {
    "db_month": 1.5,
    "db_mean": 0.8,
    "dp_month": 2.0,
    "dp_mean": 1.0,
    "ghi_month_rel": 0.15,
    "ghi_month_min_kwh": 20.0,
    "ghi_month_abs_kwh": 3.0,
    "ghi_annual_rel": 0.08,
}
#: AC7 (PLAN T33).
AC7_CLEAR = 0.65
AC7_SHARE = 0.90
AC7_BOUNDARY_MIN = 10.0

# EPW precision of the written values (half a unit of the last digit, plus float slack)
_EPW_STEP = {
    "dry_bulb_c": 0.1,
    "dew_point_c": 0.1,
    "station_pressure_pa": 1.0,
    "wind_speed_ms": 0.1,
}
CORE_COLS = (
    "dry_bulb_c",
    "dew_point_c",
    "rel_humidity_pct",
    "station_pressure_pa",
    "wind_speed_ms",
    "wind_dir_deg",
    "ghi_wh_m2",
    "dni_wh_m2",
    "dhi_wh_m2",
    "horiz_ir_wh_m2",
)


class Blocked(Exception):
    """A condition that needs the owner or a retry (drive missing, CDS rejects the key...)."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


# --- helpers ---------------------------------------------------------------------------------


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def scrub(text: str) -> str:
    """Remove the CDS key (and anything key-shaped after 'key') from a message."""
    key = os.environ.get("CDSAPI_KEY", "")
    if key:
        text = text.replace(key, "<key>")
        for part in re.split(r"[:\s]", key):
            if len(part) >= 8:
                text = text.replace(part, "<key>")
    return text


def external_dir() -> Path:
    path = Path(os.environ.get("METEOMAN_EXTERNAL_DIR") or DEFAULT_EXTERNAL)
    if not path.is_dir():
        raise Blocked("needs_input", f"the external folder {path} is missing (drive unplugged?)")
    return path


def load_env_file() -> None:
    """Read ``.env`` (repo root or cwd) for variables not already set. Never prints values."""
    for base in (Path.cwd(), ROOT):
        path = base / ".env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
                if m and m.group(1) not in os.environ:
                    os.environ[m.group(1)] = m.group(2).strip("'\"")
            return


def write_json(path: Path, obj: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def request_for(key: str, product: str) -> dict[str, Any]:
    loc = {"station_id": STATIONS[key]["ghcnh_id"]}
    if product == "amy":
        return {
            "product": "amy",
            "location": loc,
            "period": {"start": f"{AMY_YEAR}-01-01", "end": f"{AMY_YEAR}-12-31"},
        }
    years = TMY_YEARS if product == "tmy" else DDY_YEARS
    return {
        "product": product,
        "location": loc,
        "period": {"start_year": years[0], "end_year": years[1]},
    }


def req_digest(req: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()[:16]


def find_file(folder: Path, pattern: str) -> Path:
    hits = sorted(p for p in folder.glob(pattern) if not p.name.startswith("."))
    if not hits:
        raise FileNotFoundError(f"no {pattern} in {folder}")
    return hits[0]


# --- stage run -------------------------------------------------------------------------------


def make_settings(ext: Path):
    from meteoman.core.config import Settings

    env = dict(os.environ)
    env["METEOMAN_DATA_DIR"] = str(ext)
    env.pop("METEOMAN_FAKE_SOURCES", None)
    settings = Settings.from_env(env)
    settings.ensure_dirs()
    return settings


def _run_product(key: str, product: str, out: Path, settings, registry) -> dict[str, Any]:
    from meteoman.products import run_amy, run_ddy
    from meteoman.products.tmy import run_tmy

    fn: Callable[..., Any] = {"amy": run_amy, "tmy": run_tmy, "ddy": run_ddy}[product]
    req = request_for(key, product)
    sub = out / key / product
    marker = sub / "DONE.json"
    if marker.is_file():
        try:
            done = json.loads(marker.read_text(encoding="utf-8"))
        except ValueError:
            done = {}
        if done.get("request_digest") == req_digest(req):
            log(f"{key}/{product}: done earlier, skipped")
            return done
    sub.mkdir(parents=True, exist_ok=True)
    last = {"stage": ""}

    def progress(stage: str, fraction: float) -> None:
        if stage != last["stage"]:
            last["stage"] = stage
            log(f"{key}/{product}: {stage} {fraction:.0%}")

    t0 = time.time()
    log(f"{key}/{product}: start")
    result = fn(req, registry, settings, progress, out_dir=sub, job_id=f"{key}-{product}")
    report = json.loads(Path(result.report_json).read_text(encoding="utf-8"))
    done = {
        "request": req,
        "request_digest": req_digest(req),
        "files": [p.name for p in result.files],
        "mode": report.get("mode"),
        "warnings": [w.get("code") for w in result.warnings],
        "seconds": round(time.time() - t0, 1),
        "finished_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
    write_json(marker, done)
    log(f"{key}/{product}: finished in {done['seconds']} s, mode={done['mode']}")
    return done


def stage_run(out: Path, stations: list[str]) -> None:
    from meteoman.core.errors import MeteoManError
    from meteoman.sources.registry import SourceRegistry

    ext = external_dir()
    load_env_file()
    if not os.environ.get("CDSAPI_KEY"):
        raise Blocked("capability", "CDSAPI_KEY is not set in the environment or .env")
    settings = make_settings(ext)
    registry = SourceRegistry.from_settings(settings)
    out.mkdir(parents=True, exist_ok=True)
    for key in stations:
        for product in ("amy", "tmy", "ddy"):
            try:
                _run_product(key, product, out, settings, registry)
            except MeteoManError as exc:
                msg = scrub(f"{type(exc).__name__}: {exc}")
                log(f"{key}/{product}: STOPPED: {msg}")
                kind = "transient" if "Unavailable" in type(exc).__name__ else "capability"
                raise Blocked(kind, f"{key}/{product}: {msg}") from None


# --- AC2 -------------------------------------------------------------------------------------


def monthly_means(epw: pd.DataFrame, col: str) -> np.ndarray:
    return epw.groupby("month")[col].mean().reindex(range(1, 13)).to_numpy(dtype=float)


def monthly_ghi_kwh(epw: pd.DataFrame) -> np.ndarray:
    return epw.groupby("month")["ghi_wh_m2"].sum().reindex(range(1, 13)).to_numpy(float) / 1000.0


def ac2_compare(mine: pd.DataFrame, ref: pd.DataFrame) -> dict[str, Any]:
    """AC2: MeteoMan TMY vs the independent TMY (both as EPW data frames). Delta = mine - ref."""
    res: dict[str, Any] = {"tolerances": dict(TOL)}
    out: dict[str, Any] = {}
    for name, col, tm, ta in (
        ("db", "dry_bulb_c", TOL["db_month"], TOL["db_mean"]),
        ("dp", "dew_point_c", TOL["dp_month"], TOL["dp_mean"]),
    ):
        a, b = monthly_means(mine, col), monthly_means(ref, col)
        d = a - b
        out[name] = {
            "mine": a.round(3).tolist(),
            "ref": b.round(3).tolist(),
            "delta": d.round(3).tolist(),
            "max_abs": float(np.nanmax(np.abs(d))),
            "mean_abs": float(np.nanmean(np.abs(d))),
            "month_ok": [bool(abs(x) <= tm) for x in d],
            "pass_months": bool(np.all(np.abs(d) <= tm)),
            "pass_mean": bool(np.nanmean(np.abs(d)) <= ta),
        }
        out[name]["pass"] = out[name]["pass_months"] and out[name]["pass_mean"]
    a, b = monthly_ghi_kwh(mine), monthly_ghi_kwh(ref)
    d = a - b
    rel = d / np.where(b != 0, b, np.nan)
    month_ok, basis = [], []
    for i in range(12):
        if b[i] >= TOL["ghi_month_min_kwh"]:
            basis.append("rel")
            month_ok.append(bool(abs(rel[i]) <= TOL["ghi_month_rel"]))
        else:
            basis.append("abs")
            month_ok.append(bool(abs(d[i]) <= TOL["ghi_month_abs_kwh"]))
    ann_rel = float((a.sum() - b.sum()) / b.sum())
    out["ghi"] = {
        "mine_kwh": a.round(2).tolist(),
        "ref_kwh": b.round(2).tolist(),
        "delta_kwh": d.round(2).tolist(),
        "delta_rel": np.round(rel, 4).tolist(),
        "basis": basis,
        "month_ok": month_ok,
        "annual_mine_kwh": round(float(a.sum()), 1),
        "annual_ref_kwh": round(float(b.sum()), 1),
        "annual_rel": round(ann_rel, 4),
        "pass_months": bool(all(month_ok)),
        "pass_annual": bool(abs(ann_rel) <= TOL["ghi_annual_rel"]),
    }
    out["ghi"]["pass"] = out["ghi"]["pass_months"] and out["ghi"]["pass_annual"]
    res.update(out)
    res["pass"] = bool(out["db"]["pass"] and out["dp"]["pass"] and out["ghi"]["pass"])
    return res


# --- AC7 -------------------------------------------------------------------------------------


def ac7_check(
    epw: pd.DataFrame, lon: float, tz: float, clear_level: float = AC7_CLEAR
) -> dict[str, Any]:
    """AC7 on an EPW year: clear days peak in the hour containing solar noon (LST).

    ``offsets`` is a diagnostic histogram of (first peak hour - noon hour) over the tested days."""
    from meteoman.solar.position import solar_noon_lst_hour

    df = epw.copy()
    df["date"] = pd.to_datetime(dict(year=df["year"], month=df["month"], day=df["day"]))
    days = []
    for date, g in df.groupby("date"):
        if len(g) != 24:
            continue
        ghi = g["ghi_wh_m2"].to_numpy(float)
        etr = g["etr_horiz_wh_m2"].to_numpy(float)
        if not np.isfinite(ghi).all() or etr.sum() <= 0:
            continue
        days.append((date, ghi, float(etr.sum())))
    n_all = len(days)
    clear = [(d, g, e) for d, g, e in days if g.sum() >= clear_level * e]
    doy = np.array([d.day_of_year for d, _, _ in clear])
    noon = solar_noon_lst_hour(doy, lon, tz) if len(clear) else np.array([])
    frac = noon - np.floor(noon)
    near = (frac < AC7_BOUNDARY_MIN / 60.0) | (frac > 1 - AC7_BOUNDARY_MIN / 60.0)
    hit = strict = n = 0
    misses = []
    offsets: dict[int, int] = {}
    for (d, g, _), nn, skip in zip(clear, noon, near, strict=True):
        if skip:
            continue
        n += 1
        noon_hour = int(math.floor(nn)) + 1  # EPW hour h covers [h-1, h)
        off = int(np.argmax(g)) + 1 - noon_hour
        offsets[off] = offsets.get(off, 0) + 1
        peak_hours = {int(i) + 1 for i in np.flatnonzero(g == g.max())}
        if noon_hour in peak_hours:
            hit += 1
        if int(np.argmax(g)) + 1 == noon_hour:
            strict += 1
        else:
            misses.append((d.strftime("%m-%d"), int(np.argmax(g)) + 1, noon_hour))
    share = hit / n if n else float("nan")
    return {
        "days_total": n_all,
        "clear_days": len(clear),
        "excluded_near_boundary": int(near.sum()) if len(clear) else 0,
        "days_tested": n,
        "peak_in_noon_hour": hit,
        "share": round(share, 4),
        "share_strict_first_peak": round(strict / n, 4) if n else float("nan"),
        "threshold": AC7_SHARE,
        "pass": bool(n > 0 and share >= AC7_SHARE),
        "offsets": {str(k): v for k, v in sorted(offsets.items())},
        "sample_misses": misses[:10],
    }


def ac2_diagnose(
    key: str, mode: str, tmy: pd.DataFrame, ref: pd.DataFrame, ac2: Mapping[str, Any], registry
) -> dict[str, Any]:
    """For each month outside a DB/dew-point tolerance: the year the TMY took it from and how that
    year sits among all years of the history (cache hits only; no new downloads)."""
    from meteoman import timegrid
    from meteoman.pipeline.history import build_history
    from meteoman.products import common

    bad = sorted(
        {i + 1 for i, ok in enumerate(ac2["db"]["month_ok"]) if not ok}
        | {i + 1 for i, ok in enumerate(ac2["dp"]["month_ok"]) if not ok}
    )
    if not bad:
        return {"months": {}}
    years = range(TMY_YEARS[0], TMY_YEARS[1] + 1)
    site, _ = common.resolve_site(request_for(key, "tmy"), registry, list(years))
    hist = build_history(site, years, mode, registry, common.processing_options({}), None)
    lst = timegrid.to_lst(hist.data.values.index, site.tz_offset_h)
    frame = pd.DataFrame(
        {
            "y": lst.year,
            "m": lst.month,
            "db": hist.data.values["dry_bulb_c"].to_numpy(float),
            "dp": hist.data.values["dew_point_c"].to_numpy(float),
        }
    )
    per = frame.groupby(["m", "y"])[["db", "dp"]].mean()
    out: dict[str, Any] = {}
    for month in bad:
        src = int(tmy.loc[tmy["month"] == month, "year"].iloc[0])
        s = per.xs(month, level="m")
        t = tmy[tmy["month"] == month]
        r = ref[ref["month"] == month]
        out[str(month)] = {
            "source_year": src,
            "tmy_db": round(float(t["dry_bulb_c"].mean()), 2),
            "source_year_db": round(float(s.loc[src, "db"]), 2),
            "mean_db_all_years": round(float(s["db"].mean()), 2),
            "min_db_year": round(float(s["db"].min()), 2),
            "max_db_year": round(float(s["db"].max()), 2),
            "std_db_year": round(float(s["db"].std()), 2),
            "tmyx_db": round(float(r["dry_bulb_c"].mean()), 2),
            "tmy_dp": round(float(t["dew_point_c"].mean()), 2),
            "mean_dp_all_years": round(float(s["dp"].mean()), 2),
            "tmyx_dp": round(float(r["dew_point_c"].mean()), 2),
        }
    return {"months": out}


# --- AC1 -------------------------------------------------------------------------------------


def epw_rows_expected(year: int) -> int:
    return 8784 if calendar.isleap(year) else 8760


def ac1_basic(path: Path, year: int) -> tuple[dict[str, Any], pd.DataFrame]:
    """Parse, row count, no missing core fields."""
    from meteoman.epw.reader import read_epw_file

    epw = read_epw_file(path)
    data = epw.data
    missing = {c: int(data[c].isna().sum()) for c in CORE_COLS}
    rows = len(data)
    res = {
        "file": path.name,
        "parsed": True,
        "rows": rows,
        "rows_expected": epw_rows_expected(year),
        "rows_ok": rows == epw_rows_expected(year),
        "missing_core": missing,
        "core_complete": all(n == 0 for n in missing.values()),
        "location": {
            "lat": epw.header.location.latitude,
            "lon": epw.header.location.longitude,
            "tz": epw.header.location.time_zone,
            "elevation": epw.header.location.elevation,
        },
        "comments": epw.header.comments_1 + " " + epw.header.comments_2,
    }
    return res, data


def ac1_equality(
    key: str, amy_epw: pd.DataFrame, year: int, registry, csv_path: Path
) -> dict[str, Any]:
    """Station mode only: the EPW equals the independently regularised observations wherever the
    history kept the observation (flag OBSERVED). Writes every compared hour to ``csv_path``."""
    from meteoman import timegrid
    from meteoman.pipeline.history import build_history
    from meteoman.preprocess.regularise import regularise
    from meteoman.products import common
    from meteoman.sources import ghcnh as ghcnh_mod
    from meteoman.stations.restrictions import remove_restricted

    request = request_for(key, "amy")
    site, _ = common.resolve_site(request, registry, [year])
    years = range(year, year + 1)
    # the independent path: raw GHCNh reports -> regularise onto the LST grid
    adapter = registry.station
    grid = timegrid.lst_grid(f"{year}-01-01", f"{year}-12-31", site.tz_offset_h)
    wanted = timegrid.utc_years_needed(years, site.tz_offset_h, keyed_by="valid_time", margin_h=0.5)
    frames = [adapter.fetch_year(site, y, adapter.variables).frame for y in wanted]
    reports = pd.concat(frames, ignore_index=True)
    code_cols = [c for c in reports.columns if c.endswith(ghcnh_mod.SOURCE_CODE_SUFFIX)]
    reports = remove_restricted(reports, site.station_id).drop(columns=code_cols)
    reg = regularise(reports, grid, source=adapter.name)
    # what the pipeline kept
    hist = build_history(
        site,
        years,
        "station",
        registry,
        common.processing_options({}),
        None,
        period=(dt.date(year, 1, 1), dt.date(year, 12, 31)),
    )
    if len(grid) != len(amy_epw):
        raise RuntimeError(f"grid has {len(grid)} hours, the EPW {len(amy_epw)} rows")
    rows = []
    summary: dict[str, Any] = {}
    for col, step in _EPW_STEP.items():
        r_val = reg.data.values[col].to_numpy(float)
        r_obs = reg.data.flags[col].to_numpy() == 0
        h_obs = hist.data.flags[col].to_numpy() == 0
        e_val = amy_epw[col].to_numpy(float)
        have = r_obs & np.isfinite(r_val)
        compared = have & h_obs
        diff = np.abs(e_val - r_val)
        bad = compared & ~(diff <= step / 2 + 1e-6)
        summary[col] = {
            "regularised_observed_hours": int(have.sum()),
            "kept_observed_hours": int(compared.sum()),
            "dropped_by_qc_or_other": int((have & ~h_obs).sum()),
            "mismatches": int(bad.sum()),
            "max_abs_diff": float(np.nanmax(diff[compared])) if compared.any() else None,
            "tolerance": step / 2,
        }
        for i in np.flatnonzero(compared):
            rows.append(
                (
                    col,
                    grid[i].strftime("%Y-%m-%dT%H:%MZ"),
                    int(amy_epw["month"].iloc[i]),
                    int(amy_epw["day"].iloc[i]),
                    int(amy_epw["hour"].iloc[i]),
                    float(r_val[i]),
                    float(e_val[i]),
                )
            )
    out = pd.DataFrame(
        rows, columns=["variable", "utc_interval_end", "month", "day", "hour", "regularised", "epw"]
    )
    with gzip.open(csv_path, "wt", encoding="utf-8") as fh:
        out.to_csv(fh, index=False)
    ok = all(s["mismatches"] == 0 for s in summary.values())
    anything = any(s["kept_observed_hours"] > 0 for s in summary.values())
    return {
        "applicable": True,
        "variables": summary,
        "hours_csv": csv_path.name,
        "pass": bool(ok and anything),
    }


# --- AC5 CSV ---------------------------------------------------------------------------------


def ac5_csv(ddy_dir: Path, dest: Path) -> dict[str, Any]:
    stats = find_file(ddy_dir, "*_design_stats.csv")
    df = pd.read_csv(stats)
    sel = df[
        (df["type"] == "cooling") & (df["metric"] == "DB") & (np.isclose(df["percentile"], 0.4))
    ]
    sel = sel.sort_values("month")
    out = pd.DataFrame(
        {
            "month": sel["month"],
            "cooling_db_0.4pct_c": sel["value"].round(2),
            "cooling_db_0.4pct_f": (sel["value"] * 9 / 5 + 32).round(1),
            "coincident_wb_c": sel["coincident_wb_c"].round(2),
            "n_years": sel["n_years"],
            "years": sel["years"],
        }
    )
    out.to_csv(dest, index=False)
    return {"file": dest.name, "months": int(len(out)), "source": stats.name}


# --- EnergyPlus ------------------------------------------------------------------------------


def eplus(epw: Path, ddy: Path) -> dict[str, Any]:
    if not os.environ.get("ENERGYPLUS_DIR"):
        return {"status": "not run: ENERGYPLUS_DIR is not set (no EnergyPlus in this sandbox)"}
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eplus_check.py"), str(epw), str(ddy)],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-12:])
    return {
        "status": "pass" if proc.returncode == 0 else "FAIL",
        "exit": proc.returncode,
        "tail": tail,
    }


# --- stage check -----------------------------------------------------------------------------


def git_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()
    except OSError:
        return "unknown"


def stage_check(out: Path, stations: list[str]) -> dict[str, Any]:
    from meteoman.epw.reader import read_epw_file
    from meteoman.sources.registry import SourceRegistry

    ext = external_dir()
    load_env_file()
    settings = make_settings(ext)
    registry = SourceRegistry.from_settings(settings)
    comparison = ext / "comparison"
    rpath = out / "results.json"
    results: dict[str, Any] = {"stations": {}}
    if rpath.is_file():
        results = json.loads(rpath.read_text(encoding="utf-8"))
    results.update(
        {
            "run_date": out.name,
            "meteoman_commit": git_head(),
            "amy_year": AMY_YEAR,
            "tmy_years": list(TMY_YEARS),
            "ddy_years": list(DDY_YEARS),
            "tmyx_period": TMYX_PERIOD,
            "tolerances": TOL,
        }
    )
    for key in stations:
        spec = STATIONS[key]
        res: dict[str, Any] = {"label": spec["label"], "ghcnh_id": spec["ghcnh_id"]}
        done = {}
        for p in ("amy", "tmy", "ddy"):
            m = out / key / p / "DONE.json"
            if not m.is_file():
                raise Blocked("needs_input", f"{key}/{p} has not been run (no {m})")
            done[p] = json.loads(m.read_text(encoding="utf-8"))
        res["mode"] = done["amy"]["mode"]
        res["modes"] = {p: done[p]["mode"] for p in done}
        res["warnings"] = {p: done[p]["warnings"] for p in done}
        amy_path = find_file(out / key / "amy", "MeteoMan_AMY_*.epw")
        tmy_path = find_file(out / key / "tmy", "MeteoMan_TMY_*.epw")
        ddy_path = find_file(out / key / "ddy", "MeteoMan_DDY_*.ddy")
        res["files"] = {"amy": amy_path.name, "tmy": tmy_path.name, "ddy": ddy_path.name}

        # AC1
        basic, amy = ac1_basic(amy_path, AMY_YEAR)
        comments = basic.pop("comments")
        basic["attribution"] = {
            name: (name.lower() in comments.lower())
            for name in (
                ("GHCNh", "ERA5", "POWER") if res["mode"] == "station" else ("ERA5", "POWER")
            )
        }
        if res["mode"] == "station":
            eq = ac1_equality(key, amy, AMY_YEAR, registry, out / key / "ac1_observed_hours.csv.gz")
        else:
            eq = {
                "applicable": False,
                "reason": "reanalysis mode: no station observations (non-US station, v1 "
                "licensing decision); AC1 equality does not apply",
                "pass": True,
            }
        basic["equality"] = eq
        basic["pass"] = bool(basic["rows_ok"] and basic["core_complete"] and eq["pass"])
        res["ac1"] = basic

        # AC2
        ref_path = comparison / f"{spec['tmyx']}.epw"
        if not ref_path.is_file():
            raise Blocked("needs_input", f"missing comparison file {ref_path}")
        tmy = read_epw_file(tmy_path).data
        ref = read_epw_file(ref_path, check_rows=False).data
        res["ac2"] = ac2_compare(tmy, ref)
        res["ac2"]["reference_file"] = ref_path.name
        res["ac2"]["reference_rows"] = int(len(ref))
        res["ac2"]["tmy_rows"] = int(len(tmy))
        if not res["ac2"]["pass"]:
            res["ac2"]["diagnosis"] = ac2_diagnose(key, res["mode"], tmy, ref, res["ac2"], registry)

        # AC7
        loc = basic["location"]
        res["ac7"] = ac7_check(amy, loc["lon"], loc["tz"])
        res["ac7"]["on_tmy_year"] = ac7_check(tmy, loc["lon"], loc["tz"])

        # AC5 (US station)
        if key == "chicago":
            res["ac5_csv"] = ac5_csv(
                out / key / "ddy", out / key / "chicago_monthly_cooling_db_0.4pct.csv"
            )

        # EnergyPlus on every generated EPW and DDY
        res["eplus"] = {
            "amy+ddy": eplus(amy_path, ddy_path),
            "tmy+ddy": eplus(tmy_path, ddy_path),
        }
        results["stations"][key] = res
        write_json(rpath, results)
        log(f"{key}: AC1 {res['ac1']['pass']}  AC2 {res['ac2']['pass']}  AC7 {res['ac7']['pass']}")
    return results


# --- stage doc -------------------------------------------------------------------------------

MONTHS = [calendar.month_abbr[m] for m in range(1, 13)]


def _pf(ok: bool) -> str:
    return "PASS" if ok else "**FAIL**"


def _pf7(a7: Mapping[str, Any]) -> str:
    if a7["days_tested"] == 0:
        return "**NOT EVALUABLE** (no clear days)"
    return _pf(a7["pass"])


def render_generated(results: Mapping[str, Any]) -> str:
    L: list[str] = []
    st = results["stations"]
    L.append(
        f"Run folder `validation/{results['run_date']}/` on the external drive; MeteoMan commit "
        f"`{results['meteoman_commit']}`. AMY year {results['amy_year']}; TMY and DDY from "
        f"{results['tmy_years'][0]}-{results['tmy_years'][1]}; independent TMY: TMYx "
        f"{results['tmyx_period']}."
    )
    L.append("")
    L.append("### Summary")
    L.append("")
    L.append(
        "| Station | Mode run | AC1 | AC2 (DB) | AC2 (dew point) | AC2 (GHI) | AC7 | EnergyPlus |"
    )
    L.append("|---|---|---|---|---|---|---|---|")
    for key in ORDER:
        if key not in st:
            continue
        s = st[key]
        ep = [v["status"] for v in s["eplus"].values()]
        eps = (
            "pass"
            if all(e == "pass" for e in ep)
            else ("not run" if all(e.startswith("not run") for e in ep) else "FAIL")
        )
        L.append(
            f"| {s['label']} | {s['mode']} | {_pf(s['ac1']['pass'])} | {_pf(s['ac2']['db']['pass'])} "
            f"| {_pf(s['ac2']['dp']['pass'])} | {_pf(s['ac2']['ghi']['pass'])} "
            f"| {_pf7(s['ac7'])} | {eps} |"
        )
    for key in ORDER:
        if key not in st:
            continue
        s = st[key]
        a1, a2, a7 = s["ac1"], s["ac2"], s["ac7"]
        L += [
            "",
            f"### {s['label']} ({s['ghcnh_id']}, {STATIONS[key]['climate']}), mode {s['mode']}",
            "",
        ]
        L.append(
            f"**AC1** {_pf(a1['pass'])}. AMY file parses; {a1['rows']} rows (expected "
            f"{a1['rows_expected']}); missing core values: "
            f"{sum(a1['missing_core'].values())}."
        )
        eq = a1["equality"]
        if eq["applicable"]:
            L.append("")
            L.append(
                "Equality with the regularised observations at observed hours (EPW value vs an "
                "independent regularisation of the raw reports):"
            )
            L.append("")
            L.append(
                "| Variable | Observed hours | Compared (kept) | Dropped by QC/other | Mismatches | Max abs diff | Tolerance (EPW rounding) |"
            )
            L.append("|---|---|---|---|---|---|---|")
            for col, e in eq["variables"].items():
                md = "n/a" if e["max_abs_diff"] is None else f"{e['max_abs_diff']:.3f}"
                L.append(
                    f"| {col} | {e['regularised_observed_hours']} | {e['kept_observed_hours']} "
                    f"| {e['dropped_by_qc_or_other']} | {e['mismatches']} | {md} | {e['tolerance']} |"
                )
        else:
            L.append(
                f"Equality with observations: not applicable ({eq['reason']}). Checked: parse, row "
                "count, no missing core fields."
            )
        L.append("")
        L.append(
            f"**AC2** {_pf(a2['pass'])} against `{a2['reference_file']}` (delta = MeteoMan - TMYx)."
        )
        L.append("")
        L.append("| Month | " + " | ".join(MONTHS) + " | Max/mean \\|d\\| |")
        L.append("|---|" + "---|" * 13)
        for name, label, unit in (("db", "DB mean delta", "K"), ("dp", "DP mean delta", "K")):
            d = a2[name]
            L.append(
                f"| {label} ({unit}) | "
                + " | ".join(
                    (f"{x:+.2f}" if ok else f"**{x:+.2f}**")
                    for x, ok in zip(d["delta"], d["month_ok"], strict=True)
                )
                + f" | {d['max_abs']:.2f} / {d['mean_abs']:.2f} |"
            )
        g = a2["ghi"]
        L.append(
            "| GHI delta (%) | "
            + " | ".join(
                (f"{x * 100:+.1f}" if ok else f"**{x * 100:+.1f}**")
                for x, ok in zip(g["delta_rel"], g["month_ok"], strict=True)
            )
            + f" | annual {g['annual_rel'] * 100:+.1f} |"
        )
        L.append(
            "| GHI MeteoMan (kWh/m2) | "
            + " | ".join(f"{x:.0f}" for x in g["mine_kwh"])
            + f" | {g['annual_mine_kwh']:.0f} |"
        )
        L.append(
            "| GHI TMYx (kWh/m2) | "
            + " | ".join(f"{x:.0f}" for x in g["ref_kwh"])
            + f" | {g['annual_ref_kwh']:.0f} |"
        )
        L.append("")
        L.append(
            f"DB: months {_pf(a2['db']['pass_months'])} (limit {TOL['db_month']} K), mean {_pf(a2['db']['pass_mean'])} "
            f"(limit {TOL['db_mean']} K). Dew point: months {_pf(a2['dp']['pass_months'])} (limit {TOL['dp_month']} K), "
            f"mean {_pf(a2['dp']['pass_mean'])} (limit {TOL['dp_mean']} K). GHI: months {_pf(g['pass_months'])} "
            f"(15 % or 3 kWh/m2), annual {_pf(g['pass_annual'])} (limit 8 %). Bold = outside tolerance."
        )
        L.append("")
        L.append(
            f"**AC7** {_pf7(a7)}. {a7['clear_days']} clear days of {a7['days_total']}; "
            f"{a7['excluded_near_boundary']} excluded (solar noon within 10 min of an hour boundary); "
            f"{a7['days_tested']} tested; peak hour contains solar noon on {a7['peak_in_noon_hour']} "
            f"= {a7['share'] * 100:.1f} % (limit 90 %; first-peak-only rate {a7['share_strict_first_peak'] * 100:.1f} %)."
        )
        L.append("")
        off = ", ".join(
            f"{k:+d} h: {v}" for k, v in sorted((int(k), v) for k, v in a7["offsets"].items())
        )
        t7 = a7["on_tmy_year"]
        L.append(
            f"AC7 diagnostics: first-peak hour minus noon hour over the tested days: {off or 'none'}. "
            f"The same rule on the TMY year: {t7['days_tested']} days tested, "
            f"{t7['share'] * 100:.1f} %."
        )
        for m, d in a2.get("diagnosis", {}).get("months", {}).items():
            L.append("")
            L.append(
                f"AC2 month {m}: the TMY took it from {d['source_year']} "
                f"(DB {d['source_year_db']} C; all years {d['mean_db_all_years']} C, "
                f"range {d['min_db_year']} to {d['max_db_year']}, sd {d['std_db_year']}); "
                f"TMYx month mean DB {d['tmyx_db']} C, dew point {d['tmyx_dp']} C; "
                f"MeteoMan TMY dew point {d['tmy_dp']} C (all years {d['mean_dp_all_years']} C)."
            )
        L.append("")
        for name, v in s["eplus"].items():
            L.append(f"EnergyPlus check ({name}): {v['status']}.")
    return "\n".join(L) + "\n"


def stage_doc(out: Path, doc_path: Path) -> None:
    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    text = doc_path.read_text(encoding="utf-8") if doc_path.is_file() else ""
    block = f"{DOC_BEGIN}\n{render_generated(results)}{DOC_END}"
    if DOC_BEGIN in text and DOC_END in text:
        head, rest = text.split(DOC_BEGIN, 1)
        tail = rest.split(DOC_END, 1)[1]
        text = head + block + tail
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    doc_path.write_text(text, encoding="utf-8")
    log(f"wrote {doc_path}")


# --- main ------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("stage", choices=["run", "check", "doc", "all"])
    ap.add_argument("--out", help="run folder (default <external>/validation/<today>)")
    ap.add_argument(
        "--stations", default=",".join(ORDER), help="comma list of: " + ", ".join(ORDER)
    )
    ap.add_argument("--doc", default=str(ROOT / "docs" / "VALIDATION.md"))
    args = ap.parse_args(argv)
    stations = [s.strip() for s in args.stations.split(",") if s.strip()]
    bad = [s for s in stations if s not in STATIONS]
    if bad:
        ap.error(f"unknown station(s) {bad}; known: {list(STATIONS)}")
    try:
        ext = external_dir()
        out = Path(args.out) if args.out else ext / "validation" / dt.date.today().isoformat()
        if args.stage in ("run", "all"):
            stage_run(out, stations)
        if args.stage in ("check", "all"):
            stage_check(out, stations)
        if args.stage in ("doc", "all"):
            stage_doc(out, Path(args.doc))
    except Blocked as exc:
        print(f"BLOCKED ({exc.kind}): {scrub(str(exc))}", file=sys.stderr)
        return 3
    except Exception as exc:
        print(scrub("".join(traceback.format_exception(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
