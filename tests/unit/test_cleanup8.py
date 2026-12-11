"""Cleanup 8: US-only station data (restrictions.toml), DDY minimum years, demo config labels."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from support.synth import ADELAIDE, CHICAGO, make_registry

from meteoman.api import create_app
from meteoman.core.config import Settings
from meteoman.pipeline import build_history
from meteoman.products import RequestError
from meteoman.products.common import licensing_section
from meteoman.products.ddy import FEW_YEARS_DDY, run_ddy, run_ddy_upload
from meteoman.report.codes import CODES
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import (
    licence_hint,
    load_restrictions,
    station_mode_blocked,
)

OBS = ghcnh_mod.OBS_TIME
YEAR = range(2022, 2023)
OPEN_CODE = "88"  # CC BY; every code of the station is allowed under T32
LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": CHICAGO.name,
}


class _AllOpen(FakeStationAdapter):
    """Every dry-bulb report carries an open (CC BY) source code."""

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame["dry_bulb_c" + ghcnh_mod.SOURCE_CODE_SUFFIX] = [OPEN_CODE] * len(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _registry(*, has_key, station=None):
    return SourceRegistry.fakes(
        station=station or _AllOpen(),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def _settings(tmp_path, **kw):
    (tmp_path / "jobs").mkdir(exist_ok=True)
    return Settings(
        data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=tmp_path / "jobs", **kw
    )


def _client(tmp_path, *, fake):
    app = create_app(_settings(tmp_path, fake_sources=fake), static_dir=tmp_path / "none")
    return TestClient(app, base_url="http://localhost")


# --- A. no non-US station data ---------------------------------------------------------------


def test_the_toml_flag_is_off_in_v1():
    assert load_restrictions().non_us_station_mode is False


def test_all_open_non_us_station_runs_on_reanalysis_without_fetching_the_station():
    station = _AllOpen()
    h = build_history(ADELAIDE, YEAR, "station", _registry(has_key=True, station=station))
    assert h.stats.mode == "reanalysis" and h.stats.licence_switched
    assert station.calls == []  # not a single GHCNh request
    w = [x for x in h.stats.warnings if x.code == "LICENCE_SWITCHED_TO_REANALYSIS"]
    assert len(w) == 1 and "outside the US" in w[0].message and "ADELAIDE" not in w[0].message


def test_all_open_non_us_station_without_key_gives_credentials_missing_with_the_reason():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, YEAR, "station", _registry(has_key=False))
    text = str(exc.value)
    assert text.count("ERA5 needs Copernicus CDS credentials") == 1
    assert "data licensing" in text and "no GHCNh observations from stations outside" in text


def test_us_station_is_unchanged_and_357_is_still_dropped():
    class _357(FakeStationAdapter):
        def fetch_year(self, site, year, variables):
            data = super().fetch_year(site, year, variables)
            frame = data.frame.copy()
            codes = [OPEN_CODE] * len(frame)
            codes[100] = "357"
            frame["dry_bulb_c" + ghcnh_mod.SOURCE_CODE_SUFFIX] = codes
            return type(data)(data.source, frame, data.raw_obs, data.meta)

    h = build_history(CHICAGO, YEAR, "station", _registry(has_key=True, station=_357()))
    assert h.stats.mode == "station" and not h.stats.licence_switched
    assert any(w.code == "LICENCE_SOURCE_357_DROPPED" for w in h.stats.warnings)


@pytest.mark.parametrize("prefix", ["RQ", "GQ", "VQ"])  # Puerto Rico, Guam, Virgin Islands
def test_us_territories_stay_non_us(prefix):
    assert station_mode_blocked(f"{prefix}000041606")
    assert licence_hint(f"{prefix}000041606") == "reanalysis_only"


def test_us_station_hint_is_observed_and_non_us_hint_says_reanalysis():
    assert licence_hint("USW00094846") == "observed"
    assert licence_hint("ASN00023034") == "reanalysis_only"
    assert licence_hint("UKM00003772") == "reanalysis_only"


def test_flipping_the_toml_flag_restores_t32(t32_rules):
    """One edit of restrictions.toml (the fixture flips only that line) brings T32 back."""
    assert load_restrictions().non_us_station_mode is True
    assert not station_mode_blocked("ASN00023034")
    assert licence_hint("ASN00023034") == "may_use_reanalysis"
    station = _AllOpen()
    h = build_history(ADELAIDE, YEAR, "station", _registry(has_key=False, station=station))
    assert h.stats.mode == "station" and station.calls  # all open: station mode again
    assert [p.code for p in load_restrictions().cc_by_providers]


def test_search_still_lists_non_us_stations_with_the_new_hint(tmp_path):
    client = _client(tmp_path, fake=True)
    hits = client.get("/api/stations", params={"q": "ADELAIDE"}).json()
    assert hits and all(h["licence_hint"] == "reanalysis_only" for h in hits)
    us = client.get("/api/stations/USW00094846").json()
    assert us["licence_hint"] == "observed"


def test_config_names_no_cc_by_provider_when_none_is_used(tmp_path):
    assert _client(tmp_path, fake=True).get("/api/config").json()["cc_by_providers"] == []


def test_config_names_the_providers_again_under_t32(tmp_path, t32_rules):
    cfg = _client(tmp_path, fake=True).get("/api/config").json()
    assert [p["code"] for p in cfg["cc_by_providers"]] == [
        p.code for p in load_restrictions().cc_by_providers
    ]


def test_switched_report_names_no_cc_by_provider_and_says_why(tmp_path):
    from meteoman.products import run_amy
    from meteoman.report.model import Report

    req = {
        "product": "amy",
        "location": {"station_id": "ASN00023034", "tz_offset_h": 9.5},
        "mode": "station",
        "period": {"start": "2022-02-01", "end": "2022-02-14"},
    }
    out = tmp_path / "jobs"
    out.mkdir()
    res = run_amy(req, make_registry(), _settings(tmp_path, fake_sources=False), out_dir=out)
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    lic = report.licensing
    assert lic is not None and lic.switched_to_reanalysis and lic.cc_by_providers == []
    names = [p.name for p in load_restrictions().cc_by_providers]
    text = res.report_md.read_text(encoding="utf-8")
    section = text.split("## Data licensing", 1)[1].split("\n## ", 1)[0]
    assert "uses no GHCNh observations from stations outside the US" in section
    assert "CC BY providers" not in text and not any(n in text for n in names)
    assert report.job.request["mode"] == "station" and report.mode == "reanalysis"


def test_licensing_section_is_none_for_a_us_station_without_357():
    h = build_history(CHICAGO, YEAR, "station", _registry(has_key=True))
    assert licensing_section(h) is None


# --- B. DDY minimum -------------------------------------------------------------------------


def _ddy_request(first, last, **extra):
    return {
        "product": "ddy",
        "location": dict(LOCATION),
        "mode": "reanalysis",
        "period": {"start_year": first, "end_year": last},
        **extra,
    }


@pytest.mark.parametrize("last", [2021, 2022])
def test_ddy_with_fewer_than_three_years_is_refused(tmp_path, last):
    n = last - 2021 + 1
    with pytest.raises(RequestError, match=f"at least 3 years.*has {n}"):
        run_ddy(_ddy_request(2021, last), make_registry(), _settings(tmp_path))


def test_api_refuses_a_two_year_ddy_with_422(tmp_path):
    app = create_app(_settings(tmp_path, fake_sources=True), static_dir=tmp_path / "none")
    with TestClient(app, base_url="http://localhost") as client:
        _two_and_three_years(client)


def _two_and_three_years(client):
    body = {"product": "ddy", "location": {"station_id": "USW00094846"}}
    r = client.post("/api/jobs", json={**body, "period": {"start_year": 2022, "end_year": 2023}})
    assert r.status_code == 422
    assert "A DDY needs at least 3 years" in r.text
    ok = client.post("/api/jobs", json={**body, "period": {"start_year": 2021, "end_year": 2023}})
    assert ok.status_code == 202


def test_ddy_with_three_usable_years_runs_and_warns_below_ten(tmp_path):
    res = run_ddy(_ddy_request(2019, 2023), make_registry(), _settings(tmp_path))
    few = [w for w in res.report.warnings if w.code == FEW_YEARS_DDY]
    assert len(few) == 1 and "Only 5 usable year(s)" in few[0].message
    assert FEW_YEARS_DDY in set(CODES)
    assert "FEW_YEARS_DDY" in res.report_md.read_text(encoding="utf-8")


def test_ddy_with_nine_usable_years_warns(tmp_path):
    res = run_ddy(_ddy_request(2015, 2023), make_registry(), _settings(tmp_path))
    few = [w for w in res.report.warnings if w.code == FEW_YEARS_DDY]
    assert len(few) == 1 and "Only 9 usable year(s)" in few[0].message


def test_ddy_with_ten_years_has_no_warning(tmp_path):
    res = run_ddy(_ddy_request(2014, 2023), make_registry(), _settings(tmp_path))
    assert FEW_YEARS_DDY not in [w.code for w in res.report.warnings]


def test_ddy_refused_when_fewer_than_three_years_are_usable(tmp_path):
    """Three years requested, but March of two of them is excluded: one usable year for March."""
    gaps = [
        ("2021-03-01T00:00:00Z", "2021-03-20T00:00:00Z"),
        ("2022-03-01T00:00:00Z", "2022-03-20T00:00:00Z"),
    ]
    req = {
        "product": "ddy",
        "location": {"station_id": "USW00094846", "tz_offset_h": -6.0},
        "mode": "station",
        "period": {"start_year": 2021, "end_year": 2023},
    }
    with pytest.raises(RequestError, match=r"Only 1 usable year\(s\) in 2021-2023"):
        run_ddy(req, make_registry(gaps=gaps), _settings(tmp_path))


def test_ddy_from_upload_stays_allowed(tmp_path):
    from pathlib import Path

    epw = Path(__file__).resolve().parents[1] / "fixtures" / "epw" / "tmyx_small.epw"
    res = run_ddy_upload({"product": "ddy_upload", "upload_id": "u1"}, epw, _settings(tmp_path))
    assert res.files[0].suffix == ".ddy"
    assert FEW_YEARS_DDY not in [w.code for w in res.report.warnings]


# --- DN1: demo labels -----------------------------------------------------------------------


def test_demo_config_labels_the_synthetic_stand_ins(tmp_path):
    names = {
        s["role"]: s["name"]
        for s in _client(tmp_path, fake=True).get("/api/config").json()["sources"]
    }
    assert names["station"] == "NOAA GHCNh (synthetic stand-in)"
    assert names["solar"] == "NASA POWER (synthetic stand-in)"
    assert names["reanalysis"] == "ERA5 (CDS)"


def test_real_config_is_unchanged(tmp_path):
    names = {
        s["role"]: s["name"]
        for s in _client(tmp_path, fake=False).get("/api/config").json()["sources"]
    }
    assert names == {"station": "NOAA GHCNh", "reanalysis": "ERA5 (CDS)", "solar": "NASA POWER"}
