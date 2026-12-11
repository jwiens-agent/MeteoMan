"""Tester scenarios for the T18 history pipeline (offline, behavioural)."""

from __future__ import annotations

import socket

import numpy as np
import pandas as pd
import pytest
from support.synth import CHICAGO, make_registry

from meteoman.core import variables as v
from meteoman.core.errors import SourceUnavailable
from meteoman.core.model import Flag, Site
from meteoman.pipeline import build_history
from meteoman.preprocess.regularise import regularise
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeStationAdapter
from meteoman.sources.power import PowerFormatError
from meteoman.sources.registry import SourceRegistry

# These tests are about the T32 per-value rules (non-US stations may run in station mode).
pytestmark = pytest.mark.usefixtures("t32_rules")

YEARS = range(2022, 2023)


class _SubUnavailable(SourceUnavailable):
    """A future subclass (e.g. ERA5 / GHCNh network errors after Cleanup 3)."""


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _site(tz: float) -> Site:
    return Site(
        lat=10.0, lon=0.0, elevation_m=5.0, tz_offset_h=tz, name=f"tz{tz}", station_id="TESTX"
    )


def _years(calls) -> list[int]:
    return sorted({y for _, y in calls})


def _count(hist, flag, var=None) -> int:
    f = hist.data.flags if var is None else hist.data.flags[[var]]
    return int((f == flag).to_numpy().sum())


# ---- 1. three-day fixture history -------------------------------------------------


def test_three_day_fixture_observed_equals_regularised_and_counts_reported():
    station = FakeStationAdapter.from_psv()
    hist = build_history(
        CHICAGO, range(2023, 2024), "station", SourceRegistry.fakes(station=station)
    )
    frame = station.fetch_year(CHICAGO, 2023, station.variables).frame
    reports = frame[[c for c in frame.columns if not c.endswith("_source_code")]]
    exp = regularise(reports, hist.data.values.index, source="x").data
    for var in (v.DRY_BULB, v.DEW_POINT):
        obs = hist.data.flags[var] == Flag.OBSERVED
        assert obs.sum() > 40
        assert (exp.flags[var] == Flag.OBSERVED).equals(obs)
        np.testing.assert_allclose(
            hist.data.values.loc[obs, var].to_numpy(), exp.values.loc[obs, var].to_numpy()
        )
    fc = hist.stats.fill_counts
    assert {"variable", "year", "month", "flag", "count"} <= set(fc.columns)
    filled = fc.loc[fc["flag"] == Flag.FILLED_REANALYSIS, "count"].sum()
    # every non-observed dry-bulb hour was filled from ERA5 and is counted
    n_missing = (hist.data.flags[v.DRY_BULB] == Flag.FILLED_REANALYSIS).sum()
    assert (
        fc.loc[
            (fc["flag"] == Flag.FILLED_REANALYSIS) & (fc["variable"] == v.DRY_BULB), "count"
        ].sum()
        == n_missing
    )
    assert filled >= n_missing > 8000
    assert not hist.data.values[v.DRY_BULB].isna().any()


# ---- 2. reanalysis mode ------------------------------------------------------------


def test_reanalysis_mode_no_observed_flags_and_warning():
    reg = make_registry()
    hist = build_history(CHICAGO, YEARS, "reanalysis", reg)
    assert _count(hist, Flag.OBSERVED) == 0
    assert (hist.data.flags[v.DRY_BULB] == Flag.SOURCE_GRIDDED).all()
    assert (hist.data.flags[v.WIND_SPEED] == Flag.SOURCE_GRIDDED).all()
    assert "REANALYSIS_SMOOTHS_EXTREMES" in hist.stats.warning_codes()
    assert reg.station.calls == []


# ---- 3. POWER failure subtypes -----------------------------------------------------


@pytest.mark.parametrize(
    "err",
    [SourceUnavailable("x"), PowerFormatError("x"), _SubUnavailable("x")],
    ids=["base", "power-format", "subclass"],
)
def test_power_failure_each_subtype_falls_back(err):
    reg = make_registry(solar_error=err)
    hist = build_history(CHICAGO, YEARS, "station", reg)
    assert "SOLAR_FALLBACK_ERA5" in hist.stats.warning_codes()
    assert set(hist.stats.solar_by_year.values()) == {"fake-era5"}
    assert hist.data.values[v.GHI].max() > 100
    assert not hist.data.values[v.GHI].isna().any()


def test_power_failure_in_reanalysis_mode_also_falls_back():
    reg = make_registry(solar_error=PowerFormatError("x"))
    hist = build_history(CHICAGO, YEARS, "reanalysis", reg)
    assert "SOLAR_FALLBACK_ERA5" in hist.stats.warning_codes()
    assert set(hist.stats.solar_by_year.values()) == {"fake-era5"}


def test_non_unavailable_solar_error_propagates():
    reg = make_registry(solar_error=RuntimeError("bug"))
    with pytest.raises(RuntimeError, match="bug"):
        build_history(CHICAGO, YEARS, "station", reg)


def test_credentials_missing_from_solar_adapter_propagates():
    reg = make_registry(solar_error=CredentialsMissing("no key"))
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "station", reg)


# ---- 4. pre-2001 -------------------------------------------------------------------


def test_pre_2001_uses_era5_solar():
    reg = make_registry()
    hist = build_history(CHICAGO, range(1999, 2000), "station", reg)
    assert hist.stats.solar_by_year[1999] == "fake-era5"
    assert 1999 not in _years(reg.solar.calls)
    assert "SOLAR_FALLBACK_ERA5" in hist.stats.warning_codes()
    assert hist.data.values[v.GHI].max() > 100


# ---- 5. credentials ----------------------------------------------------------------


def test_long_gap_no_key_fails_after_station_only():
    reg = make_registry(has_key=False, gaps=[("2022-03-01", "2022-03-03")])
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "station", reg)
    assert reg.station.calls
    assert reg.solar.calls == []
    assert reg.reanalysis.calls == []


def test_gap_free_no_key_succeeds():
    reg = make_registry(has_key=False)
    hist = build_history(CHICAGO, YEARS, "station", reg)
    assert reg.reanalysis.calls == []
    assert _count(hist, Flag.FILLED_REANALYSIS) == 0
    assert len(hist.data.values) == 8760


def test_long_gap_at_start_of_year_no_key_fails():
    reg = make_registry(has_key=False, gaps=[("2022-01-01", "2022-01-01 20:00")])
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "station", reg)
    assert reg.solar.calls == [] and reg.reanalysis.calls == []


def test_gap_of_exactly_six_hours_is_interpolated_without_key():
    reg = make_registry(has_key=False, gaps=[("2022-06-01 10:00", "2022-06-01 15:00")])
    hist = build_history(CHICAGO, YEARS, "station", reg)
    assert reg.reanalysis.calls == []
    assert _count(hist, Flag.INTERPOLATED) > 0


def test_missing_key_with_reanalysis_mode_fails_first():
    reg = make_registry(has_key=False)
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "reanalysis", reg)
    assert reg.station.calls == [] and reg.solar.calls == [] and reg.reanalysis.calls == []


# ---- 6. progress -------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["station", "reanalysis"])
@pytest.mark.parametrize("scenario", ["plain", "gap", "power-down", "pre2001"], ids=lambda s: s)
def test_progress_monotonic_ends_at_one(mode, scenario):
    kw = {}
    years = YEARS
    if scenario == "gap":
        kw["gaps"] = [("2022-03-01", "2022-03-03")]
    elif scenario == "power-down":
        kw["solar_error"] = SourceUnavailable("x")
    elif scenario == "pre2001":
        years = range(1999, 2000)
    events: list[tuple[str, float]] = []
    build_history(
        CHICAGO, years, mode, make_registry(**kw), progress=lambda s, f: events.append((s, f))
    )
    fr = [f for _, f in events]
    assert fr and all(0.0 <= f <= 1.0 for f in fr)
    assert all(b >= a for a, b in zip(fr, fr[1:], strict=False))
    assert fr[-1] == 1.0
    assert fr.count(1.0) >= 1


def test_progress_not_called_after_failure_and_none_callback_ok():
    events = []
    reg = make_registry(has_key=False, gaps=[("2022-03-01", "2022-03-03")])
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, YEARS, "station", reg, progress=lambda s, f: events.append(f))
    assert events and max(events) < 1.0
    build_history(CHICAGO, YEARS, "station", make_registry())  # progress=None


# ---- 7. source-code columns --------------------------------------------------------


def test_source_code_columns_dropped_before_regularise(monkeypatch):
    import meteoman.pipeline.history as mod

    seen: list[list[str]] = []
    real = mod.regularise

    def spy(reports, grid, **kw):
        seen.append(list(reports.columns))
        return real(reports, grid, **kw)

    monkeypatch.setattr(mod, "regularise", spy)
    station = FakeStationAdapter.from_psv()
    raw = station.fetch_year(CHICAGO, 2023, station.variables).frame
    assert any(c.endswith("_source_code") for c in raw.columns)  # precondition
    build_history(CHICAGO, range(2023, 2024), "station", SourceRegistry.fakes(station=station))
    assert seen
    for cols in seen:
        assert not [c for c in cols if c.endswith("_source_code")]


# ---- 8. D10a year selection --------------------------------------------------------

# (tz, station UTC years, POWER UTC years) for LST year 2023, hour-ending grid.
D10A = [
    (-12.0, [2023, 2024], [2023, 2024]),
    (-9.5, [2023, 2024], [2023, 2024]),
    (-6.0, [2023, 2024], [2023, 2024]),
    (-3.5, [2023, 2024], [2023, 2024]),
    (-0.5, [2023, 2024], [2023, 2024]),
    (0.0, [2023, 2024], [2023]),
    (1.0, [2022, 2023], [2022, 2023]),
    (5.75, [2022, 2023], [2022, 2023]),
    (9.5, [2022, 2023], [2022, 2023]),
    (14.0, [2022, 2023], [2022, 2023]),
]


@pytest.mark.parametrize("tz,station_years,power_years", D10A, ids=lambda x: str(x))
def test_d10a_years_per_source(tz, station_years, power_years):
    reg = make_registry()
    build_history(_site(tz), range(2023, 2024), "station", reg)
    assert _years(reg.station.calls) == station_years
    assert _years(reg.solar.calls) == power_years
    assert reg.reanalysis.calls == []


def test_multi_year_request_fetches_each_year_once():
    reg = make_registry()
    build_history(_site(-6.0), range(2021, 2023), "station", reg)
    ys = [y for _, y in reg.station.calls]
    assert sorted(ys) == [2021, 2022, 2023] and len(ys) == len(set(ys))


# ---- 9. misc -----------------------------------------------------------------------


def test_result_grid_is_complete_and_flags_match_values():
    hist = build_history(
        CHICAGO, YEARS, "station", make_registry(gaps=[("2022-05-01", "2022-05-04")])
    )
    vals, flags = hist.data.values, hist.data.flags
    assert len(vals) == 8760 and vals.index.equals(flags.index)
    assert vals.index.is_monotonic_increasing and vals.index.tz is not None
    assert not vals[v.DRY_BULB].isna().any()
    assert not pd.isna(flags[v.DRY_BULB]).any()
    assert _count(hist, Flag.FILLED_REANALYSIS, v.DRY_BULB) > 0


def test_invalid_arguments():
    reg = make_registry()
    with pytest.raises(ValueError):
        build_history(CHICAGO, YEARS, "tmy", reg)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        build_history(CHICAGO, range(0), "station", reg)
    with pytest.raises(ValueError):
        build_history(CHICAGO, range(2020, 2024, 2), "station", reg)
