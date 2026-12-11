"""Tester checks for Cleanup 7 (card t_86779d0c): T32 follow-ups and demo-data marking."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from support.synth import ADELAIDE, CHICAGO, make_registry

from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.pipeline import build_history
from meteoman.products import run_amy
from meteoman.products.ddy import run_ddy
from meteoman.products.tmy import run_tmy
from meteoman.report.codes import CODES
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry

# These tests are about the T32 per-value rules (non-US stations may run in station mode).
pytestmark = pytest.mark.usefixtures("t32_rules")

CODE = ghcnh_mod.SOURCE_CODE_SUFFIX
OBS = ghcnh_mod.OBS_TIME
CCBY, RES40 = "88", "220"
YEAR = range(2022, 2023)
MARKER = "SYNTHETIC DEMO DATA, not real weather"
LOC = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": CHICAGO.name,
}


class _Coded(FakeStationAdapter):
    def __init__(self, recode, **kw):
        super().__init__(**kw)
        self._recode = recode

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame[v.DRY_BULB + CODE] = self._recode(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _registry(recode, has_key=True):
    return SourceRegistry.fakes(
        station=_Coded(recode),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


# --- T32 m1 ------------------------------------------------------------------------------------
def _feb_ok_rest_restricted(f):
    lo, hi = pd.Timestamp("2022-01-31 12:00", tz="UTC"), pd.Timestamp("2022-03-01", tz="UTC")
    return [CCBY if lo <= t < hi else RES40 for t in f[OBS]]


FEB = (date(2022, 2, 1), date(2022, 2, 28))


def test_amy_partial_year_no_key_error_has_licensing_reason_and_standard_text():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(
            ADELAIDE, YEAR, "station", _registry(_feb_ok_rest_restricted, has_key=False), period=FEB
        )
    text = str(exc.value)
    assert "CDS" in text  # the standard credentials message is still there
    assert "Reason:" in text and "licensing" in text.lower()
    # T32 m3: the reason comes after the standard message, not in front of it
    assert text.index("CDS") < text.index("Reason:")


def test_partial_year_with_every_value_open_needs_no_key_and_has_no_licensing_text():
    ok = build_history(
        ADELAIDE, YEAR, "station", _registry(lambda f: [CCBY] * len(f), has_key=False), period=FEB
    )
    assert ok.stats.mode == "station"


def test_partial_year_with_key_stays_in_station_mode():
    ok = build_history(ADELAIDE, YEAR, "station", _registry(_feb_ok_rest_restricted), period=FEB)
    assert ok.stats.mode == "station"


# --- T32 m2 ------------------------------------------------------------------------------------
def test_357_message_mentions_precipitation_zero():
    msg = CODES["LICENCE_SOURCE_357_DROPPED"].message.lower()
    assert "precipitation" in msg and "0" in msg


# --- demo marking ------------------------------------------------------------------------------
def _run_all(tmp_path, fake):
    out = tmp_path / "jobs"
    out.mkdir()
    s = Settings(data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=out, fake_sources=fake)
    reg = make_registry()
    amy = run_amy(
        {
            "product": "amy",
            "location": dict(LOC),
            "period": {"start": "2022-02-01", "end": "2022-02-14"},
        },
        reg,
        s,
        out_dir=out,
    )
    tmy = run_tmy(
        {"product": "tmy", "location": dict(LOC), "period": {"start_year": 2019, "end_year": 2024}},
        reg,
        s,
        out_dir=out,
    )
    ddy = run_ddy(
        {"product": "ddy", "location": dict(LOC), "period": {"start_year": 2019, "end_year": 2024}},
        reg,
        s,
        out_dir=out,
    )
    return amy, tmy, ddy


def _all_text(res):
    return [
        (p.name, p.read_text(encoding="utf-8"))
        for p in [*res.files, res.report_json, res.report_md]
        if p.suffix in {".epw", ".ddy", ".json", ".md"}
    ]


def test_demo_outputs_marked_everywhere_and_never_attribute_noaa_or_nasa(tmp_path):
    for res in _run_all(tmp_path, fake=True):
        files = _all_text(res)
        assert files
        for name, text in files:
            assert "SYNTHETIC DEMO DATA" in text, name
            for word in ("NOAA", "NASA", "Copernicus", "ECMWF", "NCEI"):
                assert word not in text, (name, word)


def test_epw_marker_on_comments_1_line_and_ddy_on_first_line(tmp_path):
    amy, _tmy, ddy = _run_all(tmp_path, fake=True)
    epw = next(p for p in amy.files if p.suffix == ".epw").read_text(encoding="utf-8")
    c1 = [x for x in epw.splitlines() if x.startswith("COMMENTS 1,")]
    assert len(c1) == 1 and "SYNTHETIC DEMO DATA" in c1[0]
    d = next(p for p in ddy.files if p.suffix == ".ddy").read_text(encoding="utf-8")
    assert MARKER in d.splitlines()[0]
    assert MARKER in amy.report_md.read_text(encoding="utf-8")


def test_real_source_config_has_no_marker_in_any_file(tmp_path):
    for res in _run_all(tmp_path, fake=False):
        for name, text in _all_text(res):
            assert "SYNTHETIC" not in text.upper(), name
