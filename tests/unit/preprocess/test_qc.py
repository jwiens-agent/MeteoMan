"""T15 quality control acceptance tests (PLAN 3.3, section 8)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.preprocess.qc import QcConfig, qc
from meteoman.solar.position import interval_sun
from meteoman.timegrid import lst_grid

SITE = Site(lat=40.0, lon=0.0, elevation_m=0.0, tz_offset_h=0.0, name="t")
COLS = (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.WIND_DIR, v.TOTAL_SKY, v.GHI, v.DNI)
N = 24 * 30


def _hd(n: int = N, start: str = "2023-06-01", **over) -> HourlyData:
    grid = lst_grid(start, pd.Timestamp(start) + pd.Timedelta(days=n // 24 - 1), 0.0)
    hd = HourlyData.empty(grid, COLS)
    rng = np.random.default_rng(1)
    base = {
        # small noise so that nothing is accidentally "stuck"
        v.DRY_BULB: 15.0 + rng.uniform(-1, 1, n),
        v.DEW_POINT: 8.0 + rng.uniform(-1, 1, n),
        v.PRESSURE: 100000.0 + rng.uniform(-50, 50, n),
        v.WIND_SPEED: 3.0 + rng.uniform(-1, 1, n),
        v.WIND_DIR: rng.uniform(0, 360, n),
        v.TOTAL_SKY: rng.integers(0, 11, n).astype(float),
        v.GHI: np.zeros(n),
        v.DNI: np.zeros(n),
    }
    base.update(over)
    for c, arr in base.items():
        hd.values[c] = np.asarray(arr, dtype=float)
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


def _put(hd: HourlyData, col: str, i: int, value) -> None:
    hd.values.iloc[i, hd.values.columns.get_loc(col)] = value


def _failed(out: HourlyData, col: str) -> np.ndarray:
    return np.flatnonzero(out.qc_failed[col].to_numpy())


# ---- range ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("col", "bad_low", "bad_high", "ok_low", "ok_high"),
    [
        (v.DRY_BULB, -90.5, 60.5, -90.0, 60.0),
        (v.DEW_POINT, -90.5, 35.5, -90.0, 35.0),
        (v.PRESSURE, 29999.0, 110001.0, 30000.0, 110000.0),
        (v.WIND_SPEED, -0.1, 60.1, 0.0, 60.0),
        (v.WIND_DIR, -1.0, 360.5, 0.0, 360.0),
        (v.TOTAL_SKY, -1.0, 10.5, 0.0, 10.0),
    ],
)
def test_range_positive_and_negative(col, bad_low, bad_high, ok_low, ok_high):
    # Offsets of 20 h keep other checks (spike/stuck/consistency) out of the way.
    hd = _hd()
    for i, val in ((100, bad_low), (200, bad_high)):
        _put(hd, col, i, val)
    for i, val in ((300, ok_low), (400, ok_high)):
        _put(hd, col, i, val)
    # Boundary values would also look like spikes: switch the step check off here.
    huge = QcConfig(step_dry_bulb_k=1e9, step_dew_point_k=1e9, step_pressure_pa=1e9)
    out, stats = qc(hd, SITE, huge)
    assert out.qc_failed[col].iloc[[100, 200]].all()
    assert np.isnan(out.values[col].iloc[[100, 200]]).all()
    assert (out.flags[col].iloc[[100, 200]] == Flag.MISSING).all()
    # exactly the two outside values fail the range check; the boundary values pass it
    assert stats.total("range", col) == 2


def test_range_counts_per_variable_and_month():
    hd = _hd(n=24 * 61, start="2023-06-01")  # June + July
    _put(hd, v.WIND_SPEED, 10, 99.0)  # June
    _put(hd, v.WIND_SPEED, 24 * 30 + 10, 99.0)  # July
    _put(hd, v.WIND_SPEED, 24 * 30 + 50, 99.0)  # July
    _, stats = qc(hd, SITE)
    c = stats.counts
    c = c[(c["variable"] == v.WIND_SPEED) & (c["check"] == "range")]
    assert dict(zip(c["month"], c["count"], strict=True)) == {6: 1, 7: 2}


def test_ghi_and_dni_limits_use_extraterrestrial_values():
    hd = _hd()
    sun = interval_sun(hd.values.index, SITE.lat, SITE.lon, SITE.elevation_m)
    noon = int(np.argmax(sun["etr_horiz"].to_numpy()[:24]))
    limit = 1.1 * sun["etr_horiz"].iloc[noon] + 50.0
    dni_limit = sun["etr_dni"].iloc[noon]
    day2 = noon + 24
    _put(hd, v.GHI, noon, limit - 1.0)  # ok
    _put(hd, v.GHI, day2, limit + 1.0)  # fails
    _put(hd, v.DNI, noon, dni_limit - 1.0)  # ok
    _put(hd, v.DNI, day2, dni_limit + 1.0)  # fails
    out, stats = qc(hd, SITE)
    assert _failed(out, v.GHI).tolist() == [day2]
    assert _failed(out, v.DNI).tolist() == [day2]
    assert out.values[v.GHI].iloc[noon] == pytest.approx(limit - 1.0)
    assert stats.total("range", v.GHI) == 1


def test_ghi_at_night_and_negative_fail():
    hd = _hd()
    sun = interval_sun(hd.values.index, SITE.lat, SITE.lon, SITE.elevation_m)
    night = int(np.argmin(sun["etr_horiz"].to_numpy()[:24]))
    assert sun["etr_horiz"].iloc[night] == 0.0
    _put(hd, v.GHI, night, 51.0)  # above 0 * 1.1 + 50
    _put(hd, v.GHI, night + 24, 50.0)  # at the margin: ok
    _put(hd, v.GHI, night + 48, -1.0)
    out, _ = qc(hd, SITE)
    assert _failed(out, v.GHI).tolist() == [night, night + 48]


# ---- step ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("col", "base", "jump", "limit_ok"),
    [
        (v.DRY_BULB, 15.0, 12.0, 9.5),
        (v.DEW_POINT, 5.0, 12.0, 9.5),
        (v.PRESSURE, 100000.0, 1500.0, 900.0),
    ],
)
def test_spike_flags_only_the_spike_hour(col, base, jump, limit_ok):
    hd = _hd(**{col: np.full(N, base)})
    # noise to avoid stuck
    hd.values[col] = hd.values[col] + np.sin(np.arange(N)) * 0.1
    if col == v.DEW_POINT:
        hd.values[v.DRY_BULB] = 20.0 + np.sin(np.arange(N)) * 0.1 + 15.0
    if col == v.DRY_BULB:
        hd.values[v.DEW_POINT] = -10.0 + np.sin(np.arange(N))
    _put(hd, col, 100, hd.values[col].iloc[100] + jump)
    _put(hd, col, 200, hd.values[col].iloc[200] + limit_ok)  # below limit
    if col == v.DEW_POINT:  # DP spike must stay below DB so consistency is not involved
        pass
    out, stats = qc(hd, SITE)
    assert _failed(out, col).tolist() == [100]
    assert stats.total("step", col) == 1
    assert not out.qc_failed.drop(columns=[col]).to_numpy().any()


def test_step_negative_spike_and_sustained_jump():
    hd = _hd()
    _put(hd, v.DRY_BULB, 50, hd.values[v.DRY_BULB].iloc[50] - 15.0)  # downward spike
    # sustained jump of +12 K from hour 300 on: no spike, nothing flagged there
    hd.values.iloc[300:, hd.values.columns.get_loc(v.DRY_BULB)] += 12.0
    hd.values.iloc[300:, hd.values.columns.get_loc(v.DEW_POINT)] += 12.0
    out, _ = qc(hd, SITE)
    assert _failed(out, v.DRY_BULB).tolist() == [50]


def test_step_edges_and_missing_neighbour_are_not_flagged():
    hd = _hd()
    _put(hd, v.DRY_BULB, 0, 40.0)  # first value: only one neighbour
    _put(hd, v.DRY_BULB, N - 1, -30.0)  # last value
    _put(hd, v.DRY_BULB, 100, 40.0)  # spike with NaN neighbour
    _put(hd, v.DRY_BULB, 101, np.nan)
    out, _ = qc(hd, SITE)
    assert _failed(out, v.DRY_BULB).size == 0


def test_step_is_computed_after_range_check():
    # An out-of-range neighbour is removed first and therefore cannot make its neighbours spikes.
    hd = _hd()
    _put(hd, v.DRY_BULB, 100, 80.0)  # range failure (> 60)
    out, stats = qc(hd, SITE)
    assert _failed(out, v.DRY_BULB).tolist() == [100]
    assert stats.total("step") == 0


# ---- stuck ---------------------------------------------------------------------------------


def _set_run(hd: HourlyData, col: str, start: int, length: int, value: float) -> None:
    hd.values.iloc[start : start + length, hd.values.columns.get_loc(col)] = value


@pytest.mark.parametrize("col", [v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED])
def test_stuck_twelve_hours_fails_eleven_passes(col):
    hd = _hd()
    if col == v.DEW_POINT:
        pass
    _set_run(hd, col, 100, 12, 5.0)  # exactly 12: fails
    _set_run(hd, col, 300, 11, 5.0)  # 11: passes
    out, stats = qc(hd, SITE)
    assert _failed(out, col).tolist() == list(range(100, 112))
    assert stats.total("stuck", col) == 12


def test_stuck_run_broken_by_nan_is_not_stuck():
    hd = _hd()
    _set_run(hd, v.DRY_BULB, 100, 20, 5.0)
    _put(hd, v.DRY_BULB, 108, np.nan)  # runs of 8 and 11
    out, _ = qc(hd, SITE)
    assert _failed(out, v.DRY_BULB).size == 0


def test_calm_spell_of_20_hours_is_not_stuck():
    hd = _hd()
    _set_run(hd, v.WIND_SPEED, 100, 20, 0.0)
    out, stats = qc(hd, SITE)
    assert _failed(out, v.WIND_SPEED).size == 0
    assert stats.total("stuck") == 0
    assert (out.values[v.WIND_SPEED].iloc[100:120] == 0.0).all()


def test_stuck_nonzero_wind_speed_is_stuck_but_calm_hours_around_it_are_not():
    hd = _hd()
    _set_run(hd, v.WIND_SPEED, 100, 5, 0.0)
    _set_run(hd, v.WIND_SPEED, 105, 15, 2.0)
    out, _ = qc(hd, SITE)
    assert _failed(out, v.WIND_SPEED).tolist() == list(range(105, 120))


def test_stuck_threshold_is_configurable():
    hd = _hd()
    _set_run(hd, v.DRY_BULB, 100, 6, 5.0)
    out, _ = qc(hd, SITE, QcConfig(stuck_hours=6))
    assert _failed(out, v.DRY_BULB).tolist() == list(range(100, 106))


# ---- consistency ---------------------------------------------------------------------------


def test_dp_slightly_above_db_is_corrected_and_counted():
    hd = _hd()
    db = hd.values[v.DRY_BULB].iloc[100]
    _put(hd, v.DEW_POINT, 100, db + 0.3)
    out, stats = qc(hd, SITE)
    assert out.values[v.DEW_POINT].iloc[100] == pytest.approx(db)
    assert not out.qc_failed[v.DEW_POINT].iloc[100]
    assert out.flags[v.DEW_POINT].iloc[100] == Flag.OBSERVED
    assert stats.total("consistency_corrected", v.DEW_POINT) == 1
    assert stats.total("consistency") == 0
    assert stats.n_corrected == 1
    assert stats.n_failed == 0


def test_dp_two_kelvin_above_db_fails():
    hd = _hd()
    db = hd.values[v.DRY_BULB].iloc[100]
    _put(hd, v.DEW_POINT, 100, db + 2.0)
    out, stats = qc(hd, SITE)
    assert np.isnan(out.values[v.DEW_POINT].iloc[100])
    assert out.qc_failed[v.DEW_POINT].iloc[100]
    assert stats.total("consistency", v.DEW_POINT) == 1
    assert stats.n_corrected == 0


def test_dp_at_band_edge_and_below_db():
    hd = _hd()
    db = hd.values[v.DRY_BULB]
    _put(hd, v.DEW_POINT, 100, db.iloc[100] + 0.5)  # in band: corrected
    _put(hd, v.DEW_POINT, 101, db.iloc[101] + 0.51)  # outside: fails
    _put(hd, v.DEW_POINT, 102, db.iloc[102])  # equal: untouched, not counted
    _put(hd, v.DEW_POINT, 103, db.iloc[103] - 3.0)  # below: untouched
    out, stats = qc(hd, SITE)
    assert _failed(out, v.DEW_POINT).tolist() == [101]
    assert stats.total("consistency_corrected") == 1
    assert out.values[v.DEW_POINT].iloc[103] == pytest.approx(db.iloc[103] - 3.0)


def test_consistency_skips_missing_dry_bulb():
    hd = _hd()
    _put(hd, v.DRY_BULB, 100, np.nan)
    _put(hd, v.DEW_POINT, 100, 16.5)  # above the neighbouring DB values, but DB is unknown
    out, _ = qc(hd, SITE)
    assert _failed(out, v.DEW_POINT).size == 0


def test_custom_correction_band():
    hd = _hd()
    _put(hd, v.DEW_POINT, 100, hd.values[v.DRY_BULB].iloc[100] + 1.0)
    out, stats = qc(hd, SITE, QcConfig(dp_correction_band_k=1.5))
    assert stats.n_corrected == 1
    assert not out.qc_failed[v.DEW_POINT].any()


# ---- general -------------------------------------------------------------------------------


def test_defaults_match_plan_3_3():
    c = QcConfig()
    assert c.dry_bulb_range_c == (-90.0, 60.0)
    assert c.dew_point_range_c == (-90.0, 35.0)
    assert c.pressure_range_pa == (30000.0, 110000.0)
    assert c.wind_speed_range_ms == (0.0, 60.0)
    assert c.wind_dir_range_deg == (0.0, 360.0)
    assert c.sky_cover_range_tenths == (0.0, 10.0)
    assert (c.ghi_etr_factor, c.ghi_margin_wm2) == (1.1, 50.0)
    assert (c.step_dry_bulb_k, c.step_dew_point_k, c.step_pressure_pa) == (10.0, 10.0, 1000.0)
    assert c.stuck_hours == 12
    assert c.stuck_excluded_wind_speed == 0.0
    assert c.dp_correction_band_k == 0.5
    with pytest.raises(ValueError, match="stuck_hours"):
        QcConfig(stuck_hours=1)


def test_clean_data_untouched_and_input_not_modified():
    hd = _hd()
    before = hd.values.copy()
    out, stats = qc(hd, SITE)
    assert stats.counts.empty
    assert list(stats.counts.columns) == ["variable", "year", "month", "check", "count"]
    assert not out.qc_failed.to_numpy().any()
    pd.testing.assert_frame_equal(out.values, before)
    pd.testing.assert_frame_equal(hd.values, before)
    assert out.values is not hd.values


def test_existing_qc_failed_preserved_and_nan_not_counted():
    hd = _hd()
    _put(hd, v.WIND_SPEED, 5, np.nan)
    hd.qc_failed.iloc[5, hd.qc_failed.columns.get_loc(v.WIND_SPEED)] = True
    out, stats = qc(hd, SITE)
    assert out.qc_failed[v.WIND_SPEED].iloc[5]
    assert stats.counts.empty


def test_missing_columns_are_skipped():
    grid = lst_grid("2023-06-01", "2023-06-02", 0.0)
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    hd.values[v.DRY_BULB] = 100.0
    out, stats = qc(hd, SITE)
    assert stats.total("range") == len(grid)
    assert out.values[v.DRY_BULB].isna().all()


def test_failure_counted_once_and_in_local_month():
    # Value fails range and would also be stuck: counted once, under range.
    site = Site(lat=40.0, lon=0.0, elevation_m=0.0, tz_offset_h=-5.0, name="t")
    grid = lst_grid("2023-01-01", "2023-02-28", -5.0)
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    hd.values[v.DRY_BULB] = np.linspace(0.0, 10.0, len(grid))
    hd.values.iloc[:15, 0] = 70.0
    # last hour of January in LST = hour 24 of Jan 31 = interval end Feb 1 00:00 LST
    k = int(np.flatnonzero(grid == pd.Timestamp("2023-02-01 05:00", tz="UTC"))[0])
    hd.values.iloc[k, 0] = 99.0
    out, stats = qc(hd, site)
    c = stats.counts
    assert set(c["check"]) == {"range"}
    assert dict(zip(c["month"], c["count"], strict=True)) == {1: 15 + 1}
    assert stats.n_failed == int(out.qc_failed.to_numpy().sum())


@pytest.mark.parametrize("bad", [-0.1, float("nan"), float("inf"), float("-inf")])
def test_dp_correction_band_must_be_finite_and_non_negative(bad):
    with pytest.raises(ValueError, match="dp_correction_band_k"):
        QcConfig(dp_correction_band_k=bad)


def test_dp_correction_band_edge_is_exact():
    hd = _hd(48)
    _put(hd, v.DRY_BULB, 5, 10.0)
    _put(hd, v.DEW_POINT, 5, 10.5)  # exactly the band: corrected, not failed
    out, _ = qc(hd, SITE, QcConfig())
    assert 5 not in _failed(out, v.DEW_POINT)
    assert out.values[v.DEW_POINT].iloc[5] == 10.0
    assert QcConfig(dp_correction_band_k=0.0).dp_correction_band_k == 0.0


# ---- band endpoint over decimal-resolution inputs -------------------------------------------

_SPOT_DB = ["0.6", "31.7", "-1.1", "-8.3", "-32.2", "-0.4", "-0.8"]
# DP = DB + 0.6 must stay <= the 35 degC dew-point range limit, so the sweep stops at 34.4.
_SWEEP_DB = [f"{i}e-1" for i in range(-600, 345)]


def _band_case(db_text: list[str], offset_tenths: int):
    """Run the real qc() with DB parsed from text and DP = DB + offset (also parsed from text)."""
    n_sweep = len(db_text)
    n = (n_sweep // 24 + 1) * 24
    db = np.array([float(t) for t in db_text])
    dp = np.array([float(f"{round(float(t) * 10) + offset_tenths}e-1") for t in db_text])
    # Pad by mirroring the tail so no step or stuck failure can reach the checked rows.
    pad = n - n_sweep
    assert pad <= n_sweep
    db_full = np.concatenate([db, db[::-1][:pad]])
    dp_full = np.concatenate([dp, dp[::-1][:pad]])
    hd = _hd(n=n, **{v.DRY_BULB: db_full, v.DEW_POINT: dp_full})
    out, stats = qc(hd, SITE)
    return db, dp, out, stats, n_sweep, n


@pytest.mark.parametrize("db_text", [[t] * 1 for t in _SPOT_DB])
def test_band_endpoint_spot_values(db_text):
    # A short ramp around the spot value so the real qc() sees plausible neighbours.
    base = round(float(db_text[0]) * 10)
    ramp = [f"{base + k}e-1" for k in range(-24, 25)]
    db, _dp, out, stats, n, n_all = _band_case(ramp, 5)
    assert stats.total("consistency_corrected", v.DEW_POINT) == n_all
    assert np.allclose(out.values[v.DEW_POINT].to_numpy()[:n], db)


def test_band_endpoint_full_sweep_inclusive():
    db, _dp, out, stats, n, n_all = _band_case(_SWEEP_DB, 5)
    got = out.values[v.DEW_POINT].to_numpy()[:n]
    assert (got == db).all()  # corrected to DB exactly
    assert not out.qc_failed[v.DEW_POINT].to_numpy()[:n].any()
    assert (out.flags[v.DEW_POINT].to_numpy()[:n] == Flag.OBSERVED).all()
    assert stats.total("consistency_corrected", v.DEW_POINT) == n_all
    assert stats.total("consistency", v.DEW_POINT) == 0


def test_band_endpoint_full_sweep_just_outside_fails():
    _db, _dp, out, stats, n, n_all = _band_case(_SWEEP_DB, 6)
    assert np.isnan(out.values[v.DEW_POINT].to_numpy()[:n]).all()
    assert out.qc_failed[v.DEW_POINT].to_numpy()[:n].all()
    assert stats.total("consistency", v.DEW_POINT) == n_all
    assert stats.total("consistency_corrected", v.DEW_POINT) == 0
