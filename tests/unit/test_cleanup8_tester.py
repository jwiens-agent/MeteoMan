"""Tester checks for Cleanup 8: US-only station data, DDY minimum, demo config labels."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from support.synth import ADELAIDE, CHICAGO, make_registry

from meteoman.api import create_app
from meteoman.core.config import Settings
from meteoman.pipeline import build_history
from meteoman.products import RequestError
from meteoman.products.ddy import run_ddy, run_ddy_upload
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations import restrictions
from meteoman.stations.restrictions import licence_hint

PERIOD = range(2022, 2023)


class _AllOpenStation(FakeStationAdapter):
    """Every dry-bulb report has code 88 (CC BY): fully open under the old T32 rules."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.fetches = 0

    def fetch_year(self, site, year, variables):
        self.fetches += 1
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame["dry_bulb_c" + ghcnh_mod.SOURCE_CODE_SUFFIX] = ["88"] * len(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _reg(station, has_key):
    return SourceRegistry.fakes(
        station=station,
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def _flip_toml(tmp_path, monkeypatch):
    """Local, uncommitted flip of the one TOML line (a temp copy of the file)."""
    text = restrictions.DEFAULT_PATH.read_text(encoding="utf-8")
    flipped, n = re.subn(
        r"(?m)^non_us_station_mode\s*=\s*false", "non_us_station_mode = true", text
    )
    assert n == 1
    p = tmp_path / "flipped.toml"
    p.write_text(flipped, encoding="utf-8")
    monkeypatch.setattr(restrictions, "DEFAULT_PATH", p)


def _settings(tmp_path, **kw):
    (tmp_path / "jobs").mkdir(exist_ok=True)
    return Settings(
        data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=tmp_path / "jobs", **kw
    )


# --- A: non-US stations -------------------------------------------------------------------


def test_all_open_non_us_station_switches_to_reanalysis_with_reason():
    st = _AllOpenStation()
    h = build_history(ADELAIDE, PERIOD, "station", _reg(st, True))
    assert h.stats.mode == "reanalysis"
    assert st.fetches == 0
    msgs = " ".join(w.message for w in h.stats.warnings)
    assert "outside" in msgs and "licensing" in msgs


def test_all_open_non_us_station_without_key_is_credentials_missing_with_licensing_reason():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, PERIOD, "station", _reg(_AllOpenStation(), False))
    text = str(exc.value)
    assert "licensing" in text.lower()
    assert "outside the US" in text


def test_us_station_unchanged_runs_in_station_mode_without_switch():
    st = _AllOpenStation()
    h = build_history(CHICAGO, PERIOD, "station", _reg(st, False))  # no key needed
    assert h.stats.mode == "station"
    assert st.fetches >= 1
    assert not any(
        "licensing" in w.message.lower() and "switched" in w.message.lower()
        for w in h.stats.warnings
    )


def test_flipping_the_toml_flag_restores_t32(tmp_path, monkeypatch):
    _flip_toml(tmp_path, monkeypatch)
    st = _AllOpenStation()
    h = build_history(ADELAIDE, PERIOD, "station", _reg(st, False))  # all open: no key needed
    assert h.stats.mode == "station" and st.fetches >= 1
    assert licence_hint("ASN00023034") == "may_use_reanalysis"


def test_hints_default_state():
    assert licence_hint("USW00094846") == "observed"
    assert licence_hint("ASN00023034") == "reanalysis_only"
    assert licence_hint("RQ000000001") == "reanalysis_only"


# --- B: DDY minimum -----------------------------------------------------------------------


def _api(tmp_path):
    app = create_app(_settings(tmp_path, fake_sources=True), static_dir=tmp_path / "none")
    return TestClient(app, base_url="http://localhost")


def test_api_ddy_two_years_422_and_ui_limit_agrees_with_server(tmp_path):
    with _api(tmp_path) as c:
        lim = c.get("/api/config").json()["limits"]["tmy_min_years"]
        assert lim == 3  # the UI blocks below this (request.ts), the server refuses below it
        body = {"product": "ddy", "location": {"station_id": "USW00094846"}}
        bad = c.post("/api/jobs", json={**body, "period": {"start_year": 2022, "end_year": 2023}})
        assert bad.status_code == 422
        good = c.post("/api/jobs", json={**body, "period": {"start_year": 2021, "end_year": 2023}})
        assert good.status_code == 202


def test_api_ddy_reanalysis_two_years_also_422(tmp_path):
    with _api(tmp_path) as c:
        r = c.post(
            "/api/jobs",
            json={
                "product": "ddy",
                "mode": "reanalysis",
                "location": {"lat": 41.9, "lon": -87.6},
                "period": {"start_year": 2020, "end_year": 2021},
            },
        )
        assert r.status_code == 422


def test_ddy_five_years_warns_and_ten_does_not(tmp_path):
    def req(a, b):
        return {
            "product": "ddy",
            "location": {
                "lat": 41.9,
                "lon": -87.6,
                "elevation_m": 200.0,
                "tz_offset_h": -6.0,
                "name": "X",
            },
            "mode": "reanalysis",
            "period": {"start_year": a, "end_year": b},
        }

    five = run_ddy(req(2019, 2023), make_registry(), _settings(tmp_path))
    assert [w for w in five.report.warnings if "5 usable" in w.message]
    ten = run_ddy(req(2014, 2023), make_registry(), _settings(tmp_path))
    assert not [w for w in ten.report.warnings if "usable year" in w.message]


def test_ddy_from_upload_still_works(tmp_path):
    epw = Path(__file__).resolve().parents[1] / "fixtures" / "epw" / "tmyx_small.epw"
    res = run_ddy_upload({"product": "ddy_upload", "upload_id": "u"}, epw, _settings(tmp_path))
    assert res.files and res.files[0].suffix == ".ddy"


def test_ddy_direct_one_year_refused(tmp_path):
    with pytest.raises(RequestError, match="at least 3"):
        run_ddy(
            {
                "product": "ddy",
                "location": {"lat": 1.0, "lon": 1.0},
                "mode": "reanalysis",
                "period": {"start_year": 2022, "end_year": 2022},
            },
            make_registry(),
            _settings(tmp_path),
        )


# --- DN1 ----------------------------------------------------------------------------------


def _names(tmp_path, fake):
    app = create_app(_settings(tmp_path, fake_sources=fake), static_dir=tmp_path / "none")
    srcs = TestClient(app, base_url="http://localhost").get("/api/config").json()["sources"]
    return {s["role"]: s["name"] for s in srcs}


def test_config_labels_demo_and_not_real(tmp_path):
    demo = _names(tmp_path / "d", True) if (tmp_path / "d").mkdir() is None else None
    real = _names(tmp_path / "r", False) if (tmp_path / "r").mkdir() is None else None
    assert "synthetic" in demo["station"] and "synthetic" in demo["solar"]
    assert "synthetic" not in demo["reanalysis"]
    assert all("synthetic" not in n for n in real.values())
