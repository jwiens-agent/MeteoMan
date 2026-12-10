"""Tester round 1 for T18: independent scenarios for the architect's changes 1-4."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from support.synth import CHICAGO, make_registry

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

YEARS = range(2022, 2024)


class _StationWithHole(FakeStationAdapter):
    """Station with one variable missing for a UTC range, in every year."""

    def __init__(self, column: str, start: str, end: str) -> None:
        super().__init__()
        self._col = column
        self._r = (pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC"))

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        t = data.frame[ghcnh_mod.OBS_TIME]
        lo, hi = (x.replace(year=year) for x in self._r)
        data.frame.loc[(t >= lo) & (t < hi), self._col] = np.nan
        return data


class _SolarWithHoles(FakeSolarAdapter):
    def __init__(self, n: int) -> None:
        super().__init__()
        self._n = n

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        if year == 2023:
            rows = list(range(500, 500 + 7 * self._n, 7))
            data.frame.iloc[rows, data.frame.columns.get_loc(v.GHI)] = np.nan
        return data


def _reg(station, has_key):
    return SourceRegistry.fakes(
        station=station,
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


@pytest.mark.parametrize("column", [v.PRECIP, v.WIND_DIR])
def test_non_core_gap_with_key_fetches_era5_once_per_year_and_flags_fill(column):
    reg = _reg(_StationWithHole(column, "2022-05-10", "2022-05-13"), has_key=True)
    hist = build_history(CHICAGO, YEARS, "station", reg)
    years_fetched = [y for _, y in reg.reanalysis.calls]
    assert years_fetched, "ERA5 should have been fetched for a non-core gap"
    assert len(years_fetched) == len(set(years_fetched))
    flags = hist.data.flags[column]
    assert (flags == Flag.FILLED_REANALYSIS).sum() > 0
    assert "GAPS_UNFILLED" not in hist.stats.warning_codes()


@pytest.mark.parametrize("column", [v.PRECIP, v.WIND_DIR])
def test_non_core_gap_without_key_makes_no_era5_fetch_and_warns(column):
    reg = _reg(_StationWithHole(column, "2022-05-10", "2022-05-13"), has_key=False)
    hist = build_history(CHICAGO, YEARS, "station", reg)
    assert reg.reanalysis.calls == []
    assert reg.solar.calls  # POWER was reached: the run did continue
    msgs = [w.message for w in hist.stats.warnings if w.code == "GAPS_UNFILLED"]
    assert any(column in m for m in msgs)
    assert "SOLAR_FALLBACK_ERA5" not in hist.stats.warning_codes()
    assert (hist.data.flags[column] == Flag.FILLED_REANALYSIS).sum() == 0


def test_core_gap_without_key_raises_before_power_is_called():
    reg = make_registry(has_key=False, gaps=[("2022-07-01", "2022-07-04")])
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "station", reg)
    assert reg.solar.calls == []
    assert reg.reanalysis.calls == []


def test_reanalysis_mode_ir_equals_clark_allen_and_is_derived():
    reg = SourceRegistry.fakes()
    hist = build_history(CHICAGO, YEARS, "reanalysis", reg)
    ir = hist.data.values[v.HORIZ_IR].to_numpy()
    assert not np.allclose(ir, 300.0)  # the fake strd is 300 W/m2
    assert (hist.data.flags[v.HORIZ_IR] == Flag.DERIVED).all()
    expected = horizontal_ir(
        hist.data.values[v.DRY_BULB], hist.data.values[v.DEW_POINT], hist.data.values[v.OPAQUE_SKY]
    )
    np.testing.assert_allclose(ir, np.asarray(expected))


def test_station_mode_ir_is_derived_too():
    hist = build_history(CHICAGO, YEARS, "station", make_registry())
    assert (hist.data.flags[v.HORIZ_IR] == Flag.DERIVED).all()


@pytest.mark.parametrize("n", [1, 4])
def test_power_hour_gaps_reported_with_exact_count(n):
    reg = SourceRegistry.fakes(station=FakeStationAdapter(), solar=_SolarWithHoles(n))
    hist = build_history(CHICAGO, YEARS, "station", reg)
    msgs = [w.message for w in hist.stats.warnings if w.code == "GAPS_UNFILLED"]
    assert any(v.GHI in m and f"{n} hour" in m for m in msgs), msgs


def test_clean_run_has_no_gaps_unfilled():
    hist = build_history(CHICAGO, YEARS, "station", make_registry())
    assert "GAPS_UNFILLED" not in hist.stats.warning_codes()


def test_gaps_unfilled_code_is_registered():
    from meteoman.report.codes import human_message

    assert "hours" in human_message("GAPS_UNFILLED")


@pytest.mark.parametrize("tz", [-12.0, -6.0, 0.0, 5.5, 13.0])
@pytest.mark.parametrize("years", [[2022], [2020, 2021, 2022, 2023], [2021, 2022]])
def test_utc_years_needed_is_contiguous(tz, years):
    for keyed_by in ("valid_time", "interval_start"):
        got = timegrid.utc_years_needed(years, tz, keyed_by=keyed_by, margin_h=0.5)
        assert got == sorted(got)
        assert got == list(range(got[0], got[-1] + 1))
        assert min(years) - 1 <= got[0] <= min(years)
        assert max(years) <= got[-1] <= max(years) + 1


def test_utc_years_needed_spans_three_years_for_valid_time_with_margin():
    assert timegrid.utc_years_needed([2022], 0.5, keyed_by="valid_time", margin_h=0.5) == [
        2021,
        2022,
        2023,
    ]
