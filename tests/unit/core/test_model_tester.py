"""Tester: independent checks of HourlyData.fill_counts and the section 1 types."""

import dataclasses

import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site


def test_fill_counts_hand_built() -> None:
    grid = pd.date_range("2023-02-28 23:00", periods=3, freq="h", tz="UTC")
    # interval ends 23:00, 00:00, 01:00 -> Feb, Feb (ends 00:00 Mar 1 covers 23:00 Feb), Mar
    hd = HourlyData.empty(grid, (v.DRY_BULB, v.GHI))
    hd.flags[v.DRY_BULB] = [0, 0, 2]
    hd.flags[v.GHI] = [9, 9, 9]
    df = hd.fill_counts(0.0)
    got = {(r.variable, r.year, r.month, r.flag): r.count for r in df.itertuples()}
    assert got == {
        (v.DRY_BULB, 2023, 2, 0): 2,
        (v.DRY_BULB, 2023, 3, 2): 1,
        (v.GHI, 2023, 2, 9): 2,
        (v.GHI, 2023, 3, 9): 1,
    }
    assert sum(got.values()) == 6


def test_fill_counts_local_offset() -> None:
    grid = pd.date_range("2023-01-01 06:00", periods=2, freq="h", tz="UTC")  # ends 06,07 UTC
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    df = hd.fill_counts(tz_offset_h=-6)  # local ends 00:00 Jan 1 (covers Dec 31 23h) and 01:00
    got = {(r.year, r.month): r.count for r in df.itertuples()}
    assert got == {(2022, 12): 1, (2023, 1): 1}


def test_empty_defaults() -> None:
    grid = pd.date_range("2023-01-01 01:00", periods=4, freq="h", tz="UTC")
    hd = HourlyData.empty(grid)
    assert set(hd.values.columns) == set(hd.flags.columns) == set(hd.qc_failed.columns)
    assert hd.values.isna().all().all()
    assert (hd.flags.to_numpy() == Flag.MISSING).all()
    assert hd.flags.dtypes.eq("uint8").all()
    assert not hd.qc_failed.to_numpy().any()


def test_rejects_non_utc_and_mismatch() -> None:
    naive = pd.date_range("2023-01-01", periods=2, freq="h")
    with pytest.raises(ValueError):
        HourlyData.empty(naive)
    grid = pd.date_range("2023-01-01", periods=2, freq="h", tz="UTC")
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    with pytest.raises(ValueError):
        HourlyData(hd.values, hd.flags.iloc[:1], {}, hd.qc_failed)


def test_section1_types() -> None:
    assert v.DRY_BULB == "dry_bulb_c" and v.GHI == "ghi_wh_m2" and v.ENTHALPY == "enthalpy_j_kg"
    assert [int(f) for f in Flag] == [0, 1, 2, 3, 4, 5, 9]
    assert Flag.MODELLED == 3 and Flag.SOURCE_GRIDDED == 5
    s = Site(1.0, 2.0, 3.0, 5.5, "n")
    assert s.country is None and s.station_id is None and s.wmo_id is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.lat = 5  # type: ignore[misc]


def test_source_protocol() -> None:
    from meteoman.sources.base import SourceAdapter, SourceData, SourceKind

    assert [k.value for k in SourceKind] == ["station", "reanalysis", "solar"]
    assert {f.name for f in dataclasses.fields(SourceData)} == {
        "source",
        "frame",
        "raw_obs",
        "meta",
    }

    class Dummy:
        name = "d"
        kind = SourceKind.STATION
        licence = attribution = citation = ""
        variables = frozenset()

        def available_years(self, site):
            return None

        def fetch_year(self, site, year, variables):
            raise NotImplementedError

    assert isinstance(Dummy(), SourceAdapter)
    assert not isinstance(object(), SourceAdapter)
