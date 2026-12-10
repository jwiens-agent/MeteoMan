"""Tester cases for the TMY product: own ranges on the offline fakes (no network)."""

from __future__ import annotations

import calendar
import json
from pathlib import Path

import pytest
from support.synth import CHICAGO, make_registry

from meteoman.core.config import Settings
from meteoman.epw import fields as f
from meteoman.epw.reader import read_epw_file
from meteoman.products import RequestError
from meteoman.products.tmy import RequestRejected, run_tmy
from meteoman.report.model import Report


def _req(first: int, last: int, **extra) -> dict:
    return {
        "product": "tmy",
        "location": {
            "lat": CHICAGO.lat,
            "lon": CHICAGO.lon,
            "elevation_m": CHICAGO.elevation_m,
            "tz_offset_h": CHICAGO.tz_offset_h,
            "name": CHICAGO.name,
        },
        "period": {"start_year": first, "end_year": last},
        **extra,
    }


def _run(tmp: Path, req: dict):
    (tmp / "jobs").mkdir(exist_ok=True)
    s = Settings(data_dir=tmp, cache_dir=tmp / "cache", jobs_dir=tmp / "jobs")
    return run_tmy(req, make_registry(), s, out_dir=tmp / "jobs", job_id="tt")


def _codes(res) -> set[str]:
    doc = json.loads(res.report_json.read_text(encoding="utf-8"))
    return {w["code"] for w in doc["warnings"]}


def _chosen(epw) -> dict[int, int]:
    out = {}
    for m, g in epw.data.groupby(f.MONTH):
        ys = set(g[f.YEAR])
        assert len(ys) == 1
        out[int(m)] = int(ys.pop())
    return out


@pytest.mark.parametrize(
    ("first", "last", "few"),
    [(2016, 2024, True), (2012, 2021, False), (2019, 2021, True), (2000, 2011, False)],
)
def test_ranges_with_leap_years_give_8760_rows(tmp_path, first, last, few):
    res = _run(tmp_path, _req(first, last))
    epw = read_epw_file(res.files[0])
    assert len(epw.data) == 8760
    assert not ((epw.data[f.MONTH] == 2) & (epw.data[f.DAY] == 29)).any()
    chosen = _chosen(epw)
    assert set(chosen.values()) <= set(range(first, last + 1))
    for m, y in chosen.items():
        assert f"{calendar.month_abbr[m]} {y}" in epw.header.comments_2
    assert {t.month: t.source_year for t in res.report.tmy.months} == chosen
    assert ("FEW_YEARS" in _codes(res)) is few


def test_two_year_range_is_rejected_with_message(tmp_path):
    with pytest.raises(RequestRejected, match="3 years"):
        _run(tmp_path, _req(2022, 2023))


def test_five_year_range_warns_few_years_everywhere(tmp_path):
    res = _run(tmp_path, _req(2019, 2023))
    assert "FEW_YEARS" in _codes(res)
    assert "FEW_YEARS" in {getattr(w, "code", None) or w["code"] for w in res.warnings}
    assert len(read_epw_file(res.files[0]).data) == 8760


def test_reanalysis_run_has_no_month_exclusion_noise(tmp_path):
    res = _run(tmp_path, _req(2014, 2023, mode="reanalysis"))
    assert "MONTH_EXCLUDED" not in _codes(res)
    assert res.report.mode == "reanalysis"
    assert res.report.excluded_months == []


def test_report_round_trips_and_request_is_verbatim(tmp_path):
    req = _req(2015, 2024)
    res = _run(tmp_path, req)
    doc = json.loads(res.report_json.read_text(encoding="utf-8"))
    assert doc["job"]["request"] == req
    assert Report.model_validate(doc) is not None


@pytest.mark.parametrize(
    "req",
    [
        _req(2024, 2020),
        _req(1980, 2030),
        {**_req(2015, 2024), "options": {"tmy_weights": {"x": 1}}},
    ],
)
def test_bad_requests_are_request_errors(tmp_path, req):
    with pytest.raises(RequestError):
        _run(tmp_path, req)
