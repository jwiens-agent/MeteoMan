"""Tester checks for Cleanup 7 round 1: no-key message text and demo licensing section."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from support.synth import ADELAIDE, CHICAGO, make_registry

from meteoman.core.config import Settings
from meteoman.pipeline import build_history
from meteoman.products import run_amy
from meteoman.report.model import Report
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import load_restrictions

# These tests are about the T32 per-value rules (non-US stations may run in station mode).
pytestmark = pytest.mark.usefixtures("t32_rules")

OBS = ghcnh_mod.OBS_TIME
CCBY, RES40 = "88", "220"
CDS = "ERA5 needs Copernicus CDS credentials"
FEB = (date(2022, 2, 1), date(2022, 2, 28))


class _Coded(FakeStationAdapter):
    def __init__(self, recode, **kw):
        super().__init__(**kw)
        self._recode = recode

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame["dry_bulb_c" + ghcnh_mod.SOURCE_CODE_SUFFIX] = self._recode(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


class _NoSolar(FakeSolarAdapter):
    def fetch_year(self, site, year, variables):
        from meteoman.core.errors import SourceUnavailable

        raise SourceUnavailable("no solar")


def _reg(recode, solar=None):
    return SourceRegistry.fakes(
        station=_Coded(recode),
        reanalysis=FakeReanalysisAdapter(has_key=False),
        solar=solar or FakeSolarAdapter(),
    )


def _restricted_from_feb(f):
    lo = pd.Timestamp("2022-01-31 12:00", tz="UTC")
    hi = pd.Timestamp("2022-03-01", tz="UTC")
    return [CCBY if lo <= t < hi else RES40 for t in f[OBS]]


def _all_open(f):
    return [CCBY] * len(f)


def _fail(station, recode, **kw):
    with pytest.raises(CredentialsMissing) as exc:
        build_history(station, range(2022, 2023), "station", _reg(recode, **kw), period=FEB)
    return str(exc.value)


def test_cds_sentence_exactly_once_and_reason_after_it():
    text = _fail(ADELAIDE, _restricted_from_feb)
    assert text.count(CDS) == 1
    assert text.count("Reason:") == 1
    assert text.index(CDS) < text.index("Reason:")


def test_no_reason_when_nothing_was_removed_but_solar_needs_era5():
    text = _fail(CHICAGO, _all_open, solar=_NoSolar())
    assert text.count(CDS) == 1
    assert "Reason" not in text and "licens" not in text.lower()


def test_cause_chain_is_the_original_credentials_error():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(
            ADELAIDE, range(2022, 2023), "station", _reg(_restricted_from_feb), period=FEB
        )
    assert isinstance(exc.value.__cause__, CredentialsMissing)
    assert CDS in str(exc.value.__cause__)


def _run(tmp_path, station_id, tz, fake):
    out = tmp_path / "jobs"
    out.mkdir(exist_ok=True)
    s = Settings(data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=out, fake_sources=fake)
    req = {
        "product": "amy",
        "location": {"station_id": station_id, "tz_offset_h": tz},
        "mode": "station",
        "period": {"start": "2022-02-01", "end": "2022-02-14"},
    }
    res = run_amy(req, make_registry(), s, out_dir=out)
    text = res.report_json.read_text(encoding="utf-8") + res.report_md.read_text(encoding="utf-8")
    return Report.model_validate_json(res.report_json.read_text(encoding="utf-8")), text


@pytest.mark.parametrize(("sid", "tz"), [("SP000003195", 1.0), ("ASN00023034", 9.5)])
def test_demo_report_has_no_licensing_and_names_no_real_provider(tmp_path, sid, tz):
    report, text = _run(tmp_path, sid, tz, fake=True)
    assert report.licensing is None
    providers = load_restrictions().cc_by_providers
    for word in ("CC BY", *[p.name for p in providers]):
        assert word not in text, word


def test_real_mode_non_us_station_unchanged(tmp_path):
    report, text = _run(tmp_path, "SP000003195", 1.0, fake=False)
    assert report.licensing is not None and report.licensing.cc_by_providers
    assert "CC BY" in text
    assert "SYNTHETIC DEMO DATA" not in text
