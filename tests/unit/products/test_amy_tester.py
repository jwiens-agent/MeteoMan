"""Tester cases for the AMY product: own date ranges on the offline fakes (no network)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from support.synth import CHICAGO, make_registry

from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.epw import fields as f
from meteoman.epw.reader import read_epw_file
from meteoman.products import RequestError, run_amy
from meteoman.report.model import Report

CORE = (v.DRY_BULB, v.DEW_POINT, v.REL_HUMIDITY, v.PRESSURE, v.WIND_SPEED, v.GHI, v.DNI, v.DHI)


def _settings(tmp: Path) -> Settings:
    (tmp / "jobs").mkdir(exist_ok=True)
    return Settings(data_dir=tmp, cache_dir=tmp / "cache", jobs_dir=tmp / "jobs")


def _req(start: str, end: str, tz: float = CHICAGO.tz_offset_h, **extra) -> dict:
    return {
        "product": "amy",
        "location": {
            "lat": CHICAGO.lat,
            "lon": CHICAGO.lon,
            "elevation_m": CHICAGO.elevation_m,
            "tz_offset_h": tz,
            "name": CHICAGO.name,
        },
        "period": {"start": start, "end": end},
        **extra,
    }


def _run(tmp: Path, req: dict, job: str = "j"):
    return run_amy(req, make_registry(), _settings(tmp), out_dir=tmp / "jobs", job_id=job)


def test_leap_february_full_month(tmp_path):
    res = _run(tmp_path, _req("2024-02-01", "2024-02-29"))
    assert len(res.files) == 1 and res.bundle is None
    epw = read_epw_file(res.files[0])
    assert len(epw.data) == 29 * 24
    assert epw.header.leap_year_observed is True
    (p,) = epw.header.data_periods
    assert p.start == (2, 1) and p.end == (2, 29)
    assert epw.data[f.DAY].iloc[-1] == 29 and epw.data[f.HOUR].iloc[-1] == 24


def test_non_leap_february_flag_no(tmp_path):
    res = _run(tmp_path, _req("2023-02-01", "2023-02-28"))
    epw = read_epw_file(res.files[0])
    assert len(epw.data) == 28 * 24
    assert epw.header.leap_year_observed is False
    assert epw.header.data_periods[0].end == (2, 28)


def test_single_partial_month_no_zip(tmp_path):
    res = _run(tmp_path, _req("2023-06-01", "2023-06-30"))
    assert len(res.files) == 1 and res.bundle is None
    epw = read_epw_file(res.files[0])
    assert len(epw.data) == 30 * 24
    assert set(epw.data[f.MONTH]) == {6}
    assert not epw.data[v.DRY_BULB].isna().any()


@pytest.mark.parametrize("tz", [-6.0, -10.0, 9.5])
def test_year_crossing_at_offsets(tmp_path, tz):
    res = _run(tmp_path, _req("2023-12-30", "2024-01-02", tz=tz), job=f"x{tz}")
    assert [p.name[-8:] for p in res.files] == ["2023.epw", "2024.epw"]
    a, b = (read_epw_file(p) for p in res.files)
    assert len(a.data) == 48 and len(b.data) == 48
    assert a.data[f.MONTH].iloc[-1] == 12 and a.data[f.DAY].iloc[-1] == 31
    assert a.data[f.HOUR].iloc[-1] == 24
    assert b.data[f.MONTH].iloc[0] == 1 and b.data[f.DAY].iloc[0] == 1
    assert b.data[f.HOUR].iloc[0] == 1
    assert a.header.leap_year_observed is False and b.header.leap_year_observed is True
    assert a.header.data_periods[0].start == (12, 30)
    assert b.header.data_periods[0].end == (1, 2)
    assert a.header.location.time_zone == tz
    assert res.bundle is not None
    with zipfile.ZipFile(res.bundle) as z:
        assert {"report.json", "report.md"} <= set(z.namelist())


def test_full_year_8760_core_complete(tmp_path):
    res = _run(tmp_path, _req("2023-01-01", "2023-12-31"))
    epw = read_epw_file(res.files[0])
    assert len(epw.data) == 8760
    for col in CORE:
        assert not epw.data[col].isna().any(), col


def test_report_request_verbatim_and_mode(tmp_path):
    req = _req("2023-06-01", "2023-06-30")
    res = _run(tmp_path, req)
    rep = Report.model_validate(json.loads(res.report_json.read_text()))
    assert rep.job.request == req
    assert rep.mode == "reanalysis"
    assert len(rep.outputs) == 1


@pytest.mark.parametrize(
    "start,end",
    [("2023-06-30", "2023-06-01"), ("2023-13-01", "2023-12-31"), ("1990-01-01", "2023-12-31")],
)
def test_bad_periods_raise_request_error(tmp_path, start, end):
    with pytest.raises(RequestError):
        _run(tmp_path, _req(start, end))
