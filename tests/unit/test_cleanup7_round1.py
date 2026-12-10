"""Cleanup 7, fix round 1: no-key message text (M1, m1) and demo licensing section (m2)."""

from __future__ import annotations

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

OBS = ghcnh_mod.OBS_TIME
CCBY, RES40 = "88", "220"
YEAR = range(2022, 2023)
CDS_SENTENCE = "ERA5 needs Copernicus CDS credentials"
REASON = "data licensing removed"


class _Coded(FakeStationAdapter):
    def __init__(self, recode, **kw):
        super().__init__(**kw)
        self._recode = recode

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame["dry_bulb_c" + ghcnh_mod.SOURCE_CODE_SUFFIX] = self._recode(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _registry(recode, *, has_key=False, solar=None):
    return SourceRegistry.fakes(
        station=_Coded(recode),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=solar or FakeSolarAdapter(),
    )


def _after_feb(f):
    lo, hi = pd.Timestamp("2022-01-31 12:00", tz="UTC"), pd.Timestamp("2022-03-01", tz="UTC")
    return [CCBY if lo <= t < hi else RES40 for t in f[OBS]]


def _one_hour(f):  # one restricted report only
    t = pd.Timestamp("2022-06-15 12:51", tz="UTC")
    return [RES40 if x == t else CCBY for x in f[OBS]]


class _NoYearSolar(FakeSolarAdapter):
    """A solar source that lacks the year: solar then needs ERA5 on its own."""

    def fetch_year(self, site, year, variables):
        from meteoman.core.errors import SourceUnavailable

        raise SourceUnavailable("no data for this year")


def test_no_key_message_has_the_cds_sentence_once_then_the_reason():
    feb = (pd.Timestamp("2022-02-01").date(), pd.Timestamp("2022-02-28").date())
    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, YEAR, "station", _registry(_after_feb), period=feb)
    text = str(exc.value)
    assert text.count(CDS_SENTENCE) == 1
    assert text.index(CDS_SENTENCE) < text.index("Reason:")
    assert text.count("Reason:") == 1 and REASON in text
    assert "core variables" in text and "No restricted value was used." in text


def test_removed_values_without_a_core_gap_give_the_plain_message():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(CHICAGO, YEAR, "station", _registry(_one_hour, solar=_NoYearSolar()))
    text = str(exc.value)
    assert text.count(CDS_SENTENCE) == 1
    assert "Reason" not in text and "licensing" not in text


def test_reason_uses_the_plural_for_many_removed_values():
    feb = (pd.Timestamp("2022-02-01").date(), pd.Timestamp("2022-02-28").date())
    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, YEAR, "station", _registry(_after_feb), period=feb)
    assert "removed 1 value " not in str(exc.value)
    assert " values of core variables" in str(exc.value)


def _demo_station_request(station_id, tz):
    return {
        "product": "amy",
        "location": {"station_id": station_id, "tz_offset_h": tz},
        "mode": "station",
        "period": {"start": "2022-02-01", "end": "2022-02-14"},
    }


def _run_station(tmp_path, station_id, tz, *, fake):
    out = tmp_path / "jobs"
    out.mkdir(exist_ok=True)
    settings = Settings(
        data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=out, fake_sources=fake
    )
    res = run_amy(_demo_station_request(station_id, tz), make_registry(), settings, out_dir=out)
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    return res, report


@pytest.mark.parametrize(
    ("station_id", "tz"), [("SP000003195", 1.0), ("ASN00023034", 9.5)], ids=["madrid", "adelaide"]
)
def test_demo_station_report_names_no_real_cc_by_provider(tmp_path, station_id, tz):
    res, report = _run_station(tmp_path, station_id, tz, fake=True)
    assert report.licensing is None
    texts = [res.report_json.read_text(encoding="utf-8"), res.report_md.read_text(encoding="utf-8")]
    names = [p.name for p in load_restrictions().cc_by_providers]
    assert names
    for text in texts:
        for word in ("CC BY", "GHCNh", *names):
            assert word not in text, word


def test_real_mode_non_us_station_report_still_lists_the_providers(tmp_path):
    res, report = _run_station(tmp_path, "SP000003195", 1.0, fake=False)
    assert report.licensing is not None
    assert [p.code for p in report.licensing.cc_by_providers]
    assert "CC BY" in res.report_md.read_text(encoding="utf-8")
