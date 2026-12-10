"""Round 1 of T18: non-core gaps, IR in reanalysis mode, POWER hour gaps, UTC years."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from support.synth import CHICAGO

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.model import Flag
from meteoman.pipeline import build_history
from meteoman.solar.sky import horizontal_ir
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import (
    FakeReanalysisAdapter,
    FakeSolarAdapter,
    FakeStationAdapter,
)
from meteoman.sources.registry import SourceRegistry

YEARS = range(2022, 2023)


class _NoWindDirStation(FakeStationAdapter):
    """Station whose wind direction is missing in a UTC range (other variables intact)."""

    def __init__(self, start: str, end: str) -> None:
        super().__init__()
        self._r = (pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC"))

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        t = data.frame[ghcnh_mod.OBS_TIME]
        data.frame.loc[(t >= self._r[0]) & (t < self._r[1]), v.WIND_DIR] = np.nan
        return data


class _HoleySolar(FakeSolarAdapter):
    """POWER with single missing GHI hours."""

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        if year == 2022:
            data.frame.iloc[[1000, 2000, 3000], data.frame.columns.get_loc(v.GHI)] = np.nan
        return data


def _registry(station, *, has_key=True) -> SourceRegistry:
    return SourceRegistry.fakes(
        station=station,
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def _gap_hours(hist):
    col = hist.data.flags[v.WIND_DIR]
    window = (col.index >= "2022-03-01 06:00") & (col.index <= "2022-03-03 06:00")
    return col[window]


def test_non_core_gap_with_key_fetches_era5_once_and_fills():
    reg = _registry(_NoWindDirStation("2022-03-01", "2022-03-03"))
    hist = build_history(CHICAGO, YEARS, "station", reg)
    assert len(reg.reanalysis.calls) == len({y for _, y in reg.reanalysis.calls})  # once per year
    assert reg.reanalysis.calls
    assert (_gap_hours(hist) == Flag.FILLED_REANALYSIS).sum() >= 40
    assert "GAPS_UNFILLED" not in hist.stats.warning_codes()


def test_non_core_gap_without_key_continues_with_warning():
    reg = _registry(_NoWindDirStation("2022-03-01", "2022-03-03"), has_key=False)
    hist = build_history(CHICAGO, YEARS, "station", reg)
    assert reg.reanalysis.calls == []
    assert "GAPS_UNFILLED" in hist.stats.warning_codes()
    msgs = [w.message for w in hist.stats.warnings if w.code == "GAPS_UNFILLED"]
    assert any(v.WIND_DIR in m for m in msgs)
    assert (_gap_hours(hist) == Flag.MISSING).sum() >= 40


def test_core_gap_without_key_still_raises_before_power():
    from support.synth import make_registry

    reg = make_registry(has_key=False, gaps=[("2022-03-01", "2022-03-03")])
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "station", reg)
    assert reg.solar.calls == [] and reg.reanalysis.calls == []


def test_reanalysis_mode_ir_is_clark_allen_not_strd():
    reg = SourceRegistry.fakes()  # fake strd is a constant 300 W/m2
    hist = build_history(CHICAGO, YEARS, "reanalysis", reg)
    ir = hist.data.values[v.HORIZ_IR]
    assert not np.allclose(ir, 300.0)
    assert (hist.data.flags[v.HORIZ_IR] == Flag.DERIVED).all()
    expected = horizontal_ir(
        hist.data.values[v.DRY_BULB], hist.data.values[v.DEW_POINT], hist.data.values[v.OPAQUE_SKY]
    )
    np.testing.assert_allclose(ir, expected)


def test_power_hour_gaps_are_counted_in_gaps_unfilled():
    reg = SourceRegistry.fakes(station=FakeStationAdapter(), solar=_HoleySolar())
    hist = build_history(CHICAGO, YEARS, "station", reg)
    msgs = [w.message for w in hist.stats.warnings if w.code == "GAPS_UNFILLED"]
    assert any(v.GHI in m and "3 hour" in m for m in msgs)


def test_utc_years_needed_valid_time_returns_contiguous_range():
    got = timegrid.utc_years_needed([2022], 0.5, keyed_by="valid_time", margin_h=0.5)
    assert got == [2021, 2022, 2023]
