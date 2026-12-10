"""TMY assembly: splice, Feb 29 removal, smoothing across month boundaries, re-derive."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman import psychro
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.timegrid import epw_fields, lst_grid
from meteoman.tmy.assemble import TEMPLATE_YEAR, assemble
from meteoman.tmy.method import InsufficientHistory

TZ = -6.0
YEARS = range(2018, 2023)  # 2020 is a leap year
COLS = [
    v.DRY_BULB,
    v.DEW_POINT,
    v.REL_HUMIDITY,
    v.PRESSURE,
    v.WIND_SPEED,
    v.WIND_DIR,
    v.OPAQUE_SKY,
    v.GHI,
    v.DNI,
    v.DHI,
    v.HORIZ_IR,
    v.WET_BULB,
    v.HUMIDITY_RATIO,
    v.ENTHALPY,
]


def _history(per_year, years=YEARS, tz=TZ, seed=3) -> HourlyData:
    """A history whose columns are constants per year (``per_year[year]``) plus random solar."""
    grid = lst_grid(f"{years[0]}-01-01", f"{years[-1]}-12-31", tz)
    year = epw_fields(grid, tz)[0]
    rng = np.random.default_rng(seed)
    vals = pd.DataFrame(index=grid, columns=COLS, dtype=float)
    for col in COLS:
        vals[col] = 0.0
    for y in years:
        mask = year == y
        for col, val in per_year(y).items():
            vals.loc[mask, col] = val
    for col in (v.GHI, v.DNI, v.DHI):
        vals[col] = rng.uniform(0.0, 900.0, len(grid))
    flags = pd.DataFrame(np.full(vals.shape, Flag.OBSERVED, dtype=np.uint8), grid, vals.columns)
    qcf = pd.DataFrame(False, index=grid, columns=vals.columns)
    return HourlyData(values=vals, flags=flags, sources={}, qc_failed=qcf)


def _basic(y):
    return {
        v.DRY_BULB: 10.0 + (y - 2018),
        v.DEW_POINT: 5.0,
        v.PRESSURE: 100000.0,
        v.WIND_SPEED: 3.0,
        v.WIND_DIR: 180.0,
        v.OPAQUE_SKY: 4.0,
    }


def _out_fields(a):
    return epw_fields(a.hourly.values.index, TZ)


def test_8760_rows_with_leap_source_years_and_no_feb_29():
    data = _history(_basic)
    chosen = {m: (2020 if m in (1, 2, 3) else 2019) for m in range(1, 13)}
    a = assemble(data, TZ, chosen)
    assert len(a.hourly.values) == 8760
    year, month, day, hour = _out_fields(a)
    assert set(year) == {TEMPLATE_YEAR}
    assert not ((month == 2) & (day == 29)).any()
    assert (month == 2).sum() == 28 * 24
    assert (hour == 24).sum() == 365 and hour.min() == 1
    # source year per row follows the chosen map
    for m in range(1, 13):
        assert (a.source_year[month == m] == chosen[m]).all()


def test_template_row_order_is_calendar_order_and_contiguous():
    a = assemble(_history(_basic), TZ, dict.fromkeys(range(1, 13), 2019))
    idx = a.hourly.values.index
    assert (idx[1:] - idx[:-1] == pd.Timedelta(hours=1)).all()


def test_smoothing_a_6_k_step_is_monotone_over_12_hours():
    # Jan from 10 C, Feb from 16 C, everything else from the 10 C year
    def per_year(y):
        return {**_basic(y), v.DRY_BULB: 10.0 if y == 2019 else 16.0}

    data = _history(per_year)
    chosen = {m: 2019 for m in range(1, 13)}
    chosen[2] = 2021
    a = assemble(data, TZ, chosen)
    db = a.hourly.values[v.DRY_BULB].to_numpy()
    boundary = 31 * 24  # first Feb row
    window = db[boundary - 6 : boundary + 6]
    w = (np.arange(12) + 1) / 13
    assert np.allclose(window, 10.0 + 6.0 * w)
    assert (np.diff(window) > 0).all()
    # nothing else near it moved: January before and February after the window are untouched
    assert (db[6 : boundary - 6] == 10.0).all()  # rows 0-5 belong to the Dec-Jan boundary
    assert (db[boundary + 6 : boundary + 24 * 5] == 16.0).all()
    assert a.smoothed[boundary - 6 : boundary + 6].all()


def test_solar_is_unchanged_byte_for_byte():
    data = _history(_basic)
    chosen = {m: 2018 + m % 5 for m in range(1, 13)}
    a = assemble(data, TZ, chosen)
    year, month, day, hour = epw_fields(data.values.index, TZ)
    for col in (v.GHI, v.DNI, v.DHI):
        want = []
        for m in range(1, 13):
            sel = (year == chosen[m]) & (month == m) & ~((month == 2) & (day == 29))
            want.append(data.values[col].to_numpy()[sel])
        assert np.concatenate(want).tobytes() == a.hourly.values[col].to_numpy().tobytes()


def test_unsmoothed_rows_are_exact_copies_and_smoothed_rows_flagged_derived():
    def per_year(y):
        return {**_basic(y), v.DRY_BULB: 10.0 + 2 * (y - 2018)}

    data = _history(per_year)
    chosen = {m: 2018 + m % 5 for m in range(1, 13)}
    a = assemble(data, TZ, chosen)
    assert a.smoothed.sum() == 12 * 12  # 12 boundaries x 12 hours, all neighbours available
    keep = ~a.smoothed
    flags = a.hourly.flags[v.DRY_BULB].to_numpy()
    assert (flags[keep] == Flag.OBSERVED).all()
    assert (flags[a.smoothed] == Flag.DERIVED).all()
    # an untouched row equals its source row
    year, month, day, _ = epw_fields(data.values.index, TZ)
    sel = (year == chosen[5]) & (month == 5)
    src = data.values.loc[sel, [v.GHI, v.REL_HUMIDITY]].to_numpy()
    mid = _out_fields(a)[1] == 5
    got = a.hourly.values.loc[mid, [v.GHI, v.REL_HUMIDITY]].to_numpy()
    plain = ~a.smoothed[mid]
    assert plain.sum() == 31 * 24 - 12
    assert got[plain].tobytes() == src[plain].tobytes()


def test_wind_direction_blends_through_north_not_through_south():
    def per_year(y):
        return {**_basic(y), v.WIND_DIR: 350.0 if y == 2019 else 10.0}

    data = _history(per_year)
    chosen = {m: 2019 for m in range(1, 13)}
    chosen[2] = 2021
    a = assemble(data, TZ, chosen)
    boundary = 31 * 24
    d = a.hourly.values[v.WIND_DIR].to_numpy()[boundary - 6 : boundary + 6]
    off_north = np.minimum(d, 360.0 - d)  # angular distance from north
    assert (off_north <= 10.0 + 1e-9).all()
    assert (d >= 350.0 - 1e-9).any() and (d <= 10.0 + 1e-9).any()


def test_calm_hours_stay_calm_with_direction_zero():
    def per_year(y):
        return {**_basic(y), v.WIND_SPEED: 0.0, v.WIND_DIR: 0.0}

    a = assemble(_history(per_year), TZ, dict.fromkeys(range(1, 13), 2019))
    assert (a.hourly.values[v.WIND_DIR] == 0.0).all()
    assert (a.hourly.values[v.WIND_SPEED] == 0.0).all()


def test_psychrometric_columns_are_rederived_on_smoothed_rows():
    def per_year(y):
        return {**_basic(y), v.DRY_BULB: 10.0 if y == 2019 else 16.0, v.DEW_POINT: 4.0}

    data = _history(per_year)
    chosen = {m: 2019 for m in range(1, 13)}
    chosen[2] = 2021
    a = assemble(data, TZ, chosen)
    boundary = 31 * 24
    rows = slice(boundary - 6, boundary + 6)
    t = a.hourly.values[v.DRY_BULB].to_numpy()[rows]
    p = a.hourly.values[v.PRESSURE].to_numpy()[rows]
    w = psychro.w_from_dew_point(np.minimum(4.0, t), p)
    assert np.allclose(a.hourly.values[v.HUMIDITY_RATIO].to_numpy()[rows], w)
    assert np.allclose(a.hourly.values[v.ENTHALPY].to_numpy()[rows], psychro.enthalpy(t, w))
    wb = a.hourly.values[v.WET_BULB].to_numpy()[rows]
    assert (wb <= t + 1e-9).all()
    rh = a.hourly.values[v.REL_HUMIDITY].to_numpy()[rows]
    assert ((rh >= 0) & (rh <= 100)).all()
    assert (a.hourly.values[v.DEW_POINT].to_numpy()[rows] <= t + 1e-9).all()
    # a row far from any boundary keeps the source's (here: placeholder 0) derived values
    assert a.hourly.values[v.WET_BULB].iloc[15 * 24] == 0.0


def test_missing_neighbour_hours_hold_the_nearest_spliced_value():
    # the earliest year is chosen for Jan, so there is no Dec of the year before it for B
    data = _history(_basic)
    chosen = dict.fromkeys(range(1, 13), 2019)
    chosen[1] = 2018
    a = assemble(data, TZ, chosen)
    assert len(a.hourly.values) == 8760
    start = a.hourly.values[v.DRY_BULB].to_numpy()
    # last 6 h of Dec (11 C): B is held at the first Jan hour (10 C) so they are blended
    w = (np.arange(6) + 1) / 13
    assert np.allclose(start[-6:], 11.0 * (1 - w) + 10.0 * w)
    # first 6 Jan hours: A = Jan 2020 (12 C) continues Dec 2019, B = spliced value (10 C)
    w = (np.arange(6, 12) + 1) / 13
    assert np.allclose(start[:6], 12.0 * (1 - w) + 10.0 * w)
    assert a.hold_used


def test_hold_is_not_used_when_every_neighbour_is_available():
    chosen = dict.fromkeys(range(1, 13), 2019)
    assert not assemble(_history(_basic), TZ, chosen).hold_used


def test_first_year_january_and_last_year_december_are_fully_smoothed():
    # Jan from the first year, Dec from the last: both continuations of the Dec->Jan boundary
    # are outside the history. Distinct values per year; a 6 K step from Dec to Jan.
    def per_year(y):
        return {**_basic(y), v.DRY_BULB: 20.0 if y == 2022 else 14.0}

    data = _history(per_year)
    chosen = dict.fromkeys(range(1, 13), 2020)
    chosen[1], chosen[12] = 2018, 2022
    a = assemble(data, TZ, chosen)
    db = a.hourly.values[v.DRY_BULB].to_numpy()
    window = np.concatenate([db[-6:], db[:6]])  # Dec hours 19-24, then Jan hours 1-6
    assert a.smoothed[-6:].all() and a.smoothed[:6].all()  # all 12 hours smoothed
    assert (np.diff(window) < 0).all()  # monotone from 20 C down to 14 C
    assert np.diff(window).max() <= 0 and np.abs(np.diff(window)).max() <= 6 / 13 + 1e-9
    assert (window > 14.0).all() and (window < 20.0).all()
    assert a.hold_used


def test_nan_continuation_holds_the_nearest_spliced_value():
    data = _history(_basic)
    year, month, day, hour = epw_fields(data.values.index, TZ)
    # Jan 2019 (10 + 1 = 11 C) continued by Feb 2019's first hours, which are missing
    miss = (year == 2019) & (month == 2) & (day == 1) & (hour <= 6)
    data.values.loc[miss, v.DRY_BULB] = np.nan
    chosen = dict.fromkeys(range(1, 13), 2019)
    chosen[2] = 2021  # Feb is 13 C, Jan is 11 C
    a = assemble(data, TZ, chosen)
    db = a.hourly.values[v.DRY_BULB].to_numpy()
    b = 31 * 24
    w = (np.arange(6, 12) + 1) / 13
    assert np.allclose(db[b : b + 6], 11.0 * (1 - w) + 13.0 * w)  # A held at 11 C
    assert np.isfinite(db).all() and a.hold_used


def test_whole_month_of_nan_source_values_is_never_invented():
    data = _history(_basic)
    year, month, _day, _h = epw_fields(data.values.index, TZ)
    data.values.loc[(year == 2021) & (month == 2), v.DRY_BULB] = np.nan
    chosen = dict.fromkeys(range(1, 13), 2019)
    chosen[2] = 2021
    a = assemble(data, TZ, chosen)
    db = a.hourly.values[v.DRY_BULB]
    # the held value is itself missing, so the hours of Feb stay as spliced (NaN); the hours
    # before it blend the Jan source with a held (NaN) B and so stay as spliced too
    assert db.isna().sum() == 28 * 24
    assert len(a.hourly.values) == 8760


def test_chosen_must_name_every_month():
    with pytest.raises(ValueError, match="12 months"):
        assemble(_history(_basic), TZ, {1: 2019})


def test_source_year_outside_the_history_is_reported():
    chosen = dict.fromkeys(range(1, 13), 2019)
    chosen[6] = 1999
    with pytest.raises(InsufficientHistory, match="month 6"):
        assemble(_history(_basic), TZ, chosen)


@pytest.mark.parametrize("tz", [0.0, 5.5, -9.0])
def test_other_offsets_give_8760_rows(tz):
    data = _history(_basic, tz=tz)
    a = assemble(data, tz, dict.fromkeys(range(1, 13), 2020))
    assert len(a.hourly.values) == 8760
    assert a.hourly.values.index[0] == lst_grid("2017-01-01", "2017-12-31", tz)[0]
