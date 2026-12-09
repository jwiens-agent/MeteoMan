import dataclasses

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.sources.base import SourceAdapter, SourceData, SourceKind


def test_flag_codes():
    assert [f.value for f in Flag] == [0, 1, 2, 3, 4, 5, 9]
    assert Flag.MISSING == 9 and Flag.OBSERVED == 0


def test_site_frozen_with_defaults():
    s = Site(lat=41.98, lon=-87.9, elevation_m=200.0, tz_offset_h=-6, name="O'Hare")
    assert s.country is None and s.station_id is None and s.wmo_id is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.lat = 0  # type: ignore[misc]
    assert Site(0, 0, 0, 5.75, "n").tz_offset_h == 5.75


def test_variable_names_unique_and_complete():
    assert len(set(v.ALL_VARIABLES)) == len(v.ALL_VARIABLES) == 25
    assert v.DRY_BULB == "dry_bulb_c" and v.ENTHALPY == "enthalpy_j_kg"
    assert v.DERIVED_VARIABLES == {v.WET_BULB, v.HUMIDITY_RATIO, v.ENTHALPY}


def _grid(start="2023-01-01 00:00", periods=6):
    return pd.date_range(start, periods=periods, freq="h", tz="UTC")


def test_empty_defaults():
    grid = _grid()
    hd = HourlyData.empty(grid)
    assert list(hd.values.columns) == list(v.ALL_VARIABLES)
    assert hd.values.index.equals(grid)
    assert hd.values.isna().all().all()
    assert (hd.flags.to_numpy() == Flag.MISSING).all()
    assert all(dt == np.dtype(np.uint8) for dt in hd.flags.dtypes)
    assert not hd.qc_failed.to_numpy().any()
    assert all(dt == np.dtype(bool) for dt in hd.qc_failed.dtypes)
    assert hd.sources == {}


def test_empty_custom_columns_and_independent_frames():
    hd = HourlyData.empty(_grid(), (v.DRY_BULB, v.GHI))
    assert list(hd.values.columns) == [v.DRY_BULB, v.GHI]
    hd.values.iloc[0, 0] = 1.0
    hd.flags.iloc[0, 0] = Flag.OBSERVED
    assert np.isnan(hd.values.iloc[0, 1]) and hd.flags.iloc[0, 1] == Flag.MISSING


def test_rejects_non_utc_or_naive_index():
    with pytest.raises(ValueError):
        HourlyData.empty(pd.date_range("2023-01-01", periods=3, freq="h"))
    with pytest.raises(ValueError):
        HourlyData.empty(pd.date_range("2023-01-01", periods=3, freq="h", tz="US/Central"))


def test_rejects_mismatched_frames():
    hd = HourlyData.empty(_grid(), (v.DRY_BULB,))
    with pytest.raises(ValueError):
        HourlyData(hd.values, hd.flags.iloc[:-1], {}, hd.qc_failed)
    with pytest.raises(ValueError):
        HourlyData(hd.values, hd.flags, {}, hd.qc_failed.rename(columns={v.DRY_BULB: "x"}))


def test_fill_counts_hand_built_example():
    # Interval ends 2023-01-31 22:00 .. 2023-02-01 02:00 UTC (5 hours), UTC months.
    grid = pd.date_range("2023-01-31 22:00", periods=5, freq="h", tz="UTC")
    hd = HourlyData.empty(grid, (v.DRY_BULB, v.GHI))
    hd.flags[v.DRY_BULB] = np.array(
        [Flag.OBSERVED, Flag.OBSERVED, Flag.INTERPOLATED, Flag.FILLED_REANALYSIS, Flag.OBSERVED],
        dtype=np.uint8,
    )
    # GHI stays MISSING everywhere.
    c = hd.fill_counts(0.0)
    assert list(c.columns) == ["variable", "year", "month", "flag", "count"]
    got = {(r.variable, r.year, r.month, r.flag): r.count for r in c.itertuples()}
    # Interval ending 00:00 on Feb 1 covers 23:00-24:00 of Jan 31 -> January.
    assert got == {
        (v.DRY_BULB, 2023, 1, 0): 2,  # ends 22:00 and 23:00
        (v.DRY_BULB, 2023, 1, 1): 1,  # ends 00:00 Feb 1 -> Jan
        (v.DRY_BULB, 2023, 2, 0): 1,  # ends 02:00
        (v.DRY_BULB, 2023, 2, 2): 1,  # ends 01:00
        (v.GHI, 2023, 1, 9): 3,
        (v.GHI, 2023, 2, 9): 2,
    }
    assert c["count"].sum() == 10


def test_fill_counts_uses_lst_months_and_year_boundary():
    # Site at UTC-6. LST hour 24 of Dec 31 = 00:00 Jan 1 LST = 06:00 UTC Jan 1.
    grid = pd.date_range("2023-01-01 05:00", periods=3, freq="h", tz="UTC")  # 23,24,01 LST
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    hd.flags[v.DRY_BULB] = np.uint8(Flag.OBSERVED)
    got = {(r.year, r.month): r.count for r in hd.fill_counts(tz_offset_h=-6).itertuples()}
    assert got == {(2022, 12): 2, (2023, 1): 1}
    got_utc = {(r.year, r.month): r.count for r in hd.fill_counts(0.0).itertuples()}
    assert got_utc == {(2023, 1): 3}


def test_fill_counts_fractional_offset():
    # UTC+5:30; interval end 18:30 UTC on Jan 31 = 00:00 Feb 1 LST -> covers Jan 31 LST.
    grid = pd.DatetimeIndex(["2023-01-31 18:30", "2023-01-31 19:30"], tz="UTC")
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    got = {(r.year, r.month): r.count for r in hd.fill_counts(tz_offset_h=5.5).itertuples()}
    assert got == {(2023, 1): 1, (2023, 2): 1}


def test_fill_counts_empty():
    hd = HourlyData.empty(_grid(periods=0), (v.DRY_BULB,))
    c = hd.fill_counts(0.0)
    assert len(c) == 0 and list(c.columns) == ["variable", "year", "month", "flag", "count"]


def test_fill_counts_full_year_totals():
    grid = pd.date_range("2023-01-01 01:00", "2024-01-01 00:00", freq="h", tz="UTC")
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    c = hd.fill_counts(0.0)
    assert c["count"].sum() == 8760
    assert set(c["month"]) == set(range(1, 13)) and set(c["year"]) == {2023}
    assert c.set_index("month")["count"].loc[2] == 28 * 24


def test_source_types():
    assert SourceKind.STATION == "station" and str(SourceKind.SOLAR) == "solar"
    assert {k.value for k in SourceKind} == {"station", "reanalysis", "solar"}
    data = SourceData("x", pd.DataFrame(), False, {})
    assert data.source == "x" and data.raw_obs is False


def test_source_adapter_protocol_structural():
    class Fake:
        name = "fake"
        kind = SourceKind.STATION
        licence = "CC0"
        attribution = "a"
        citation = "c"
        variables = frozenset({v.DRY_BULB})

        def available_years(self, site):
            return range(2000, 2024)

        def fetch_year(self, site, year, variables):
            return SourceData("fake", pd.DataFrame(), False, {})

    assert isinstance(Fake(), SourceAdapter)
    assert not isinstance(object(), SourceAdapter)
