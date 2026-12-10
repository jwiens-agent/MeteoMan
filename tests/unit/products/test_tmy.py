"""TMY product on the offline fakes (PLAN T22). No test here reaches the network."""

from __future__ import annotations

import calendar
import json
from pathlib import Path

import numpy as np
import pytest
from support.synth import CHICAGO, make_registry

from meteoman.core.config import Settings
from meteoman.epw import fields as f
from meteoman.epw.reader import read_epw_file
from meteoman.products import RequestError
from meteoman.products.tmy import (
    FEW_YEARS_LIMIT,
    RequestRejected,
    run_tmy,
)
from meteoman.report.codes import CODES
from meteoman.report.model import Report

LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": CHICAGO.name,
}


def _request(first: int, last: int, **extra) -> dict:
    return {
        "product": "tmy",
        "location": dict(LOCATION),
        "period": {"start_year": first, "end_year": last},
        **extra,
    }


def _settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=tmp_path / "jobs")


def _run(tmp_path: Path, request: dict, registry=None, job_id: str = "t1"):
    (tmp_path / "jobs").mkdir(exist_ok=True)
    return run_tmy(
        request,
        registry or make_registry(),
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
        job_id=job_id,
    )


@pytest.fixture(scope="module")
def six_year_run(tmp_path_factory):
    """2019-2024 (two leap years), reanalysis mode of the fakes; computed once."""
    tmp = tmp_path_factory.mktemp("tmy6")
    req = _request(2019, 2024)
    return req, _run(tmp, req)


# --- acceptance: 8760 rows, years in COMMENTS 2 and the report --------------------------------


def test_8760_rows_with_leap_years_in_the_range(six_year_run):
    _, res = six_year_run
    (path,) = res.files
    epw = read_epw_file(path)  # read_epw_file validates
    assert len(epw.data) == 8760
    assert epw.header.leap_year_observed is False
    assert not ((epw.data[f.MONTH] == 2) & (epw.data[f.DAY] == 29)).any()
    assert res.bundle is None  # a single file is not zipped
    assert path.name == "MeteoMan_TMY_N41.98_W087.91_2019-2024.epw"


def test_year_column_is_each_months_source_year_and_matches_comments_and_report(six_year_run):
    _, res = six_year_run
    epw = read_epw_file(res.files[0])
    by_month = {int(m): sorted(set(g[f.YEAR])) for m, g in epw.data.groupby(f.MONTH)}
    assert all(len(ys) == 1 for ys in by_month.values())
    chosen = {m: ys[0] for m, ys in by_month.items()}
    assert set(chosen.values()) <= set(range(2019, 2025))
    c2 = epw.header.comments_2
    for m, y in chosen.items():
        assert f"{calendar.month_abbr[m]} {y}" in c2
    assert {t.month: t.source_year for t in res.report.tmy.months} == chosen
    assert res.report.tmy.year_range == (2019, 2024)
    md = res.report_md.read_text(encoding="utf-8")
    assert "Typical meteorological year" in md and "Source year" in md


def test_data_period_is_named_tmy_and_covers_the_whole_year(six_year_run):
    _, res = six_year_run
    (period,) = read_epw_file(res.files[0]).header.data_periods
    assert period.name == "TMY" and period.start == (1, 1) and period.end == (12, 31)


def test_comments_hold_attributions_smoothing_note_and_usable_years(six_year_run):
    _, res = six_year_run
    h = read_epw_file(res.files[0]).header
    assert "Copernicus" in h.comments_1
    assert "Prediction Of Worldwide Energy Resources" in h.comments_1
    assert "Mode: reanalysis." in h.comments_2
    assert "smoothed" in h.comments_2 and "Feb 29 removed" in h.comments_2
    assert "Usable years: 6 of 6." in h.comments_2


def test_ground_temperatures_present(six_year_run):
    _, res = six_year_run
    layers = read_epw_file(res.files[0]).header.ground_temperatures
    assert [layer.depth_m for layer in layers] == [0.5, 2.0, 4.0]


def test_values_are_in_range_and_no_core_nan(six_year_run):
    _, res = six_year_run
    data = read_epw_file(res.files[0]).data
    from meteoman.core import variables as v

    core = [v.DRY_BULB, v.DEW_POINT, v.REL_HUMIDITY, v.PRESSURE, v.WIND_SPEED, v.GHI, v.DNI]
    assert not data[core].isna().any().any()
    assert (data[v.DEW_POINT] <= data[v.DRY_BULB] + 0.05).all()


# --- acceptance: report contract -------------------------------------------------------------


def test_report_follows_the_t19_contract(six_year_run):
    req, res = six_year_run
    on_disk = json.loads(res.report_json.read_text(encoding="utf-8"))
    assert on_disk["job"]["request"] == req  # verbatim
    assert on_disk["job"]["product"] == "tmy" and on_disk["job"]["job_id"] == "t1"
    assert on_disk["mode"] == "reanalysis"  # the effective mode
    assert Report.model_validate(on_disk) == res.report
    assert [o["name"] for o in on_disk["outputs"]] == [p.name for p in res.files]
    assert all(len(o["sha256"]) == 64 for o in on_disk["outputs"])
    assert all(w["code"] in CODES for w in on_disk["warnings"])
    assert {s["key"] for s in on_disk["sources"]} >= {"era5", "power"}
    assert "Contains modified Copernicus Climate Change Service information" in (
        res.report_md.read_text(encoding="utf-8")
    )
    assert res.report.tmy.smoothing and "solar not smoothed" in res.report.tmy.smoothing


def test_reanalysis_run_leaves_month_exclusion_out_of_report_and_comments(six_year_run):
    _, res = six_year_run
    assert "MONTH_EXCLUDED" not in [w.code for w in res.report.warnings]
    assert res.report.excluded_months == []
    assert "MONTH_EXCLUDED" not in read_epw_file(res.files[0]).header.comments_2
    assert len(res.report.warnings) < 5  # readable: not one line per month and year


# --- acceptance: year range ------------------------------------------------------------------


def test_two_year_range_is_rejected_with_a_clear_message(tmp_path):
    with pytest.raises(RequestRejected, match=r"at least 3 years.*2020-2021 has 2"):
        _run(tmp_path, _request(2020, 2021))


def test_request_rejected_is_a_request_error():
    assert issubclass(RequestRejected, RequestError)


def test_single_year_is_rejected_before_any_source_is_called(tmp_path):
    registry = make_registry()
    with pytest.raises(RequestRejected):
        _run(tmp_path, _request(2022, 2022), registry)
    assert registry.reanalysis.calls == []


def test_five_year_range_warns_few_years_and_ten_years_does_not(tmp_path):
    five = _run(tmp_path, _request(2019, 2023), job_id="five")
    assert "FEW_YEARS" in [w.code for w in five.report.warnings]
    assert "FEW_YEARS" in [w["code"] for w in five.warnings]
    assert "FEW_YEARS" in read_epw_file(five.files[0]).header.comments_2
    assert "FEW_YEARS" in five.report_md.read_text(encoding="utf-8")
    assert len(read_epw_file(five.files[0]).data) == 8760

    ten = _run(tmp_path, _request(2012, 2012 + FEW_YEARS_LIMIT - 1), job_id="ten")
    assert "FEW_YEARS" not in [w.code for w in ten.report.warnings]
    assert len(read_epw_file(ten.files[0]).data) == 8760
    assert ten.report.tmy.year_range == (2012, 2021)


def test_exactly_three_years_is_accepted(tmp_path):
    res = _run(tmp_path, _request(2019, 2021))
    assert len(read_epw_file(res.files[0]).data) == 8760
    assert "FEW_YEARS" in [w.code for w in res.report.warnings]


# --- request validation ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "period,message",
    [
        (None, "period is missing"),
        ({"start": "2020-01-01", "end": "2022-12-31"}, "start_year and end_year"),
        ({"start_year": 2022, "end_year": 2020}, "before"),
        ({"start_year": 1980, "end_year": 2025}, "at most 40"),
    ],
)
def test_bad_period_is_a_request_error(tmp_path, period, message):
    req = _request(2019, 2023)
    if period is None:
        del req["period"]
    else:
        req["period"] = period
    with pytest.raises(RequestError, match=message):
        _run(tmp_path, req)


def test_bad_weights_are_a_request_error(tmp_path):
    req = _request(2019, 2021, options={"tmy_weights": {"ghi": 1.0}})
    with pytest.raises(RequestError, match="tmy_weights"):
        _run(tmp_path, req)


def test_custom_weights_are_used(tmp_path):
    w = dict.fromkeys(
        ("db_max", "db_min", "dp_max", "dp_min", "dp_mean", "ws_max", "ws_mean", "ghi", "dni"), 0.0
    )
    w["db_mean"] = 1.0
    res = _run(tmp_path, _request(2019, 2021, options={"tmy_weights": w}))
    assert len(res.report.tmy.months) == 12


# --- station mode: month exclusion -----------------------------------------------------------


def _station_request(first: int, last: int) -> dict:
    return {
        "product": "tmy",
        "location": {"station_id": "USW00094846", "tz_offset_h": -6.0},
        "mode": "station",
        "period": {"start_year": first, "end_year": last},
    }


def test_station_mode_excluded_month_is_never_chosen_and_is_reported_once(tmp_path):
    registry = make_registry(gaps=[("2021-03-01", "2021-03-25")])  # most of Mar 2021 filled
    res = _run(tmp_path, _station_request(2019, 2023), registry)
    assert res.report.mode == "station"
    assert [(e.year, e.month) for e in res.report.excluded_months] == [(2021, 3)]
    assert {t.month: t.source_year for t in res.report.tmy.months}[3] != 2021
    excl = [w for w in res.report.warnings if w.code == "MONTH_EXCLUDED"]
    assert len(excl) == 1 and "2021-03" in excl[0].message
    c2 = read_epw_file(res.files[0]).header.comments_2
    assert c2.count("MONTH_EXCLUDED") == 1
    assert "Months excluded from the selection: 1." in c2


def test_station_mode_with_too_few_usable_years_is_rejected(tmp_path):
    registry = make_registry(gaps=[("2021-01-01", "2022-01-01")])  # all of 2021 is filled
    with pytest.raises(RequestRejected, match=r"Only 2 usable year"):
        _run(tmp_path, _station_request(2020, 2022), registry)


def test_report_values_are_finite(six_year_run):
    _, res = six_year_run
    text = res.report_json.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    assert np.isfinite([res.report.site.lat, res.report.site.lon]).all()
