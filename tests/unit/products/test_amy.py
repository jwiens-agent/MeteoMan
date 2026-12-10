"""AMY product on the offline fakes (PLAN T20). No test here reaches the network."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
from support.synth import CHICAGO, make_registry

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.core.model import Site
from meteoman.epw import fields as f
from meteoman.epw.build import local_fields
from meteoman.epw.reader import read_epw_file
from meteoman.preprocess.regularise import regularise
from meteoman.products import RequestError, run_amy
from meteoman.products.common import (
    effective_mode,
    epw_name,
    site_id,
    source_key,
    write_bundle,
)
from meteoman.report.model import Report
from meteoman.sources.fake import FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry

LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": CHICAGO.name,
}
OHARE = Site(41.9603, -87.9317, 204.8, -6.0, "CHICAGO OHARE INTL AP", station_id="USW00094846")
CORE = (v.DRY_BULB, v.DEW_POINT, v.REL_HUMIDITY, v.PRESSURE, v.WIND_SPEED, v.GHI, v.DNI, v.DHI)


def _request(start: str, end: str, **extra) -> dict:
    return {
        "product": "amy",
        "location": dict(LOCATION),
        "period": {"start": start, "end": end},
        **extra,
    }


def _station_request(start: str, end: str) -> dict:
    loc = {"station_id": "USW00094846", "tz_offset_h": -6.0}
    return {
        "product": "amy",
        "location": loc,
        "mode": "station",
        "period": {"start": start, "end": end},
    }


def _settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=tmp_path / "jobs")


@pytest.fixture(scope="module")
def two_year_run(tmp_path_factory):
    """2023-03-15 .. 2024-02-10 in the reanalysis mode of the fakes (computed once)."""
    tmp = tmp_path_factory.mktemp("amy")
    (tmp / "jobs").mkdir()
    req = _request("2023-03-15", "2024-02-10")
    res = run_amy(req, make_registry(), _settings(tmp), out_dir=tmp / "jobs", job_id="j1")
    return req, res


# --- acceptance: partial years, leap flag, report and zip ----------------------------------


def test_two_epws_report_and_zip(two_year_run):
    req, res = two_year_run
    assert [p.name for p in res.files] == [
        "MeteoMan_AMY_N41.98_W087.91_2023.epw",
        "MeteoMan_AMY_N41.98_W087.91_2024.epw",
    ]
    assert res.bundle is not None and res.bundle.suffix == ".zip"
    with zipfile.ZipFile(res.bundle) as z:
        assert sorted(z.namelist()) == sorted(
            [p.name for p in res.files] + ["report.json", "report.md"]
        )
        assert z.testzip() is None
    assert res.report_json.is_file() and res.report_md.is_file()


def test_partial_years_data_periods_and_leap_flag(two_year_run):
    _, res = two_year_run
    a, b = (read_epw_file(p) for p in res.files)
    (pa,), (pb,) = a.header.data_periods, b.header.data_periods
    assert pa.start == (3, 15) and pa.end == (12, 31)
    assert pb.start == (1, 1) and pb.end == (2, 10)
    assert pa.start_weekday == "Wednesday"  # 2023-03-15
    assert pb.start_weekday == "Monday"  # 2024-01-01
    assert a.header.leap_year_observed is False
    assert b.header.leap_year_observed is True  # 2024 is a leap year, Feb 29 not in the data
    assert len(a.data) == (365 - 31 - 28 - 14) * 24  # 15 Mar .. 31 Dec
    assert len(b.data) == (31 + 10) * 24
    assert a.data[f.MONTH].iloc[0] == 3 and a.data[f.DAY].iloc[0] == 15
    assert a.data[f.HOUR].iloc[0] == 1
    assert b.data[f.MONTH].iloc[-1] == 2 and b.data[f.DAY].iloc[-1] == 10
    assert b.data[f.HOUR].iloc[-1] == 24


def test_comments_hold_all_attributions(two_year_run):
    _, res = two_year_run
    epw = read_epw_file(res.files[0])
    c1 = epw.header.comments_1
    assert "Contains modified Copernicus Climate Change Service information 2023" in c1
    assert "Prediction Of Worldwide Energy Resources" in c1  # NASA POWER acknowledgement
    assert "POWER Project's Hourly" in c1  # NASA POWER citation
    assert "10.24381/1cf1ad76" in c1  # ERA5 citation
    assert "Mode: reanalysis." in epw.header.comments_2
    assert "2023-03-15 to 2023-12-31" in epw.header.comments_2
    assert "2024-01-01 to 2024-02-10" in read_epw_file(res.files[1]).header.comments_2


def test_ground_temperatures_present(two_year_run):
    _, res = two_year_run
    layers = read_epw_file(res.files[0]).header.ground_temperatures
    assert [layer.depth_m for layer in layers] == [0.5, 2.0, 4.0]


# --- acceptance: report contract -------------------------------------------------------------


def test_report_contract(two_year_run):
    req, res = two_year_run
    on_disk = json.loads(res.report_json.read_text(encoding="utf-8"))
    assert on_disk["job"]["request"] == req  # verbatim
    assert on_disk["job"]["product"] == "amy" and on_disk["job"]["job_id"] == "j1"
    assert on_disk["mode"] == "reanalysis"
    assert Report.model_validate(on_disk) == res.report
    assert {s["key"] for s in on_disk["sources"]} >= {"era5", "power"}
    names = [o["name"] for o in on_disk["outputs"]]
    assert names == [p.name for p in res.files]
    assert all(len(o["sha256"]) == 64 for o in on_disk["outputs"])
    md = res.report_md.read_text(encoding="utf-8")
    assert "Contains modified Copernicus Climate Change Service information" in md


def test_report_fill_counts_cover_only_the_requested_days(two_year_run):
    _, res = two_year_run
    months = {(s.year, s.month) for s in res.report.fill}
    assert (2023, 1) not in months and (2023, 2) not in months
    assert all((y, m) >= (2023, 3) and (y, m) <= (2024, 2) for y, m in months)
    assert res.report.solar.years  # solar source per UTC year


def test_station_run_fill_counts_and_qc_cover_only_the_delivered_days(tmp_path):
    """T20 m4: a January outage must not show in a June request (fails on whole history)."""
    (tmp_path / "jobs").mkdir()
    registry = make_registry(gaps=[("2023-01-10", "2023-01-12")])
    res = run_amy(
        _station_request("2023-06-01", "2023-06-30"),
        registry,
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )
    assert all((s.year, s.month) == (2023, 6) for s in res.report.fill)
    assert res.report.qc and all(q.n_values <= 30 * 24 for q in res.report.qc)
    assert max(q.n_values for q in res.report.qc) == 30 * 24


def test_comments_hold_the_ghcnh_and_timezonefinder_attributions(tmp_path):
    """T20 m3: every source of the report is acknowledged in COMMENTS 1 of every file."""
    (tmp_path / "jobs").mkdir()
    req = _station_request("2023-06-01", "2023-06-30")
    del req["location"]["tz_offset_h"]  # the time zone is derived from the coordinates
    res = run_amy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")
    keys = {s.key for s in res.report.sources}
    assert {"ghcnh", "timezonefinder"} <= keys
    for path in res.files:
        c1 = read_epw_file(path).header.comments_1
        for s in res.report.sources:
            assert s.attribution.replace(",", ";") in c1


def test_report_lists_station_mode_fill_counts_and_warnings(tmp_path):
    (tmp_path / "jobs").mkdir()
    req = _station_request("2023-06-01", "2023-06-30")
    # a station with a long outage and no ERA5 key: wind direction etc. stay missing
    registry = make_registry(gaps=[("2023-06-10", "2023-06-12")])
    res = run_amy(req, registry, _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert res.report.mode == "station"
    fills = [s for s in res.report.fill if s.filled_reanalysis]
    assert fills and all((s.year, s.month) == (2023, 6) for s in fills)
    interp_or_fill = sum(s.interpolated + s.filled_reanalysis for s in res.report.fill)
    assert interp_or_fill > 0
    assert res.files and res.bundle is None  # a single file is not zipped


class _HoleySolar(FakeSolarAdapter):
    """POWER with single missing GHI hours (not filled by the pipeline, D11), on 2023-06-03/07."""

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        idx = data.frame.index
        rows = [
            i for i, t in enumerate(idx) if (t.month, t.day, t.hour) in {(6, 3, 12), (6, 7, 12)}
        ]
        assert len(rows) == 2 or year != 2023
        data.frame.iloc[rows, data.frame.columns.get_loc(v.GHI)] = np.nan
        return data


def test_gaps_unfilled_warning_is_scoped_to_the_delivered_rows(tmp_path):
    """T20 m1: the history spans the whole year, the warning follows the delivered days."""
    (tmp_path / "jobs").mkdir()
    registry = SourceRegistry.fakes(station=FakeStationAdapter(), solar=_HoleySolar())
    inside = run_amy(
        _station_request("2023-06-01", "2023-06-30"),
        registry,
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )
    msgs = [w.message for w in inside.report.warnings if w.code == "GAPS_UNFILLED"]
    assert len(msgs) == 1 and msgs[0].startswith("ghi_wh_m2: 2 hour(s)")
    outside = run_amy(
        _station_request("2023-01-01", "2023-01-31"),
        registry,
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )
    assert "GAPS_UNFILLED" not in [w.code for w in outside.report.warnings]


def test_gaps_unfilled_warning_reaches_the_report(tmp_path):
    (tmp_path / "jobs").mkdir()
    registry = SourceRegistry.fakes(station=FakeStationAdapter(), solar=_HoleySolar())
    req = _station_request("2023-05-25", "2023-06-30")
    res = run_amy(req, registry, _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert "GAPS_UNFILLED" in [w.code for w in res.report.warnings]
    assert any(w["code"] == "GAPS_UNFILLED" for w in res.warnings)
    assert "GAPS_UNFILLED" in read_epw_file(res.files[0]).header.comments_2
    assert "GAPS_UNFILLED" in res.report_md.read_text(encoding="utf-8")


# --- acceptance: full year -------------------------------------------------------------------


def test_full_year_has_8760_rows_no_nan_and_observed_values_kept(tmp_path):
    (tmp_path / "jobs").mkdir()
    station = FakeStationAdapter()
    registry = SourceRegistry.fakes(station=station)
    req = _station_request("2023-01-01", "2023-12-31")
    res = run_amy(req, registry, _settings(tmp_path), out_dir=tmp_path / "jobs")
    (path,) = res.files
    assert res.bundle is None
    epw = read_epw_file(path)
    assert len(epw.data) == 8760
    assert not epw.data[list(CORE)].isna().any().any()
    assert epw.header.data_periods[0].start == (1, 1) and epw.header.data_periods[0].end == (12, 31)

    # values at OBSERVED hours equal the regularised source values at EPW precision
    grid = timegrid.lst_grid("2023-01-01", "2023-12-31", CHICAGO.tz_offset_h)
    raw = station.fetch_year(OHARE, 2023, station.variables).frame
    raw = raw.drop(columns=[c for c in raw if c.endswith("_source_code")])
    exp = regularise(raw, grid, source="fake-ghcnh").data
    observed = (exp.flags[v.DRY_BULB] == 0).to_numpy()
    assert observed.sum() > 1000
    want = exp.values[v.DRY_BULB].to_numpy()[observed]
    got = epw.data[v.DRY_BULB].to_numpy()[observed]
    assert np.allclose(got, np.round(want, 1), atol=1e-9)
    # the same holds for pressure (integer Pa in the EPW)
    want_p = exp.values[v.PRESSURE].to_numpy()
    obs_p = (exp.flags[v.PRESSURE] == 0).to_numpy() & np.isfinite(want_p)
    assert np.allclose(epw.data[v.PRESSURE].to_numpy()[obs_p], np.round(want_p[obs_p]))


def test_flags_string_marks_observed_hours(tmp_path):
    (tmp_path / "jobs").mkdir()
    registry = SourceRegistry.fakes(station=FakeStationAdapter())
    res = run_amy(
        _station_request("2023-01-01", "2023-12-31"),
        registry,
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )
    flags = read_epw_file(res.files[0]).data[f.DATA_FLAGS]
    assert (flags.str.len() == 44).all()
    assert flags.str.startswith("A").any()  # observed dry bulb or similar leading pair


# --- other date ranges and zones --------------------------------------------------------------


@pytest.mark.parametrize("tz", [-6.0, 9.5])
def test_year_crossing_at_two_offsets(tmp_path, tz):
    (tmp_path / "jobs").mkdir()
    loc = {**LOCATION, "tz_offset_h": tz}
    req = {
        "product": "amy",
        "location": loc,
        "period": {"start": "2023-12-30", "end": "2024-01-02"},
    }
    res = run_amy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")
    a, b = (read_epw_file(p) for p in res.files)
    assert len(a.data) == 2 * 24 and len(b.data) == 2 * 24
    assert a.data[f.DAY].iloc[0] == 30 and a.data[f.HOUR].iloc[0] == 1
    assert a.data[f.MONTH].iloc[-1] == 12 and a.data[f.DAY].iloc[-1] == 31
    assert a.data[f.HOUR].iloc[-1] == 24
    assert b.data[f.MONTH].iloc[0] == 1 and b.data[f.DAY].iloc[0] == 1
    assert b.header.leap_year_observed is True and a.header.leap_year_observed is False
    assert b.header.data_periods[0].end == (1, 2)


def test_single_partial_month_in_a_leap_year(tmp_path):
    (tmp_path / "jobs").mkdir()
    res = run_amy(
        _request("2024-02-01", "2024-02-29"),
        make_registry(),
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )
    (path,) = res.files
    epw = read_epw_file(path)
    assert len(epw.data) == 29 * 24
    assert epw.header.leap_year_observed is True
    assert epw.header.data_periods[0].start == (2, 1) and epw.header.data_periods[0].end == (2, 29)
    assert ((epw.data[f.MONTH] == 2) & (epw.data[f.DAY] == 29)).any()


def test_progress_is_monotonic_and_ends_at_one(tmp_path):
    (tmp_path / "jobs").mkdir()
    seen: list[float] = []
    run_amy(
        _request("2023-05-01", "2023-05-03"),
        make_registry(),
        _settings(tmp_path),
        lambda stage, fr: seen.append(fr),
        out_dir=tmp_path / "jobs",
    )
    assert seen == sorted(seen) and seen[-1] == 1.0


def test_default_out_dir_is_jobs_dir_job_id(tmp_path):
    (tmp_path / "jobs").mkdir()
    res = run_amy(
        _request("2023-05-01", "2023-05-03"), make_registry(), _settings(tmp_path), job_id="abc"
    )
    assert res.files[0].parent == tmp_path / "jobs" / "abc"


# --- station location through the catalog -----------------------------------------------------


def test_station_location_uses_catalog_and_coordinate_time_zone(tmp_path):
    (tmp_path / "jobs").mkdir()
    req = {
        "product": "amy",
        "location": {"station_id": "USW00094846"},
        "period": {"start": "2023-05-01", "end": "2023-05-02"},
    }
    res = run_amy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert res.report.mode == "station"  # defaulted from the station location
    assert res.report.site.tz_offset_h == -6.0
    assert res.report.site.station_id == "USW00094846"
    assert res.files[0].name == "MeteoMan_AMY_USW00094846_2023.epw"
    assert "timezonefinder" in {s.key for s in res.report.sources}
    assert "ghcnh" in {s.key for s in res.report.sources}


# --- request errors ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mutate, text",
    [
        (lambda r: r.pop("period"), "period"),
        (lambda r: r.update(period={"start": "2023-02-30", "end": "2023-03-01"}), "ISO dates"),
        (lambda r: r.update(period={"start": "2023-03-02", "end": "2023-03-01"}), "before"),
        (lambda r: r.update(period={"start": "1990-01-01", "end": "2023-03-01"}), "at most 30"),
        (lambda r: r.pop("location"), "location"),
        (lambda r: r.update(location={"lat": 10.0}), "lat and lon"),
        (lambda r: r.update(location={"lat": 100.0, "lon": 0.0}), "out of range"),
        (lambda r: r.update(mode="bogus"), "mode"),
        (lambda r: r.update(mode="station"), "station_id"),
        (lambda r: r.update(location={"station_id": "NOPE"}), "NOPE"),
        (lambda r: r.update(options={"max_fill_share": 2}), "max_fill_share"),
    ],
)
def test_bad_requests_raise_request_error(tmp_path, mutate, text):
    (tmp_path / "jobs").mkdir()
    req = _request("2023-03-01", "2023-03-02")
    mutate(req)
    with pytest.raises(RequestError, match=text):
        run_amy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")


# --- helpers ----------------------------------------------------------------------------------


def test_effective_mode_defaults():
    assert effective_mode({"location": {"station_id": "X"}}) == "station"
    assert effective_mode({"location": {"lat": 1, "lon": 2}}) == "reanalysis"
    assert effective_mode({"location": {"station_id": "X"}, "mode": "reanalysis"}) == "reanalysis"


def test_naming():
    assert site_id(CHICAGO) == "USW00094846"
    assert epw_name(CHICAGO, 2023) == "MeteoMan_AMY_USW00094846_2023.epw"
    assert epw_name(CHICAGO, 2023, "TMY") == "MeteoMan_TMY_USW00094846_2023.epw"
    south_west = type(CHICAGO)(lat=-33.9, lon=-70.7, elevation_m=1, tz_offset_h=-4, name="x")
    assert site_id(south_west) == "S33.90_W070.70"
    assert source_key("fake-era5") == "era5" and source_key("power") == "power"


def test_write_bundle_is_deterministic(tmp_path):
    (tmp_path / "a.epw").write_text("a")
    (tmp_path / "report.json").write_text("{}")
    (tmp_path / "report.md").write_text("#")
    one = write_bundle(
        tmp_path / "1.zip", [tmp_path / "a.epw"], tmp_path / "report.json", tmp_path / "report.md"
    )
    two = write_bundle(
        tmp_path / "2.zip", [tmp_path / "a.epw"], tmp_path / "report.json", tmp_path / "report.md"
    )
    assert one.read_bytes() == two.read_bytes()


# --- local_fields is now the one conversion path ----------------------------------------------


@pytest.mark.parametrize("tz", [-10.0, -6.0, 0.0, 5.75, 12.0])
def test_local_fields_is_epw_fields(tz):
    grid = timegrid.lst_grid("2024-02-27", "2024-03-02", tz)
    got = local_fields(grid, tz)
    exp = timegrid.epw_fields(grid, tz)
    for col, arr in zip(got.columns, exp, strict=True):
        assert got[col].to_numpy().tolist() == arr.tolist()
