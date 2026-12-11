"""History pipeline end to end on the offline fakes (PLAN T18)."""

from __future__ import annotations

import pandas as pd
import pytest
from support.synth import ADELAIDE, AUCKLAND, CHICAGO, GREENWICH, make_registry

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.errors import SourceUnavailable
from meteoman.core.model import Flag
from meteoman.pipeline import ProcessingOptions, build_history
from meteoman.preprocess.regularise import regularise
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeStationAdapter
from meteoman.sources.power import PowerFormatError
from meteoman.sources.registry import SourceRegistry

# These tests are about the T32 per-value rules (non-US stations may run in station mode).
pytestmark = pytest.mark.usefixtures("t32_rules")


def _flag_total(history, flag: Flag) -> int:
    return int((history.data.flags == flag).to_numpy().sum())


def test_fixture_station_three_days_end_to_end():
    station = FakeStationAdapter.from_psv()
    registry = SourceRegistry.fakes(station=station)
    hist = build_history(CHICAGO, range(2023, 2024), "station", registry)

    # the fixture's reports regularised on the same grid, as the pipeline does it
    frame = station.fetch_year(CHICAGO, 2023, station.variables).frame
    reports = frame.drop(columns=[c for c in frame if c.endswith("_source_code")])
    expected = regularise(reports, hist.data.values.index, source="fake-ghcnh").data

    observed = hist.data.flags[v.DRY_BULB] == Flag.OBSERVED
    assert observed.sum() > 40  # three days of hourly METARs
    assert observed.sum() == (expected.flags[v.DRY_BULB] == Flag.OBSERVED).sum()
    got = hist.data.values.loc[observed, v.DRY_BULB]
    want = expected.values.loc[observed, v.DRY_BULB]
    pd.testing.assert_series_equal(got, want)

    # three days of data in a year: the rest is filled from ERA5 and counted
    counts = hist.stats.fill_counts
    assert counts.loc[counts["flag"] == Flag.FILLED_REANALYSIS, "count"].sum() > 8000
    assert "MONTH_EXCLUDED" in hist.stats.warning_codes()
    assert len(hist.data.values) == 8760
    assert hist.stats.mode == "station"
    assert {u.role for u in hist.stats.sources} >= {"station", "solar", "gap-fill"}


def test_reports_lose_source_code_columns_before_regularise(monkeypatch):
    seen = []
    import meteoman.pipeline.history as mod

    real = mod.regularise

    def spy(reports, grid, **kw):
        seen.append(list(reports.columns))
        return real(reports, grid, **kw)

    monkeypatch.setattr(mod, "regularise", spy)
    build_history(CHICAGO, range(2022, 2023), "station", make_registry())
    assert seen and not [c for c in seen[0] if c.endswith(ghcnh_mod.SOURCE_CODE_SUFFIX)]
    assert ghcnh_mod.OBS_TIME in seen[0] and ghcnh_mod.REPORT_TYPE in seen[0]


def test_gap_free_station_history_needs_no_key_and_no_era5():
    registry = make_registry(has_key=False)
    hist = build_history(CHICAGO, range(2022, 2023), "station", registry)
    assert registry.reanalysis.calls == []
    assert _flag_total(hist, Flag.FILLED_REANALYSIS) == 0
    assert hist.stats.excluded_months == []
    assert hist.data.flags[v.DRY_BULB].eq(Flag.OBSERVED).mean() > 0.98
    # solar from POWER, flagged as gridded, no fallback warning
    assert (hist.data.flags[v.GHI] == Flag.SOURCE_GRIDDED).any()
    assert "SOLAR_FALLBACK_ERA5" not in hist.stats.warning_codes()
    assert hist.stats.solar_by_year == {2022: "fake-power", 2023: "fake-power"}


def test_long_gap_without_key_fails_right_after_station_fetch():
    registry = make_registry(has_key=False, gaps=[("2022-03-01", "2022-03-03")])
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, range(2022, 2023), "station", registry)
    assert registry.station.calls  # the station was fetched ...
    assert registry.solar.calls == []  # ... and nothing else was called
    assert registry.reanalysis.calls == []


def test_short_gap_is_interpolated_and_needs_no_key():
    registry = make_registry(has_key=False, gaps=[("2022-03-01 10:00", "2022-03-01 14:00")])
    hist = build_history(CHICAGO, range(2022, 2023), "station", registry)
    assert registry.reanalysis.calls == []
    counts = hist.stats.fill_counts
    assert counts.loc[counts["flag"] == Flag.INTERPOLATED, "count"].sum() > 0


def test_pre_2001_year_uses_era5_solar_without_power():
    registry = make_registry()
    hist = build_history(CHICAGO, range(2000, 2001), "station", registry)
    assert [y for _, y in registry.solar.calls] == [2001]  # 2000 is before POWER; 2001 is not
    assert "SOLAR_FALLBACK_ERA5" in hist.stats.warning_codes()
    assert hist.stats.solar_by_year == {2000: "fake-era5", 2001: "fake-power"}
    assert (hist.data.flags[v.GHI] == Flag.SOURCE_GRIDDED).any()
    assert hist.data.sources[v.GHI] == "fake-power+fake-era5"


def test_pre_2001_without_key_fails_after_station_fetch():
    registry = make_registry(has_key=False)
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, range(2000, 2001), "station", registry)
    assert registry.station.calls and [y for _, y in registry.solar.calls] == []


@pytest.mark.parametrize(
    "error",
    [SourceUnavailable("down"), PowerFormatError("bad reply")],
    ids=lambda e: type(e).__name__,
)
def test_power_failure_falls_back_to_era5_solar(error):
    registry = make_registry(solar_error=error)
    hist = build_history(CHICAGO, range(2022, 2023), "station", registry)
    assert "SOLAR_FALLBACK_ERA5" in hist.stats.warning_codes()
    assert set(hist.stats.solar_by_year.values()) == {"fake-era5"}
    assert registry.reanalysis.calls
    ghi = hist.data.values[v.GHI]
    assert ghi.max() > 300 and ghi.min() >= 0


def test_power_failure_in_one_year_only_replaces_that_year():
    registry = make_registry(solar_error=SourceUnavailable("down"), solar_fail_years=[2023])
    hist = build_history(CHICAGO, range(2022, 2023), "station", registry)
    assert hist.stats.solar_by_year == {2022: "fake-power", 2023: "fake-era5"}
    assert hist.data.sources[v.GHI] == "fake-power+fake-era5"


def test_credentials_missing_from_era5_solar_fallback_propagates():
    registry = make_registry(has_key=False, solar_error=SourceUnavailable("down"))
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, range(2022, 2023), "station", registry)


def test_reanalysis_mode_is_all_gridded():
    registry = make_registry()
    hist = build_history(CHICAGO, range(2022, 2023), "reanalysis", registry)
    assert registry.station.calls == []
    flags = hist.data.flags
    assert (flags == Flag.OBSERVED).to_numpy().sum() == 0
    assert (flags[v.DRY_BULB] == Flag.SOURCE_GRIDDED).all()
    assert "REANALYSIS_SMOOTHS_EXTREMES" in hist.stats.warning_codes()
    assert hist.stats.regularise == {}
    assert _flag_total(hist, Flag.FILLED_REANALYSIS) == 0


def test_reanalysis_mode_without_key_fails_before_any_fetch():
    registry = make_registry(has_key=False)
    with pytest.raises(CredentialsMissing):
        build_history(CHICAGO, range(2022, 2023), "reanalysis", registry)
    assert registry.reanalysis.calls == [] and registry.solar.calls == []


def test_progress_is_monotonic_and_ends_at_one():
    events = []
    registry = make_registry(gaps=[("2022-03-01", "2022-03-03")])
    build_history(
        CHICAGO, range(2022, 2023), "station", registry, progress=lambda s, f: events.append((s, f))
    )
    fractions = [f for _, f in events]
    assert fractions == sorted(fractions)
    assert fractions[0] == 0.0 and events[-1] == ("derive", 1.0)
    stages = [s for s, _ in events]
    for stage in ("fetch", "regularise", "qc", "fill", "derive"):
        assert stage in stages


def test_progress_is_monotonic_in_reanalysis_mode():
    events = []
    build_history(
        CHICAGO,
        range(2022, 2023),
        "reanalysis",
        make_registry(),
        progress=lambda s, f: events.append((s, f)),
    )
    fractions = [f for _, f in events]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0


@pytest.mark.parametrize("site", [CHICAGO, ADELAIDE, GREENWICH, AUCKLAND], ids=lambda s: s.name)
def test_utc_years_follow_d10a_per_source(site):
    registry = make_registry()
    years = range(2022, 2023)
    build_history(site, years, "station", registry)
    tz = site.tz_offset_h
    want_station = timegrid.utc_years_needed(years, tz, keyed_by="valid_time", margin_h=0.5)
    want_solar = timegrid.utc_years_needed(years, tz, keyed_by="interval_start")
    assert sorted(y for _, y in registry.station.calls) == want_station
    assert sorted(y for _, y in registry.solar.calls) == want_solar


def test_history_grid_and_columns_are_complete():
    hist = build_history(ADELAIDE, range(2022, 2024), "station", make_registry())
    idx = hist.data.values.index
    assert idx.equals(timegrid.lst_grid("2022-01-01", "2023-12-31", 9.5))
    assert len(idx) == 2 * 8760
    for col in (v.REL_HUMIDITY, v.WET_BULB, v.ENTHALPY, v.ETR_HORIZ):
        assert col in hist.data.values.columns
    assert not hist.data.values[v.DRY_BULB].isna().any()


def test_stats_report_qc_and_flag_counts():
    hist = build_history(CHICAGO, range(2022, 2023), "station", make_registry())
    assert set(hist.stats.qc_counts.columns) >= {"variable", "year", "month", "check", "count"}
    assert set(hist.stats.flag_counts.columns) == {"variable", "year", "month", "flag", "count"}
    assert hist.stats.years == [2022]
    assert {u.name for u in hist.stats.sources} == {"fake-ghcnh", "fake-power"}
    assert all(u.licence and u.attribution for u in hist.stats.sources)


def test_invalid_arguments():
    registry = make_registry()
    with pytest.raises(ValueError, match="mode"):
        build_history(CHICAGO, range(2022, 2023), "tmy", registry)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="years"):
        build_history(CHICAGO, range(2022, 2022), "station", registry)
    with pytest.raises(ValueError, match="max_fill_share"):
        ProcessingOptions(max_fill_share=2.0)


def test_adapters_are_not_called_for_years_they_do_not_cover():
    station = FakeStationAdapter(years=range(2022, 2023))
    registry = SourceRegistry.fakes(station=station)
    build_history(CHICAGO, range(2022, 2023), "station", registry)
    assert [y for _, y in station.calls] == [2022]  # 2023 (needed at tz -6) is not covered
