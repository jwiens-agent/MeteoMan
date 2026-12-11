"""EnergyPlus acceptance of the T24 DDY products (PLAN T24).

The DDY of the fake-source history run, and the DDY of a very cold synthetic site whose heating
enthalpy days fall below 0 J/kg (re-encoded as ``HumidityRatio``, option A), go through
``scripts/eplus_check.py``. These need EnergyPlus 26.2 in ``ENERGYPLUS_DIR`` and skip with a
message naming the variable otherwise; CI runs them with ``uv run pytest -m eplus``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import test_energyplus as te
from support.synth import CHICAGO, make_registry

from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.ddy import DdyFile, ddy_text
from meteoman.design.days import build_design_days
from meteoman.design.stats import compute_design_stats
from meteoman.epw import from_hourly, write_epw
from meteoman.products.ddy import run_ddy

chk = te.chk
needs_eplus = pytest.mark.eplus


@pytest.fixture(scope="module")
def eplus_dir() -> str:
    path = os.environ.get(chk.ENV_VAR)
    if not path:
        pytest.skip(f"{chk.ENV_VAR} is not set: point it at an EnergyPlus 26.2 install to run this")
    if not (Path(path) / "energyplus").is_file():
        pytest.skip(f"{chk.ENV_VAR}={path} has no energyplus executable")
    return path


@pytest.fixture(scope="module")
def epw_path(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("t24epw") / "synthetic.epw"
    write_epw(from_hourly(te.SITE, te.synthetic_hourly(), comments=("T24", "synthetic")), path)
    return path


@pytest.fixture(scope="module")
def history_ddy(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("t24hist")
    (tmp / "jobs").mkdir()
    settings = Settings(data_dir=tmp, cache_dir=tmp / "cache", jobs_dir=tmp / "jobs")
    req = {
        "product": "ddy",
        "location": {
            "lat": CHICAGO.lat,
            "lon": CHICAGO.lon,
            "elevation_m": CHICAGO.elevation_m,
            "tz_offset_h": CHICAGO.tz_offset_h,
            "name": CHICAGO.name,
        },
        "period": {"start_year": 2021, "end_year": 2023},
    }
    res = run_ddy(req, make_registry(), settings, out_dir=tmp / "jobs", job_id="eplus")
    return next(p for p in res.files if p.suffix == ".ddy")


@pytest.fixture(scope="module")
def cold_ddy(tmp_path_factory) -> Path:
    """A site 45 K colder than the synthetic one: heating enthalpy days have h < 0."""
    hourly = te.synthetic_hourly()
    hourly.values[v.DRY_BULB] = hourly.values[v.DRY_BULB] - 45.0
    hourly.values[v.DEW_POINT] = hourly.values[v.DEW_POINT] - 45.0
    stats = compute_design_stats(hourly, te.SITE.tz_offset_h)
    days = build_design_days(stats, te.SITE)
    path = tmp_path_factory.mktemp("t24cold") / "cold.ddy"
    path.write_text(ddy_text(DdyFile(te.SITE, days)), encoding="utf-8")
    return path


def test_cold_site_has_negative_enthalpy_days_written_as_humidity_ratio(cold_ddy):
    text = cold_ddy.read_text(encoding="utf-8")
    assert "Original enthalpy: -" in text
    assert "HumidityRatio," in text
    assert text.count("SizingPeriod:DesignDay,") == 120
    assert "MeteoMan Jan Heating Enthalpy 99.6% MCDB" in text  # the name is kept


@needs_eplus
def test_history_ddy_runs_without_severe_errors(history_ddy, epw_path, eplus_dir, tmp_path):
    results = chk.run_check(epw_path, history_ddy, eplus_dir, tmp_path)
    report = chk.summary(results)
    for r in results:
        assert r.severe == [] and r.fatal == [], report
        assert r.completed and r.returncode == 0, report


@needs_eplus
def test_cold_site_ddy_with_negative_enthalpy_runs(cold_ddy, epw_path, eplus_dir, tmp_path):
    results = chk.run_check(epw_path, cold_ddy, eplus_dir, tmp_path)
    report = chk.summary(results)
    for r in results:
        assert r.severe == [] and r.fatal == [], report
        assert r.completed and r.returncode == 0, report


@needs_eplus
def test_script_accepts_the_history_ddy(history_ddy, epw_path, eplus_dir, monkeypatch, capsys):
    monkeypatch.setenv(chk.ENV_VAR, eplus_dir)
    assert chk.main([str(epw_path), str(history_ddy)]) == 0
    assert "FAILED" not in capsys.readouterr().out
