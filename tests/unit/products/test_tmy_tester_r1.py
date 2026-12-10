"""Tester round 1 for T22: Dec->Jan hold, usable-year counting, fill totals (own synthetic data)."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest
from support.synth import make_registry
from test_tmy import _run, _station_request

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.epw.reader import read_epw_file
from meteoman.products.tmy import HOLD_NOTE, RequestRejected
from meteoman.timegrid import epw_fields, lst_grid
from meteoman.tmy.assemble import assemble

TZ = -6.0
YEARS = list(range(2018, 2023))  # 2020 is a leap year
# Distinct dry-bulb level per source year so every splice and hold is observable.
LEVEL = {2018: 14.0, 2019: 3.0, 2020: 7.0, 2021: 11.0, 2022: 20.0}
_COLS = [v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.WIND_DIR, v.OPAQUE_SKY]


def _history() -> HourlyData:
    grid = lst_grid("2018-01-01", "2022-12-31", TZ)
    year = epw_fields(grid, TZ)[0]
    vals = pd.DataFrame(0.0, index=grid, columns=_COLS)
    vals[v.PRESSURE] = 100000.0
    vals[v.WIND_SPEED] = 2.0
    for y, lvl in LEVEL.items():
        vals.loc[year == y, v.DRY_BULB] = lvl
        vals.loc[year == y, v.DEW_POINT] = lvl - 5.0
    flags = pd.DataFrame(np.full(vals.shape, Flag.OBSERVED, dtype=np.uint8), grid, vals.columns)
    qcf = pd.DataFrame(False, index=grid, columns=vals.columns)
    return HourlyData(values=vals, flags=flags, sources={}, qc_failed=qcf)


def _db(a) -> np.ndarray:
    return a.hourly.values[v.DRY_BULB].to_numpy()


def test_jan_first_year_dec_last_year_all_12_hours_monotone_and_hold_reported():
    chosen = dict.fromkeys(range(1, 13), 2020)
    chosen[1], chosen[12] = 2018, 2022  # Dec 20 C -> Jan 14 C, both continuations outside range
    a = assemble(_history(), TZ, chosen)
    db = _db(a)
    window = np.concatenate([db[-6:], db[:6]])
    assert a.smoothed[-6:].all() and a.smoothed[:6].all()
    steps = np.diff(window)
    assert (steps < 0).all()
    assert np.abs(steps).max() <= 6 / 13 + 1e-9
    assert a.hold_used
    # nothing outside the window is touched by the Dec->Jan blend
    assert db[100] == LEVEL[2018]


def test_hold_not_reported_when_chosen_months_have_neighbours_on_both_sides():
    chosen = dict.fromkeys(range(1, 13), 2020)
    a = assemble(_history(), TZ, chosen)
    assert not a.hold_used


def test_nan_neighbour_holds_nearest_spliced_value_and_stays_finite():
    h = _history()
    year, month, day, hour = epw_fields(h.values.index, TZ)
    # Jan 2019 (3 C) is followed in its own year by Feb 2019; blank Feb 1's first 6 hours.
    h.values.loc[(year == 2019) & (month == 2) & (day == 1) & (hour <= 6), v.DRY_BULB] = np.nan
    chosen = dict.fromkeys(range(1, 13), 2020)
    chosen[1], chosen[2] = 2019, 2021  # Jan 3 C -> Feb 11 C
    a = assemble(h, TZ, chosen)
    db = _db(a)
    jan_end = db[31 * 24 - 6 : 31 * 24]
    feb_start = db[31 * 24 : 31 * 24 + 6]
    assert np.isfinite(db).all()
    assert a.hold_used
    # Jan 2019's continuation into Feb (hours 1-6 of Feb 2019) is NaN, so for Feb's first hours
    # it is replaced by the nearest spliced value, Jan's last hour (3 C): 3 -> Feb 11 C ramp.
    weights = (np.arange(6, 12) + 1) / 13
    assert np.allclose(feb_start, 3.0 * (1 - weights) + 11.0 * weights)
    # Jan's last hours blend toward Feb 2021's real lead-in (Jan 2021, 11 C): no hold needed.
    w_jan = (np.arange(6) + 1) / 13
    assert np.allclose(jan_end, 3.0 * (1 - w_jan) + 11.0 * w_jan)


def test_candidate_years_is_per_month_and_min_over_months_is_the_usable_count(tmp_path):
    from meteoman.tmy.tmy3 import candidate_years  # noqa: PLC0415

    registry = make_registry(gaps=[("2021-03-01", "2021-03-25")])
    res = _run(tmp_path, _station_request(2019, 2023), registry)
    c2 = read_epw_file(res.files[0]).header.comments_2
    assert "Usable years: 4 of 5." in c2  # March has 4 candidates, every other month 5
    assert callable(candidate_years)


def test_one_thin_month_rejects_a_three_year_range(tmp_path):
    registry = make_registry(gaps=[("2021-03-01", "2021-03-25")])
    with pytest.raises(RequestRejected, match=r"Only 2 usable year"):
        _run(tmp_path, _station_request(2019, 2021), registry)


def test_thin_month_pushes_ten_year_range_below_few_years_limit(tmp_path):
    clean = _run(tmp_path, _station_request(2013, 2022), make_registry(), job_id="a")
    assert not [w for w in clean.report.warnings if w.code == "FEW_YEARS"]
    gappy = _run(
        tmp_path,
        _station_request(2013, 2022),
        make_registry(gaps=[("2021-03-01", "2021-03-25")]),
        job_id="b",
    )
    few = [w for w in gappy.report.warnings if w.code == "FEW_YEARS"]
    assert len(few) == 1 and "Only 9 usable year" in few[0].message
    assert "Usable years: 9 of 10." in read_epw_file(gappy.files[0]).header.comments_2


def test_fill_totals_agree_between_comments_and_report_with_leap_source_years(tmp_path):
    gaps = [("2019-12-31", "2020-01-02")]
    for y in (2020, 2021, 2022, 2023, 2024):
        gaps += [(f"{y}-02-27", f"{y}-03-02"), (f"{y}-07-04", f"{y}-07-05")]
    res = _run(tmp_path, _station_request(2019, 2024), make_registry(gaps=gaps))
    c2 = read_epw_file(res.files[0]).header.comments_2
    interp = int(re.search(r"Short gaps interpolated: (\d+) values", c2).group(1))
    era = int(re.search(r"Gaps filled from ERA5: (\d+) values", c2).group(1))
    assert interp + era > 0
    assert interp == sum(s.interpolated for s in res.report.fill)
    assert era == sum(s.filled_reanalysis for s in res.report.fill)


def test_hold_note_in_comments_and_report_match_the_assembly(tmp_path):
    res = _run(tmp_path, _station_request(2019, 2024))
    chosen = {t.month: t.source_year for t in res.report.tmy.months}
    edge = chosen[1] == 2019 or chosen[12] == 2024
    c2 = read_epw_file(res.files[0]).header.comments_2
    assert (HOLD_NOTE in c2) == edge == (HOLD_NOTE in res.report.tmy.smoothing)
