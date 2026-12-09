"""Time-zone lookup (T10, PLAN D21)."""

from __future__ import annotations

import warnings

import pytest

from meteoman.stations import OceanTimeZoneWarning, standard_offset_h, zone_name


@pytest.mark.parametrize(
    ("name", "lat", "lon", "offset"),
    [
        ("Chicago", 41.88, -87.63, -6.0),
        ("Madrid", 40.42, -3.70, 1.0),
        ("Mumbai", 19.07, 72.88, 5.5),
        ("Kathmandu", 27.72, 85.32, 5.75),
        ("Adelaide", -34.93, 138.60, 9.5),
        ("Honolulu (no DST)", 21.32, -157.94, -10.0),
        ("Dublin (negative DST in tzdata)", 53.35, -6.26, 0.0),
        ("Sydney (DST in January)", -33.87, 151.21, 10.0),
    ],
)
def test_standard_offsets(name, lat, lon, offset):
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # no warning on land
        assert standard_offset_h(lat, lon) == offset


def test_offset_is_standard_not_summer_time():
    # Chicago is UTC-5 in July; the standard offset is the winter one.
    assert zone_name(41.88, -87.63) == "America/Chicago"
    assert standard_offset_h(41.88, -87.63) == -6.0


@pytest.mark.parametrize(("lat", "lon", "expected"), [(0.0, -30.0, -2.0), (-40.0, -120.0, -8.0)])
def test_ocean_falls_back_to_nominal_meridian_with_warning(lat, lon, expected):
    assert zone_name(lat, lon) is None
    with pytest.warns(OceanTimeZoneWarning, match="round"):
        assert standard_offset_h(lat, lon) == expected


@pytest.mark.parametrize(("lat", "lon"), [(91.0, 0.0), (0.0, 181.0), (-91.0, 0.0)])
def test_out_of_range_coordinates_raise(lat, lon):
    with pytest.raises(ValueError):
        standard_offset_h(lat, lon)
