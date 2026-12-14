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
#: Owner decision Q-D (2026-12-12): same-year AC2 needs at least this many comparable months (of 12)
#: per station; with fewer the station is reported "not evaluable" (never a pass).
AC2_MIN_COMPARABLE = 6
#: Owner waivers of single AC2 same-year station-months (owner decision C1, 2026-12-12). A waived
#: month stays a failed month in the tables ("FAIL (waived by owner)"); only the station verdict
#: skips it. A waiver applies only while the TMYx source year is the one named here. The tolerance
#: is not changed.
AC2_WAIVERS: tuple[dict[str, Any], ...] = (
    {
        "station": "chicago",
        "month": 2,
        "source_year": 2011,
        "variable": "ghi",
        "reason": (
            "TMYx reports clear-sky-like irradiance on overcast days over snow (kt 0.57-0.68 under "
            "10/10 sky cover on 23-25 Feb 2011); on clear days both files agree to about 5 % (−5.2 % to +4.3 % on Feb 4, 10, 18 and 19). See "
            "Findings."
        ),
        "owner": "owner 2026-12-12",
    },
)
#: AC7 (PLAN T33). The peak-hour rule is a diagnostic since the owner decision of 2026-12-11.
AC7_CLEAR = 0.65
AC7_SHARE = 0.90
AC7_BOUNDARY_MIN = 10.0
#: AC7 pass criterion (owner decision B2): the clear-day GHI-minus-ETR centroid is within this
#: many minutes, over the whole history, on at least ``AC7_MIN_CLEAR_DAYS`` clear days.
AC7_CENTROID_MIN = 10.0
AC7_MIN_CLEAR_DAYS = 20

# EPW precision of the written values (the EPW format's last digit; the tolerance is half of it,
# plus float slack). Every GHCNh-observed variable the EPW writes straight from the observations.
_EPW_STEP = {
    "dry_bulb_c": 0.1,
    "dew_point_c": 0.1,
    "station_pressure_pa": 1.0,
    "wind_speed_ms": 0.1,
    "wind_dir_deg": 1.0,  # compared on the circle: 0 and 360 are the same direction
    "total_sky_cover_tenths": 1.0,
    "opaque_sky_cover_tenths": 1.0,
    "visibility_km": 0.1,
    "ceiling_height_m": 1.0,  # canonical >= 22000 m is written as the EPW code 77777
    "precip_mm": 0.1,
    "snow_depth_cm": 1.0,
}
_CEILING_UNLIMITED_M = 22000.0
_EPW_CEILING_CODE = 77777.0
#: Variables AC1 equality does NOT compare, and why (rendered in the Method section).
AC1_EXCLUDED = {
    "sea-level pressure, altimeter setting": "GHCNh provides them, but the EPW has no field for "
    "them; they only help to derive station pressure where it is missing",
    "relative humidity, humidity ratio, wet bulb, enthalpy": "derived from dry bulb, dew point "
    "and pressure, not observed",
    "GHI, DNI, DHI, illuminance, horizontal IR, extraterrestrial": "not station observations "
    "(NASA POWER satellite model, or derived or computed); AC1 equality is about the observations",
    "present weather, albedo, precipitable water, aerosol optical depth, days since snow": "no "
    "GHCNh variable is read for them; the EPW writes the missing codes",
    "liquid precipitation quantity (hours)": "set to 1 h wherever a depth exists; no observation "
    "of its own",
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
        "meteoman_commit": git_head(),
        "git_dirty": git_dirty(),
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
    """AC7 peak-hour rule (a reported diagnostic since the owner decision of 2026-12-11): clear
    days peak in the hour containing solar noon (LST).

    ``epw`` is any frame with year, month, day, ghi_wh_m2 and etr_horiz_wh_m2 (24 rows per day).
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
    share = hit / n if n else None
    return {
        "days_total": n_all,
        "clear_days": len(clear),
        "excluded_near_boundary": int(near.sum()) if len(clear) else 0,
        "days_tested": n,
        "peak_in_noon_hour": hit,
        "share": round(share, 4) if n else None,
        "share_strict_first_peak": round(strict / n, 4) if n else None,
        "threshold": AC7_SHARE,
        "meets_threshold": bool(n > 0 and share >= AC7_SHARE),
        "offsets": {str(k): v for k, v in sorted(offsets.items())},
        "sample_misses": misses[:10],
    }


def history_frame(key: str, mode: str, registry) -> tuple[pd.DataFrame, Any]:
    """The 15-year history MeteoMan builds for the TMY (cache hits only; no new downloads), as a
    frame on the EPW calendar (year, month, day, hour 1-24 LST) with the columns the AC2
    same-year and AC7 centroid checks need. Also returns the site."""
    from meteoman import timegrid
    from meteoman.pipeline.history import build_history
    from meteoman.products import common

    years = range(TMY_YEARS[0], TMY_YEARS[1] + 1)
    site, _ = common.resolve_site(request_for(key, "tmy"), registry, list(years))
    hist = build_history(site, years, mode, registry, common.processing_options({}), None)
    vals = hist.data.values
    y, m, d, h = timegrid.epw_fields(vals.index, site.tz_offset_h)
    frame = pd.DataFrame(
        {
            "year": np.asarray(y),
            "month": np.asarray(m),
            "day": np.asarray(d),
            "hour": np.asarray(h),
            "dry_bulb_c": vals["dry_bulb_c"].to_numpy(float),
            "dew_point_c": vals["dew_point_c"].to_numpy(float),
            "ghi_wh_m2": vals["ghi_wh_m2"].to_numpy(float),
            "etr_horiz_wh_m2": vals["etr_horiz_wh_m2"].to_numpy(float),
        }
    )
    return frame, site


def _ghi_month_ok(mine_kwh: float, ref_kwh: float) -> tuple[str, bool, float]:
    """PLAN AC2 GHI month rule: relative when the TMYx month is >= 20 kWh/m2, else absolute."""
    d = mine_kwh - ref_kwh
    if ref_kwh >= TOL["ghi_month_min_kwh"]:
        rel = d / ref_kwh
        return "rel", bool(abs(rel) <= TOL["ghi_month_rel"]), float(rel)
    rel = d / ref_kwh if ref_kwh else float("nan")
    return "abs", bool(abs(d) <= TOL["ghi_month_abs_kwh"]), float(rel)


def _waiver(station: str | None, month: int, source_year: int, variable: str):
    for w in AC2_WAIVERS:
        if (
            w["station"] == station
            and w["month"] == month
            and w["source_year"] == source_year
            and w["variable"] == variable
        ):
            return w
    return None


def ac2_same_year(
    hist: pd.DataFrame, ref: pd.DataFrame, station: str | None = None
) -> dict[str, Any]:
    """AC2 pass criterion (owner decision A2, 2026-12-11): each TMYx month against MeteoMan's own
    history for the same station and month **in the year TMYx took that month from**.

    The TMYx source year of a month is the year in its EPW data rows (the most frequent one: a
    few hours at the month edges can carry the neighbouring year). A month whose source year lies
    outside the history (2008-2022) is *not comparable*: it is counted and reported, and is
    neither a pass nor a fail. The PLAN tolerances apply unchanged to the comparable months:
    per-month DB, dew point and GHI limits; the DB and dew-point mean |d| limits over the
    comparable months; the annual GHI limit on the sum of the comparable months. Delta =
    MeteoMan - TMYx.

    Feb 29 is dropped from the history first (TMYx months are 672 h; a leap-year source February
    would otherwise carry an extra day). Owner decision Q-D: fewer than ``AC2_MIN_COMPARABLE``
    comparable months is *not evaluable*. Owner decision C1: months in ``AC2_WAIVERS`` stay failed
    months but do not fail the station (verdict "PASS with N waived month(s)").
    """
    hist = hist[~((hist["month"] == 2) & (hist["day"] == 29))]
    h_years = set(int(y) for y in hist["year"].unique())
    per = (
        hist.groupby(["year", "month"])
        .agg(
            db=("dry_bulb_c", "mean"),
            dp=("dew_point_c", "mean"),
            ghi=("ghi_wh_m2", "sum"),
            hours=("dry_bulb_c", "size"),
        )
        .sort_index()
    )
    months: list[dict[str, Any]] = []
    for month in range(1, 13):
        r = ref[ref["month"] == month]
        counts = r["year"].value_counts()
        src = int(counts.index[0])
        entry: dict[str, Any] = {
            "month": month,
            "source_year": src,
            "ref_years": {str(int(k)): int(v) for k, v in counts.sort_index().items()},
            "comparable": src in h_years and (src, month) in per.index,
            "ref_db": round(float(r["dry_bulb_c"].mean()), 3),
            "ref_dp": round(float(r["dew_point_c"].mean()), 3),
            "ref_ghi_kwh": round(float(r["ghi_wh_m2"].sum()) / 1000.0, 2),
        }
        if entry["comparable"]:
            row = per.loc[(src, month)]
            ddb, ddp = float(row["db"]) - entry["ref_db"], float(row["dp"]) - entry["ref_dp"]
            mine_kwh = float(row["ghi"]) / 1000.0
            basis, ghi_ok, rel = _ghi_month_ok(mine_kwh, entry["ref_ghi_kwh"])
            entry.update(
                {
                    "hist_hours": int(row["hours"]),
                    "db": round(float(row["db"]), 3),
                    "dp": round(float(row["dp"]), 3),
                    "ghi_kwh": round(mine_kwh, 2),
                    "db_delta": round(ddb, 3),
                    "dp_delta": round(ddp, 3),
                    "ghi_delta_kwh": round(mine_kwh - entry["ref_ghi_kwh"], 2),
                    "ghi_delta_rel": round(rel, 4),
                    "ghi_basis": basis,
                    "db_ok": bool(abs(ddb) <= TOL["db_month"]),
                    "dp_ok": bool(abs(ddp) <= TOL["dp_month"]),
                    "ghi_ok": ghi_ok,
                    "ghi_waived": bool(not ghi_ok and _waiver(station, month, src, "ghi")),
                }
            )
        months.append(entry)
    comp = [e for e in months if e["comparable"]]
    res: dict[str, Any] = {
        "tolerances": dict(TOL),
        "history_years": [min(h_years), max(h_years)],
        "months": months,
        "n_comparable": len(comp),
        "min_comparable": AC2_MIN_COMPARABLE,
        "not_comparable_months": [e["month"] for e in months if not e["comparable"]],
    }
    if len(comp) < AC2_MIN_COMPARABLE:
        res.update({"evaluable": False, "pass": None, "verdict": "not evaluable"})
        return res
    for name, ta in (("db", "db_mean"), ("dp", "dp_mean")):
        d = np.array([e[f"{name}_delta"] for e in comp])
        part = {
            "max_abs": float(np.max(np.abs(d))),
            "mean_abs": float(np.mean(np.abs(d))),
            "pass_months": bool(all(e[f"{name}_ok"] for e in comp)),
            "pass_mean": bool(np.mean(np.abs(d)) <= TOL[ta]),
        }
        part["pass"] = part["pass_months"] and part["pass_mean"]
        res[name] = part
    mine = sum(e["ghi_kwh"] for e in comp)
    refk = sum(e["ref_ghi_kwh"] for e in comp)
    ann = (mine - refk) / refk
    res["ghi"] = {
        "annual_mine_kwh": round(mine, 1),
        "annual_ref_kwh": round(refk, 1),
        "annual_rel": round(ann, 4),
        # raw result: a waived month is still a failed month here
        "pass_months": bool(all(e["ghi_ok"] for e in comp)),
        # owner-waived months (AC2_WAIVERS) do not count against the station
        "pass_months_after_waivers": bool(all(e["ghi_ok"] or e["ghi_waived"] for e in comp)),
        "pass_annual": bool(abs(ann) <= TOL["ghi_annual_rel"]),
    }
    res["ghi"]["pass"] = res["ghi"]["pass_months_after_waivers"] and res["ghi"]["pass_annual"]
    res["failed_months"] = {
        "db": [e["month"] for e in comp if not e["db_ok"]],
        "dp": [e["month"] for e in comp if not e["dp_ok"]],
        "ghi": [e["month"] for e in comp if not e["ghi_ok"]],
    }
    res["waived"] = [
        {
            "month": e["month"],
            "source_year": e["source_year"],
            "variable": "ghi",
            "delta_rel": e["ghi_delta_rel"],
            "reason": w["reason"],
            "owner": w["owner"],
        }
        for e in comp
        if e["ghi_waived"]
        for w in [_waiver(station, e["month"], e["source_year"], "ghi")]
        if w
    ]
    res["evaluable"] = True
    res["pass"] = bool(res["db"]["pass"] and res["dp"]["pass"] and res["ghi"]["pass"])
    nw = len(res["waived"])
    res["verdict"] = (
        ("PASS" + (f" with {nw} waived month{'s' if nw != 1 else ''}" if nw else ""))
        if res["pass"]
        else "FAIL"
    )
    return res


def _centroid_ok(offset_min: float) -> bool:
    """AC7 gate (owner decision B2): the mean clear-day centroid offset is within +-10 min,
    limits included."""
    return bool(abs(offset_min) <= AC7_CENTROID_MIN)


def ac7_centroid(hist: pd.DataFrame) -> dict[str, Any]:
    """AC7 pass criterion (owner decision B2, 2026-12-11): on the clear days of the whole history
    (daily GHI >= 0.65 x daily extraterrestrial), the centroid of the hourly GHI minus the
    centroid of the hourly extraterrestrial horizontal radiation is within +-10 min on average.
    Needs at least 20 clear days, else *not evaluable*. Hour h (hour-ending) is centred at h - 0.5
    (LST). Positive = GHI later than the extraterrestrial curve."""
    df = hist.assign(t=hist["hour"].to_numpy(float) - 0.5)
    df = df.assign(gt=df["ghi_wh_m2"] * df["t"], et=df["etr_horiz_wh_m2"] * df["t"])
    g = df.groupby(["year", "month", "day"])
    day = g.agg(
        n=("hour", "size"),
        ghi=("ghi_wh_m2", "sum"),
        etr=("etr_horiz_wh_m2", "sum"),
        gt=("gt", "sum"),
        et=("et", "sum"),
    )
    day = day[(day["n"] == 24) & np.isfinite(day["ghi"]) & (day["etr"] > 0)]
    clear = day[day["ghi"] >= AC7_CLEAR * day["etr"]]
    delta_min = ((clear["gt"] / clear["ghi"]) - (clear["et"] / clear["etr"])) * 60.0
    n = int(len(clear))
    res: dict[str, Any] = {
        "days_total": int(len(day)),
        "clear_days": n,
        "clear_level": AC7_CLEAR,
        "min_clear_days": AC7_MIN_CLEAR_DAYS,
        "limit_min": AC7_CENTROID_MIN,
        "evaluable": bool(n >= AC7_MIN_CLEAR_DAYS),
    }
    raw_mean: float | None = float(delta_min.mean()) if n else None
    if n:
        res.update(
            {
                "centroid_offset_min": round(float(delta_min.mean()), 2),
                "centroid_offset_median_min": round(float(delta_min.median()), 2),
                "centroid_offset_sd_min": round(float(delta_min.std()), 2) if n > 1 else None,
            }
        )
    else:
        res.update({"centroid_offset_min": None})
    # Gate on the unrounded mean (limits included); the 2-decimal value is for display only, so
    # a raw +-10.004 min does not pass by displaying as +-10.0.
    res["pass"] = _centroid_ok(raw_mean) if res["evaluable"] and raw_mean is not None else None
    return res


def ac2_diagnose(
    tmy: pd.DataFrame, ref: pd.DataFrame, hist: pd.DataFrame, ac2: Mapping[str, Any]
) -> dict[str, Any]:
    """Typical-year diagnostic: for each month outside a DB/dew-point tolerance in the TMY vs TMYx
    table, the year the TMY took it from and how that year sits among all years of the history."""
    bad = sorted(
        {i + 1 for i, ok in enumerate(ac2["db"]["month_ok"]) if not ok}
        | {i + 1 for i, ok in enumerate(ac2["dp"]["month_ok"]) if not ok}
    )
    if not bad:
        return {"months": {}}
    per = hist.groupby(["month", "year"])[["dry_bulb_c", "dew_point_c"]].mean()
    out: dict[str, Any] = {}
    for month in bad:
        src = int(tmy.loc[tmy["month"] == month, "year"].iloc[0])
        s = per.xs(month, level="month")
        t = tmy[tmy["month"] == month]
        r = ref[ref["month"] == month]
        out[str(month)] = {
            "source_year": src,
            "tmy_db": round(float(t["dry_bulb_c"].mean()), 2),
            "source_year_db": round(float(s.loc[src, "dry_bulb_c"]), 2),
            "mean_db_all_years": round(float(s["dry_bulb_c"].mean()), 2),
            "min_db_year": round(float(s["dry_bulb_c"].min()), 2),
            "max_db_year": round(float(s["dry_bulb_c"].max()), 2),
            "std_db_year": round(float(s["dry_bulb_c"].std()), 2),
            "tmyx_db": round(float(r["dry_bulb_c"].mean()), 2),
            "tmy_dp": round(float(t["dew_point_c"].mean()), 2),
            "mean_dp_all_years": round(float(s["dew_point_c"].mean()), 2),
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
    """Station mode only: the EPW equals the regularised observations wherever the history kept
    the observation (flag OBSERVED). The regularised values come from a second run of the
    pipeline's own ``regularise()`` on the raw GHCNh reports, so this checks that QC, fill and the
    EPW writer preserve them, not the regulariser itself. Writes every compared hour to
    ``csv_path``."""
    from meteoman import timegrid
    from meteoman.pipeline.history import build_history
    from meteoman.preprocess.regularise import regularise
    from meteoman.products import common
    from meteoman.sources import ghcnh as ghcnh_mod
    from meteoman.stations.restrictions import remove_restricted

    request = request_for(key, "amy")
    site, _ = common.resolve_site(request, registry, [year])
    years = range(year, year + 1)
    # a second regularisation of the raw GHCNh reports onto the LST grid (same regulariser)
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
        if col == "ceiling_height_m":  # the EPW writer's mapping of an unlimited ceiling
            r_val = np.where(r_val >= _CEILING_UNLIMITED_M, _EPW_CEILING_CODE, r_val)
        have = r_obs & np.isfinite(r_val)
        compared = have & h_obs
        diff = np.abs(e_val - r_val)
        if col == "wind_dir_deg":
            diff = np.minimum(diff, 360.0 - diff)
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
        return (
            subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
            ).stdout.strip()
            or "unknown"
        )
    except OSError:
        return "unknown"


def git_dirty() -> bool:
    """True when tracked files differ from HEAD (the commit then does not fully describe the code)."""
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
    except OSError:
        return True
    return bool(proc.stdout.strip())


def stage_check(out: Path, stations: list[str]) -> dict[str, Any]:
    from meteoman.epw.reader import read_epw_file
    from meteoman.sources.registry import SourceRegistry

    ext = external_dir()
    load_env_file()
    if not os.environ.get("CDSAPI_KEY"):
        # The history build asks the registry for the reanalysis source, which needs the key even
        # when every request is a cache hit (no download happens). No src/ edit can change that.
        raise Blocked(
            "capability",
            "CDSAPI_KEY is not set in the environment or .env. `check` needs it even though it "
            "only reads the cached source data (no download happens).",
        )
    settings = make_settings(ext)
    registry = SourceRegistry.from_settings(settings)
    comparison = ext / "comparison"
    rpath = out / "results.json"
    results: dict[str, Any] = {"stations": {}}
    if rpath.is_file():
        results = json.loads(rpath.read_text(encoding="utf-8"))
    results.pop("meteoman_commit", None)  # stale top-level key of older runs; see check_commit
    results.update(
        {
            "run_date": out.name,
            "check_commit": git_head(),
            "check_git_dirty": git_dirty(),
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
        res["products"] = {
            p: {
                "meteoman_commit": done[p].get("meteoman_commit"),
                "git_dirty": done[p].get("git_dirty"),
                "finished_utc": done[p].get("finished_utc"),
            }
            for p in done
        }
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

        # AC2: pass criterion = same-year comparison (owner decision A2); the typical-year table
        # (MeteoMan TMY vs TMYx) is kept as a reported diagnostic
        ref_path = comparison / f"{spec['tmyx']}.epw"
        if not ref_path.is_file():
            raise Blocked("needs_input", f"missing comparison file {ref_path}")
        tmy = read_epw_file(tmy_path).data
        ref = read_epw_file(ref_path, check_rows=False).data
        hist, _ = history_frame(key, res["mode"], registry)
        res["ac2"] = ac2_same_year(hist, ref, key)
        res["ac2"]["reference_file"] = ref_path.name
        typical = ac2_compare(tmy, ref)
        typical["reference_file"] = ref_path.name
        typical["reference_rows"] = int(len(ref))
        typical["tmy_rows"] = int(len(tmy))
        typical["diagnosis"] = ac2_diagnose(tmy, ref, hist, typical)
        res["ac2_typical"] = typical

        # AC7: pass criterion = clear-day GHI-minus-ETR centroid over the 15-year history (owner
        # decision B2); the peak-hour rule is kept as a reported diagnostic
        loc = basic["location"]
        res["ac7"] = ac7_centroid(hist)
        peak = ac7_check(amy, loc["lon"], loc["tz"])
        peak["on_tmy_year"] = ac7_check(tmy, loc["lon"], loc["tz"])
        peak["on_history"] = ac7_check(hist, loc["lon"], loc["tz"])
        res["ac7_peak_hour"] = peak

        # AC5 (US station)
        if key == "chicago":
            res["ac5_csv"] = ac5_csv(
                out / key / "ddy", out / key / "chicago_monthly_cooling_db_0.4pct.csv"
            )

        # EnergyPlus on every generated EPW and DDY. Without ENERGYPLUS_DIR the stored results
        # are kept (never replaced by "not run").
        if os.environ.get("ENERGYPLUS_DIR"):
            res["eplus"] = {
                "amy+ddy": eplus(amy_path, ddy_path),
                "tmy+ddy": eplus(tmy_path, ddy_path),
            }
        else:
            stored = results["stations"].get(key, {}).get("eplus")
            res["eplus"] = stored or {
                "amy+ddy": eplus(amy_path, ddy_path),
                "tmy+ddy": eplus(tmy_path, ddy_path),
            }
            log(
                f"{key}: ENERGYPLUS_DIR not set; EnergyPlus results "
                + ("kept" if stored else "n/a")
            )
        results["stations"][key] = res
        write_json(rpath, results)
        log(
            f"{key}: AC1 {res['ac1']['pass']}  AC2 {res['ac2']['verdict']}  AC7 {res['ac7']['pass']}"
        )
    return results


# --- stage doc -------------------------------------------------------------------------------

MONTHS = [calendar.month_abbr[m] for m in range(1, 13)]


def _pf(ok: bool | None) -> str:
    if ok is None:
        return "**NOT EVALUABLE**"
    return "PASS" if ok else "**FAIL**"


def _ghi_months_text(a2: Mapping[str, Any]) -> str:
    """Rendered AC2 GHI monthly result: the raw result, plus the waived months if there are any."""
    raw = _pf(a2["ghi"]["pass_months"])
    w = a2.get("waived", [])
    if not w:
        return f"months {raw}"
    names = ", ".join(calendar.month_abbr[x["month"]] for x in w)
    n = len(w)
    return (
        f"months {raw} ({n} month{'s' if n != 1 else ''} outside tolerance: {names}, "
        "waived by owner, see below)"
    )


def _ac2_verdict(a2: Mapping[str, Any], part: str | None = None) -> str:
    """Verdict text of the same-year AC2 (whole station, or one of db / dp / ghi). A waived month
    never turns into a plain PASS: the station reads "PASS with N waived month(s)"."""
    if not a2.get("evaluable"):
        return _pf(None)
    if part is None:
        return a2["verdict"] if a2["pass"] else _pf(False)
    ok = a2[part]["pass"]
    n = len(a2.get("waived", [])) if part == "ghi" else 0
    if ok and n:
        return f"PASS with {n} waived month{'s' if n != 1 else ''}"
    return _pf(ok)


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f} %"


def _eplus_summary(s: Mapping[str, Any]) -> str:
    ep = [v["status"] for v in s["eplus"].values()]
    if all(e == "pass" for e in ep):
        return "pass"
    return "not run" if all(e.startswith("not run") for e in ep) else "FAIL"


def _commit_lines(results: Mapping[str, Any]) -> list[str]:
    prods = [
        (s["label"], p, v)
        for s in results["stations"].values()
        for p, v in s.get("products", {}).items()
    ]
    commits = sorted({v.get("meteoman_commit") for _, _, v in prods if v.get("meteoman_commit")})
    done = sorted(v["finished_utc"] for _, _, v in prods if v.get("finished_utc"))
    dirty = any(v.get("git_dirty") for _, _, v in prods)
    check = f"`{results['check_commit']}`" + (
        " (working tree not clean)" if results.get("check_git_dirty") else ""
    )
    if commits:
        made = ", ".join(f"`{c}`" for c in commits) + (" (working tree not clean)" if dirty else "")
        first = (
            f"Products made by MeteoMan commit {made} (recorded in each `DONE.json` at run time)."
        )
    else:
        span = (
            f" Their `DONE.json` files give the finish times {done[0]} to {done[-1]} UTC."
            if done
            else ""
        )
        first = (
            "The commit that made the products was not recorded: this run predates the field in "
            f"`DONE.json`.{span}"
        )
    return [first, f"The checks below ran at commit {check}."]


def render_generated(results: Mapping[str, Any]) -> str:
    L: list[str] = []
    st = results["stations"]
    L.append(
        f"Run folder `validation/{results['run_date']}/` on the external drive. "
        f"AMY year {results['amy_year']}; TMY and DDY from "
        f"{results['tmy_years'][0]}-{results['tmy_years'][1]}; independent TMY: TMYx "
        f"{results['tmyx_period']}. " + " ".join(_commit_lines(results))
    )
    L.append("")
    L.append("### Summary")
    L.append("")
    L.append(
        "| Station | Mode run | AC1 | AC2 same-year (DB) | AC2 same-year (dew point) "
        "| AC2 same-year (GHI) | Months compared | AC7 (centroid) | EnergyPlus |"
    )
    L.append("|---|---|---|---|---|---|---|---|---|")
    n_not = 0
    n_all = 0
    for key in ORDER:
        if key not in st:
            continue
        s = st[key]
        a2 = s["ac2"]
        n_not += len(a2["not_comparable_months"])
        n_all += 12
        cells = [_ac2_verdict(a2, k) for k in ("db", "dp", "ghi")]
        a7 = s["ac7"]
        c7 = _pf(a7["pass"])
        if a7["centroid_offset_min"] is not None:
            c7 += f" ({a7['centroid_offset_min']:+.1f} min)"
        L.append(
            f"| {s['label']} | {s['mode']} | {_pf(s['ac1']['pass'])} | {cells[0]} | {cells[1]} "
            f"| {cells[2]} | {a2['n_comparable']} of 12 | {c7} | {_eplus_summary(s)} |"
        )
    L.append("")
    L.append(
        f"**Not comparable:** {n_not} of the {n_all} station-months have a TMYx source year outside "
        f"the {results['tmy_years'][0]}-{results['tmy_years'][1]} history. They are counted here and "
        "are neither a pass nor a fail; they appear only in the typical-year diagnostic below."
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
        # ---- AC1
        L.append(
            f"**AC1** {_pf(a1['pass'])}. AMY file parses; {a1['rows']} rows (expected "
            f"{a1['rows_expected']}); missing core values: {sum(a1['missing_core'].values())}."
        )
        att = a1.get("attribution", {})
        if att:
            L.append("")
            L.append(
                "Attribution in the EPW COMMENTS (PLAN section 9, item 2): "
                + ", ".join(f"{k} {'present' if v else '**MISSING**'}" for k, v in att.items())
                + "."
            )
        eq = a1["equality"]
        if eq["applicable"]:
            L.append("")
            L.append(
                "Equality with the regularised observations at observed hours (EPW value vs a "
                "second regularisation of the raw reports with the same `regularise()`; it checks "
                "that QC, fill and the EPW writer keep the regularised values, not the "
                "regulariser itself):"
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
            L.append("")
            L.append(
                f"Equality with observations: not applicable ({eq['reason']}). Checked: parse, row "
                "count, no missing core fields."
            )
        # ---- AC2 (same year)
        L.append("")
        hy = a2["history_years"]
        L.append(
            f"**AC2 (same-year criterion)** {_ac2_verdict(a2)} against `{a2['reference_file']}`: each "
            f"TMYx month against MeteoMan's {hy[0]}-{hy[1]} history for the same month in the year "
            f"TMYx took it from; {a2['n_comparable']} of 12 months comparable"
            + (
                f", not comparable (TMYx source year outside the history): "
                f"{', '.join(calendar.month_abbr[m] for m in a2['not_comparable_months'])}"
                if a2["not_comparable_months"]
                else ""
            )
            + ". Delta = MeteoMan - TMYx."
        )
        L.append("")
        L.append("| Month | " + " | ".join(MONTHS) + " | Max/mean \\|d\\| |")
        L.append("|---|" + "---|" * 13)
        L.append(
            "| TMYx source year | "
            + " | ".join(
                str(e["source_year"]) + ("" if e["comparable"] else " (n/c)") for e in a2["months"]
            )
            + " | |"
        )

        def cells_for(a2=a2, *, key_: str = "", fmt: str = "", ok_key: str = "") -> list[str]:
            out_: list[str] = []
            for e in a2["months"]:
                if not e["comparable"]:
                    out_.append("n/c")
                else:
                    t = fmt.format(e[key_])
                    out_.append(t if e[ok_key] else f"**{t}**")
            return out_

        if a2.get("evaluable"):
            L.append(
                "| DB mean delta (K) | "
                + " | ".join(cells_for(key_="db_delta", fmt="{:+.2f}", ok_key="db_ok"))
                + f" | {a2['db']['max_abs']:.2f} / {a2['db']['mean_abs']:.2f} |"
            )
            L.append(
                "| DP mean delta (K) | "
                + " | ".join(cells_for(key_="dp_delta", fmt="{:+.2f}", ok_key="dp_ok"))
                + f" | {a2['dp']['max_abs']:.2f} / {a2['dp']['mean_abs']:.2f} |"
            )
            ghi_cells = []
            for e in a2["months"]:
                if not e["comparable"]:
                    ghi_cells.append("n/c")
                else:
                    t = f"{e['ghi_delta_rel'] * 100:+.1f}"
                    if e["ghi_waived"]:
                        t = f"**{t}** (waived)"
                    elif not e["ghi_ok"]:
                        t = f"**{t}**"
                    ghi_cells.append(t)
            L.append(
                "| GHI delta (%) | "
                + " | ".join(ghi_cells)
                + f" | annual {a2['ghi']['annual_rel'] * 100:+.1f} |"
            )
            L.append(
                "| GHI MeteoMan (kWh/m2) | "
                + " | ".join(
                    f"{e['ghi_kwh']:.0f}" if e["comparable"] else "n/c" for e in a2["months"]
                )
                + f" | {a2['ghi']['annual_mine_kwh']:.0f} |"
            )
            L.append(
                "| GHI TMYx (kWh/m2) | "
                + " | ".join(f"{e['ref_ghi_kwh']:.0f}" for e in a2["months"])
                + f" | {a2['ghi']['annual_ref_kwh']:.0f} |"
            )
            L.append("")
            L.append(
                f"DB: months {_pf(a2['db']['pass_months'])} (limit {TOL['db_month']} K), mean over the "
                f"comparable months {_pf(a2['db']['pass_mean'])} (limit {TOL['db_mean']} K). Dew point: "
                f"months {_pf(a2['dp']['pass_months'])} (limit {TOL['dp_month']} K), mean "
                f"{_pf(a2['dp']['pass_mean'])} (limit {TOL['dp_mean']} K). GHI: "
                f"{_ghi_months_text(a2)} (15 % or 3 kWh/m2), annual over the comparable months "
                f"{_pf(a2['ghi']['pass_annual'])} (limit 8 %). Bold = outside tolerance; n/c = not comparable."
            )
            fm = a2["failed_months"]
            bad = {
                n: [calendar.month_abbr[m] for m in ms]
                for n, ms in (("DB", fm["db"]), ("dew point", fm["dp"]), ("GHI", fm["ghi"]))
                if ms
            }
            if bad:
                L.append("")
                L.append(
                    "Months outside tolerance: "
                    + "; ".join(f"{n}: {', '.join(ms)}" for n, ms in bad.items())
                    + "."
                )
            for w in a2.get("waived", []):
                L.append("")
                L.append(
                    f"**Waived month:** {calendar.month_name[w['month']]} {w['source_year']} GHI "
                    f"{w['delta_rel'] * 100:+.1f} % (limit 15 %): **FAIL (waived by owner)**, "
                    f"{w['owner']}. It is a failed month, not a pass; the tolerance is unchanged. "
                    f"{w['reason']}"
                )
        else:
            L.append("")
            L.append(
                f"Not evaluable: {a2['n_comparable']} comparable months, fewer than the "
                f"{a2['min_comparable']} of 12 needed (owner decision 2026-12-12). Not a pass."
            )
        # ---- AC2 typical-year diagnostic
        ty = s["ac2_typical"]
        L.append("")
        L.append(
            f"AC2 diagnostic, typical-year table (MeteoMan TMY, 2008-2022 selection, against the "
            f"TMYx typical year; different selection method and window, so it is reported, not a "
            f"pass criterion; it would be {_pf(ty['pass'])} against the tolerances):"
        )
        L.append("")
        L.append("| Month | " + " | ".join(MONTHS) + " | Max/mean \\|d\\| |")
        L.append("|---|" + "---|" * 13)
        for name, label in (("db", "DB mean delta (K)"), ("dp", "DP mean delta (K)")):
            d = ty[name]
            L.append(
                f"| {label} | "
                + " | ".join(
                    (f"{x:+.2f}" if ok else f"**{x:+.2f}**")
                    for x, ok in zip(d["delta"], d["month_ok"], strict=True)
                )
                + f" | {d['max_abs']:.2f} / {d['mean_abs']:.2f} |"
            )
        g = ty["ghi"]
        L.append(
            "| GHI delta (%) | "
            + " | ".join(
                (f"{x * 100:+.1f}" if ok else f"**{x * 100:+.1f}**")
                for x, ok in zip(g["delta_rel"], g["month_ok"], strict=True)
            )
            + f" | annual {g['annual_rel'] * 100:+.1f} |"
        )
        for m, d in ty.get("diagnosis", {}).get("months", {}).items():
            L.append("")
            L.append(
                f"Typical-year month {m}: the TMY took it from {d['source_year']} "
                f"(DB {d['source_year_db']} C; all years {d['mean_db_all_years']} C, "
                f"range {d['min_db_year']} to {d['max_db_year']}, sd {d['std_db_year']}); "
                f"TMYx month mean DB {d['tmyx_db']} C, dew point {d['tmyx_dp']} C; "
                f"MeteoMan TMY dew point {d['tmy_dp']} C (all years {d['mean_dp_all_years']} C)."
            )
        # ---- AC7
        L.append("")
        if a7["evaluable"]:
            L.append(
                f"**AC7 (centroid criterion)** {_pf(a7['pass'])}. {a7['clear_days']} clear days "
                f"(daily GHI >= {a7['clear_level']} x daily extraterrestrial) of {a7['days_total']} in the "
                f"{hy[0]}-{hy[1]} history; the GHI centroid minus the extraterrestrial centroid is "
                f"{a7['centroid_offset_min']:+.1f} min on average (median "
                f"{a7['centroid_offset_median_min']:+.1f}, sd {a7['centroid_offset_sd_min']:.1f}); limit "
                f"+-{a7['limit_min']:.0f} min."
            )
        else:
            L.append(
                f"**AC7 (centroid criterion)** {_pf(None)}: {a7['clear_days']} clear days in the "
                f"history, fewer than the {a7['min_clear_days']} needed."
            )
        pk = s["ac7_peak_hour"]
        L.append("")
        L.append(
            "AC7 diagnostic, peak-hour rule (peak-GHI hour equals the hour containing solar noon; "
            "days with solar noon within 10 min of an hour boundary excluded; reported only, "
            "threshold 90 %):"
        )
        L.append("")
        L.append(
            "| Sample | Clear days | Tested | Peak in noon hour | Share | Offsets (first peak - noon hour) |"
        )
        L.append("|---|---|---|---|---|---|")
        for label, p in (
            (f"AMY {results['amy_year']}", pk),
            ("TMY year", pk["on_tmy_year"]),
            (f"history {hy[0]}-{hy[1]}", pk["on_history"]),
        ):
            off = ", ".join(
                f"{k:+d} h: {v}" for k, v in sorted((int(k), v) for k, v in p["offsets"].items())
            )
            L.append(
                f"| {label} | {p['clear_days']} | {p['days_tested']} | {p['peak_in_noon_hour']} "
                f"| {_pct(p['share'])} | {off or 'none'} |"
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
