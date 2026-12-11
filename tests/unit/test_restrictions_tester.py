"""Tester checks for T32 round 1 (whole-station switch), written independently.

Own synthetic GHCNh frames and fake sources; no source-text or history-based assertions.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from support.synth import ADELAIDE, CHICAGO

from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.core.model import Flag
from meteoman.pipeline import build_history
from meteoman.products import run_amy
from meteoman.report.model import Report
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import check_period, load_restrictions

# These tests are about the T32 per-value rules (non-US stations may run in station mode).
pytestmark = pytest.mark.usefixtures("t32_rules")

CODE = ghcnh_mod.SOURCE_CODE_SUFFIX
US, NON_US = "USW00094846", "ASN00023034"
YEARS = range(2022, 2023)
OPEN, CCBY, RESTRICTED, NC = "343", "88", "220", "357"
SWITCH = "LICENCE_SWITCHED_TO_REANALYSIS"
DRY = v.DRY_BULB


class _Coded(FakeStationAdapter):
    """Synthetic station; ``recode(frame)`` gives the dry-bulb codes (None: drop the column)."""

    def __init__(self, recode, **kw):
        super().__init__(**kw)
        self._recode = recode

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        codes = self._recode(frame)
        if codes is None:
            frame = frame.drop(columns=[DRY + CODE], errors="ignore")
        else:
            frame[DRY + CODE] = codes
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _reg(recode, has_key=True):
    return SourceRegistry.fakes(
        station=_Coded(recode),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def _const(code):
    return lambda f: [code] * len(f)


def _at(code_in, times, code_out=OPEN):
    stamps = {pd.Timestamp(t, tz="UTC") for t in times}
    return lambda f: [code_in if x in stamps else code_out for x in f[ghcnh_mod.OBS_TIME]]


def _settings(tmp_path):
    return Settings(data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j")


def _amy(tmp_path, recode, station, start="2022-02-01", end="2022-02-28", has_key=True):
    req = {
        "product": "amy",
        "location": {"station_id": station, "tz_offset_h": -6.0},
        "mode": "station",
        "period": {"start": start, "end": end},
    }
    res = run_amy(req, _reg(recode, has_key), _settings(tmp_path), out_dir=tmp_path / "out")
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    return res, report, res.report_md.read_text(encoding="utf-8")


def _warn_codes(h):
    return set(h.stats.warning_codes())


# ---- the six behaviours of the card, at history level -----------------------------------


def test_us_station_values_do_not_depend_on_codes_and_stay_in_station_mode():
    a = build_history(CHICAGO, YEARS, "station", _reg(_const(OPEN)))
    b = build_history(CHICAGO, YEARS, "station", _reg(_const(RESTRICTED)))
    assert a.stats.mode == b.stats.mode == "station"
    pd.testing.assert_frame_equal(a.data.values, b.data.values)
    assert SWITCH not in _warn_codes(b)


@pytest.mark.parametrize("code", [OPEN, CCBY])
def test_non_us_with_open_or_cc_by_codes_stays_in_station_mode_without_key(code):
    h = build_history(ADELAIDE, YEARS, "station", _reg(_const(code), has_key=False))
    assert h.stats.mode == "station"
    assert SWITCH not in _warn_codes(h)
    assert (h.data.flags[DRY] == Flag.OBSERVED).sum() > 8000


def test_non_us_with_one_restricted_hour_switches_the_whole_station():
    h = build_history(ADELAIDE, YEARS, "station", _reg(_at(RESTRICTED, ["2022-06-15 12:51"], CCBY)))
    assert h.stats.mode == "reanalysis"
    assert h.stats.licence_switched
    assert h.stats.licence_restricted == {DRY: 1}
    assert SWITCH in _warn_codes(h)
    # no partial file: no variable keeps an observed value
    for var in h.data.flags.columns:
        assert not (h.data.flags[var] == Flag.OBSERVED).any(), var
    direct = build_history(ADELAIDE, YEARS, "reanalysis", _reg(_const(CCBY)))
    pd.testing.assert_frame_equal(h.data.values, direct.data.values)


def test_restricted_value_in_the_earlier_margin_year_does_not_switch():
    reg = _reg(_at(RESTRICTED, ["2021-07-01 00:51"], CCBY))
    h = build_history(
        ADELAIDE,
        range(2021, 2023),
        "station",
        reg,
        period=(pd.Timestamp("2022-03-01").date(), pd.Timestamp("2022-03-31").date()),
    )
    assert h.stats.mode == "station" and not h.stats.licence_switched
    assert h.stats.licence_restricted == {}


def test_restricted_value_outside_the_delivered_period_does_not_switch():
    # a restricted hour in January lies outside the delivered period (March only)
    reg = _reg(_at(RESTRICTED, ["2022-01-01 00:51"], CCBY))
    h = build_history(
        ADELAIDE, YEARS, "station", reg, period=(pd.Timestamp("2022-03-01").date(),) * 2
    )
    assert h.stats.mode == "station" and not h.stats.licence_switched


def test_no_key_raises_credentials_missing_with_a_licensing_reason():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, YEARS, "station", _reg(_const(RESTRICTED), has_key=False))
    assert "licens" in str(exc.value).lower()


def test_missing_code_column_is_restricted_at_non_us_and_ignored_at_us():
    h = build_history(ADELAIDE, YEARS, "station", _reg(lambda f: None))
    assert h.stats.mode == "reanalysis" and DRY in h.stats.licence_restricted
    with pytest.raises(CredentialsMissing):
        build_history(ADELAIDE, YEARS, "station", _reg(lambda f: None, has_key=False))
    us = build_history(CHICAGO, YEARS, "station", _reg(lambda f: None))
    assert us.stats.mode == "station"


# ---- check_period, own frames -----------------------------------------------------------


def _frame(times, codes):
    return pd.DataFrame(
        {
            ghcnh_mod.OBS_TIME: pd.to_datetime(times, utc=True),
            DRY: np.linspace(1, 2, len(times)),
            DRY + CODE: codes,
        }
    )


def test_check_period_counts_distinct_hours_not_reports():
    grid = pd.date_range("2022-03-01", periods=48, freq="h", tz="UTC")
    f = _frame(
        ["2022-03-01 05:20", "2022-03-01 05:51", "2022-03-01 05:55", "2022-03-01 09:51"],
        [RESTRICTED, RESTRICTED, RESTRICTED, RESTRICTED],
    )
    # 05:20 -> 05:00, 05:51 and 05:55 -> 06:00, 09:51 -> 10:00: four reports, three hours
    res = check_period(f, grid, None, NON_US)
    assert res.restricted == {DRY: 3} and res.needs_reanalysis


def test_check_period_ignores_hours_outside_the_period_mask():
    grid = pd.date_range("2022-03-01", periods=48, freq="h", tz="UTC")
    f = _frame(["2022-03-01 05:51", "2022-03-02 05:51"], [RESTRICTED, CCBY])
    mask = np.arange(48) >= 24
    assert check_period(f, grid, mask, NON_US).restricted == {}
    assert check_period(f, grid, ~mask, NON_US).restricted == {DRY: 1}


def test_check_period_us_357_is_excluded_not_restricted():
    grid = pd.date_range("2022-03-01", periods=24, freq="h", tz="UTC")
    f = _frame(["2022-03-01 05:51", "2022-03-01 06:51"], [NC, RESTRICTED])
    res = check_period(f, grid, None, US)
    assert res.excluded == {DRY: 1} and res.restricted == {} and not res.needs_reanalysis


def test_every_cc_by_code_and_open_code_is_usable_at_a_non_us_station():
    rules = load_restrictions()
    codes = sorted(rules.cc_by | rules.open_access)
    grid = pd.date_range("2022-03-01", periods=len(codes), freq="h", tz="UTC")
    f = _frame(
        [(g + pd.Timedelta(minutes=51)).isoformat() for g in grid[: len(codes)]],
        [str(c) for c in codes],
    )
    assert not check_period(f, grid, None, NON_US).needs_reanalysis


# ---- products and report ----------------------------------------------------------------


def test_february_amy_restricted_everywhere_counts_672(tmp_path):
    _, report, md = _amy(tmp_path, _const(RESTRICTED), NON_US)
    lic = report.licensing
    assert report.mode == "reanalysis"
    assert lic is not None and lic.switched_to_reanalysis
    assert {x.variable: x.hours for x in lic.restricted} == {DRY: 672}
    assert "672" in md


def test_provenance_of_a_switched_run_is_reanalysis_only(tmp_path):
    res, report, md = _amy(tmp_path, _const(RESTRICTED), NON_US)
    assert SWITCH in {w.code for w in report.warnings}
    assert all(s.key != "ghcnh" for s in report.sources)
    assert "replaced from ERA5" not in md
    assert "licens" in md.lower() and "reanalysis" in md.lower()


def test_restricted_value_in_the_margin_does_not_switch_a_february_amy(tmp_path):
    # a restricted hour in June is outside the delivered February period
    _, report, _ = _amy(tmp_path, _at(RESTRICTED, ["2022-06-15 12:51"]), NON_US)
    assert report.mode == "station"
    assert SWITCH not in {w.code for w in report.warnings}


def test_cc_by_notice_in_station_mode_has_licence_uri_and_modification(tmp_path):
    _, report, md = _amy(tmp_path, _const(CCBY), NON_US)
    ghcnh = next(s for s in report.sources if s.key == "ghcnh")
    lic = report.licensing
    assert lic is not None and lic.cc_by_providers
    for text in (ghcnh.attribution, md):
        assert "CC BY 4.0" in text
        assert "https://creativecommons.org/licenses/by/4.0" in text
        assert "were modified" in text
        for p in lic.cc_by_providers:
            assert p.name in text


def test_us_357_hours_are_dropped_and_do_not_switch(tmp_path):
    times = pd.date_range("2022-02-03 00:51", periods=5, freq="h", tz="UTC")
    stamps = [t.strftime("%Y-%m-%d %H:%M") for t in times]
    _, report, _ = _amy(tmp_path, _at(NC, stamps), US)
    lic = report.licensing
    assert report.mode == "station"
    assert lic is not None and not lic.switched_to_reanalysis
    assert [(x.variable, x.hours) for x in lic.excluded_357] == [(DRY, 5)]
    assert "LICENCE_SOURCE_357_DROPPED" in {w.code for w in report.warnings}


def test_us_station_with_only_357_values_does_not_need_a_key(tmp_path):
    _, report, _ = _amy(tmp_path, _const(NC), US, has_key=True)
    assert report.mode == "station"
