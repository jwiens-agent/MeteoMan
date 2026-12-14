"""Tester round 1 (T33 fix): independent recompute of the owner-decided criteria (A2 / B2).

External tests: they need the stored validation run, the TMYx files and the cached source data
on the external drive (``METEOMAN_EXTERNAL_DIR``, default the drive path), and skip without it.
The same-year AC2 deltas and the AC7 centroid are computed here with the tester's own code from
the pipeline's 2008-2022 history (``build_history``, cache hits only) and the TMYx EPW rows; the
script's CSVs and ``results.json`` numbers are used only as the expected values.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.external

DEFAULT_EXTERNAL = "/Volumes/Samsung USB/hermes/data/MeteoMan"
ROOT = Path(__file__).resolve().parents[2]
RUN = "2026-12-11"
IDS = {"chicago": "USW00094846", "frankfurt": "GMI0000EDDF", "singapore": "SNI0000WSSS"}
MODES = {"chicago": "station", "frankfurt": "reanalysis", "singapore": "reanalysis"}
KEYS = {"chicago": "Chicago", "frankfurt": "Frankfurt", "singapore": "Singapore"}
YEARS = range(2008, 2023)


def _ext() -> Path:
    p = Path(os.environ.get("METEOMAN_EXTERNAL_DIR") or DEFAULT_EXTERNAL)
    if not (p / "validation" / RUN).is_dir():
        pytest.skip(f"stored run {RUN} not available under {p}")
    return p


def _epw(path: Path, check_rows: bool = True):
    from meteoman.epw.reader import read_epw_file

    r = read_epw_file(path, check_rows=check_rows)
    return getattr(r, "data", r)


def _registry(ext: Path):
    """Source registry on the drive cache (a CDS key is needed even for cache hits: see the
    ``_cache_only_key`` fixture)."""
    from meteoman.core.config import Settings
    from meteoman.sources.registry import SourceRegistry

    env = dict(os.environ)
    env["METEOMAN_DATA_DIR"] = str(ext)
    env.pop("METEOMAN_FAKE_SOURCES", None)
    settings = Settings.from_env(env)
    return SourceRegistry.from_settings(settings)


@pytest.fixture(autouse=True, scope="module")
def _cache_only_key():
    """The ERA5 adapter reads ``CDSAPI_KEY`` from ``os.environ`` and demands one even on cache
    hits. Without a real key, set a placeholder for this module only (restored afterwards)."""
    mp = pytest.MonkeyPatch()
    if not os.environ.get("CDSAPI_KEY"):
        mp.setenv("CDSAPI_KEY", "cache-only-placeholder")  # never sent anywhere on a cache hit
    yield
    mp.undo()


def _is_missing_prerequisite(exc: BaseException) -> bool:
    """True only when the cached data cannot be read for lack of a prerequisite: no CDS key, no
    data directory (drive unplugged), or a confirmed cache miss, meaning the adapter went on to
    a download (``CdsRequestError`` for ERA5, ``GhcnhError`` for GHCNh) that did not succeed.
    The format errors (``Era5FormatError``, ``GhcnhFormatError``) are sibling ``SourceUnavailable``
    subclasses and are deliberately NOT matched: a malformed cached file is a real failure. So is
    every other ``MeteoManError`` (for example ``InvalidCacheKey``)."""
    from meteoman.core.errors import DataDirMissing
    from meteoman.sources.era5 import CdsRequestError, CredentialsMissing
    from meteoman.sources.ghcnh import GhcnhError

    return isinstance(exc, (CredentialsMissing, DataDirMissing, CdsRequestError, GhcnhError))


def _build_history(*args, **kwargs):
    from meteoman.core.errors import MeteoManError
    from meteoman.pipeline.history import build_history

    try:
        return build_history(*args, **kwargs)
    except MeteoManError as exc:
        if _is_missing_prerequisite(exc):  # cache incomplete: would need a download
            pytest.skip(f"cached source data incomplete for this check ({type(exc).__name__})")
        raise


def test_malformed_cached_era5_csv_fails_not_skips(monkeypatch):
    """A malformed cached ERA5 CSV makes the real parser raise Era5FormatError; the history
    helper must re-raise it (the test FAILS), not skip."""
    from meteoman.pipeline import history
    from meteoman.sources.era5 import Era5FormatError, parse_csv

    def build(*a, **k):
        parse_csv(b"not,a,cds,csv\n1,2,3,4\n")

    monkeypatch.setattr(history, "build_history", build)
    with pytest.raises(Era5FormatError):
        _build_history()


def test_only_missing_prerequisites_skip_the_history_build(monkeypatch):
    """Format errors and any other MeteoManError fail; prerequisites and cache misses skip."""
    from meteoman.core.errors import (
        CacheError,
        DataDirMissing,
        InvalidCacheKey,
        MeteoManError,
        SourceUnavailable,
    )
    from meteoman.pipeline import history
    from meteoman.sources.era5 import CdsRequestError, CredentialsMissing, Era5FormatError
    from meteoman.sources.ghcnh import GhcnhError, GhcnhFormatError

    def boom(exc):
        def _raise(*a, **k):
            raise exc

        return _raise

    fails = (
        InvalidCacheKey("bad"),
        CacheError("x"),
        MeteoManError("y"),
        Era5FormatError("bad csv"),
        GhcnhFormatError("bad psv"),
        SourceUnavailable("unspecified"),
    )
    for exc in fails:
        monkeypatch.setattr(history, "build_history", boom(exc))
        with pytest.raises(MeteoManError) as info:
            _build_history()
        assert info.value is exc
    skips = (
        CredentialsMissing("k"),
        DataDirMissing("/nope"),
        CdsRequestError("cache miss, request failed"),
        GhcnhError("cache miss, download failed"),
    )
    for exc in skips:
        monkeypatch.setattr(history, "build_history", boom(exc))
        with pytest.raises(pytest.skip.Exception):
            _build_history()


_HIST: dict = {}


def _history(station: str):
    """(frame, hist, site): hourly 2008-2022 history on the EPW calendar."""
    if station in _HIST:
        return _HIST[station]
    import pandas as pd

    from meteoman import timegrid
    from meteoman.products import common

    ext = _ext()
    reg = _registry(ext)
    req = {
        "product": "tmy",
        "location": {"station_id": IDS[station]},
        "period": {"start_year": 2008, "end_year": 2022},
    }
    site, _ = common.resolve_site(req, reg, list(YEARS))
    hist = _build_history(site, YEARS, MODES[station], reg, common.processing_options({}), None)
    v = hist.data.values
    y, m, d, h = timegrid.epw_fields(v.index, site.tz_offset_h)
    frame = pd.DataFrame(
        {
            "year": np.asarray(y),
            "month": np.asarray(m),
            "day": np.asarray(d),
            "hour": np.asarray(h),
            "db": v["dry_bulb_c"].to_numpy(float),
            "dp": v["dew_point_c"].to_numpy(float),
            "ghi": v["ghi_wh_m2"].to_numpy(float),
            "etr": v["etr_horiz_wh_m2"].to_numpy(float),
        }
    )
    _HIST[station] = (frame, hist, site)
    return _HIST[station]


def _tmyx(ext: Path, station: str):
    files = sorted(
        p
        for p in (ext / "comparison").glob(f"*{KEYS[station]}*TMYx*.epw")
        if not p.name.startswith(".")
    )
    if not files:
        pytest.skip("no TMYx file")
    return _epw(files[0], check_rows=False)


def _same_year_delta(station: str, month: int):
    """MeteoMan history in the TMYx source year of ``month`` minus TMYx. None if not comparable."""
    ext = _ext()
    frame, _, _ = _history(station)
    ref = _tmyx(ext, station)
    rm = ref[ref["month"] == month]
    src_year = int(rm["year"].mode().iloc[0])
    h = frame[(frame.month == month) & (frame.year == src_year)]
    if h.empty:
        return src_year, None
    ghi_ref = rm["ghi_wh_m2"].astype(float).sum() / 1000
    return src_year, {
        "db": h.db.mean() - rm["dry_bulb_c"].astype(float).mean(),
        "dp": h.dp.mean() - rm["dew_point_c"].astype(float).mean(),
        "ghi_pct": 100 * (h.ghi.sum() / 1000 - ghi_ref) / ghi_ref,
    }


@pytest.mark.parametrize(
    ("station", "month", "year", "exp"),
    [
        ("chicago", 4, None, {"db": 0.09, "dp": -0.36, "ghi_pct": -5.2}),
        ("chicago", 2, 2011, {"ghi_pct": -26.3}),
        ("chicago", 5, None, {"db": 0.38}),
        ("frankfurt", 1, 2016, {"db": -0.14}),
        ("frankfurt", 3, 2020, {"db": -0.62}),
        ("frankfurt", 7, 2014, {"db": -1.00}),
    ],
)
def test_ac2_same_year_deltas_recomputed(station, month, year, exp):
    src_year, d = _same_year_delta(station, month)
    if year is not None:
        assert src_year == year
    assert d is not None
    for k, v in exp.items():
        assert d[k] == pytest.approx(v, abs=0.06 if k != "ghi_pct" else 0.1)


@pytest.mark.parametrize(("station", "month"), [("chicago", 3), ("chicago", 8)])
def test_ac2_months_with_source_year_outside_history_not_comparable(station, month):
    src_year, d = _same_year_delta(station, month)
    assert src_year not in YEARS
    assert d is None


def test_ac2_chicago_only_ghi_feb_outside_tolerance_and_counts():
    """Chicago: 10 of 12 comparable; GHI +-15 % fails only in Feb; DB/DP within tolerance."""
    ext = _ext()
    frame, _, _ = _history("chicago")
    ref = _tmyx(ext, "chicago")
    comparable, ghi_bad = 0, []
    for m in range(1, 13):
        _, d = _same_year_delta("chicago", m)
        if d is None:
            continue
        comparable += 1
        if abs(d["ghi_pct"]) > 15:
            ghi_bad.append(m)
    assert comparable == 10
    assert ghi_bad == [2]
    assert len(ref) == 8760 and len(frame) > 0


def test_ac2_not_comparable_total_is_8_of_36():
    n = 0
    for st in IDS:
        for m in range(1, 13):
            _, d = _same_year_delta(st, m)
            n += d is None
    assert n == 8


@pytest.mark.parametrize(
    ("station", "centroid_min", "days"),
    [("chicago", -2.0, 1332), ("frankfurt", 1.6, 438), ("singapore", 3.5, 27)],
)
def test_ac7_centroid_recomputed(station, centroid_min, days):
    """Clear day: daily GHI >= 0.65 x daily ETR; centroid of GHI minus centroid of ETR."""
    frame, _, _ = _history(station)
    f = frame.dropna(subset=["ghi", "etr"])
    offs = []
    for _, g in f.groupby(["year", "month", "day"]):
        if len(g) != 24 or g.etr.sum() <= 0:
            continue
        if g.ghi.sum() < 0.65 * g.etr.sum() or g.ghi.sum() <= 0:
            continue
        t = g.hour.to_numpy(float) - 0.5
        offs.append(
            60
            * (
                (g.ghi.to_numpy() * t).sum() / g.ghi.sum()
                - (g.etr.to_numpy() * t).sum() / g.etr.sum()
            )
        )
    assert len(offs) == days
    assert len(offs) >= 20
    mean = float(np.mean(offs))
    assert mean == pytest.approx(centroid_min, abs=0.06)
    assert abs(mean) <= 10


def test_env_file_is_gitignored(tmp_path):
    r = subprocess.run(
        ["git", "check-ignore", "-v", ".env"], cwd=ROOT, capture_output=True, text=True
    )
    assert r.returncode == 0
    assert ".gitignore" in r.stdout


def test_ac1_spot_check_20_random_chicago_hours_per_variable():
    """20 random observed hours per variable, from the raw GHCNh cache plus ``regularise``.

    This is the pipeline's own regularisation run a second time: it checks that QC, fill and
    the EPW writer keep the regularised observations, not the regulariser itself.
    """
    import pandas as pd

    from meteoman import timegrid
    from meteoman.preprocess.regularise import regularise
    from meteoman.products import common
    from meteoman.sources import ghcnh as ghcnh_mod
    from meteoman.stations.restrictions import remove_restricted

    ext = _ext()
    reg = _registry(ext)
    year = 2022
    amy = _epw(
        next(
            p
            for p in sorted((ext / "validation" / RUN / "chicago" / "amy").glob("*.epw"))
            if not p.name.startswith(".")
        )
    )
    req = {
        "product": "amy",
        "location": {"station_id": IDS["chicago"]},
        "period": {"start": f"{year}-01-01", "end": f"{year}-12-31"},
    }
    site, _ = common.resolve_site(req, reg, [year])
    grid = timegrid.lst_grid(f"{year}-01-01", f"{year}-12-31", site.tz_offset_h)
    adapter = reg.station
    wanted = timegrid.utc_years_needed(
        range(year, year + 1), site.tz_offset_h, keyed_by="valid_time", margin_h=0.5
    )
    frames = [adapter.fetch_year(site, y, adapter.variables).frame for y in wanted]
    reports = pd.concat(frames, ignore_index=True)
    codes = [c for c in reports.columns if c.endswith(ghcnh_mod.SOURCE_CODE_SUFFIX)]
    reports = remove_restricted(reports, site.station_id).drop(columns=codes)
    rg = regularise(reports, grid, source=adapter.name)
    # what the product kept (flag 0 = observed after QC)
    import datetime as dt

    hist = _build_history(
        site,
        range(year, year + 1),
        "station",
        reg,
        common.processing_options({}),
        None,
        period=(dt.date(year, 1, 1), dt.date(year, 12, 31)),
    )
    steps = {
        "dry_bulb_c": 0.1,
        "dew_point_c": 0.1,
        "station_pressure_pa": 1.0,
        "wind_speed_ms": 0.1,
        "wind_dir_deg": 1.0,
        "total_sky_cover_tenths": 1.0,
        "opaque_sky_cover_tenths": 1.0,
        "visibility_km": 0.1,
        "ceiling_height_m": 1.0,
        "precip_mm": 0.1,
        "snow_depth_cm": 1.0,
    }
    rng = np.random.default_rng(20261211)
    assert len(amy) == len(grid)
    for col, step in steps.items():
        r_val = rg.data.values[col].to_numpy(float)
        if col == "ceiling_height_m":
            r_val = np.where(r_val >= 22000.0, 77777.0, r_val)
        ok = (
            (rg.data.flags[col].to_numpy() == 0)
            & (hist.data.flags[col].to_numpy() == 0)
            & np.isfinite(r_val)
        )
        idx = np.flatnonzero(ok)
        assert len(idx) >= 20, col
        pick = rng.choice(idx, 20, replace=False)
        diff = np.abs(amy[col].to_numpy(float)[pick] - r_val[pick])
        if col == "wind_dir_deg":
            diff = np.minimum(diff, 360.0 - diff)
        assert (diff <= step / 2 + 1e-6).all(), (col, diff.max())
