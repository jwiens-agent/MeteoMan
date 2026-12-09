"""Time-zone lookup (T10, PLAN D21)."""

from __future__ import annotations

import warnings
import zoneinfo

import pytest

from meteoman.stations import OceanTimeZoneWarning, standard_offset_h, zone_name
from meteoman.stations import timezone as tz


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


ASUNCION = (-25.28, -57.63)


@pytest.mark.parametrize(("year", "offset"), [(2026, -3.0), (2025, -3.0), (2024, -4.0)])
def test_asuncion_follows_the_year(year, offset):
    # Paraguay moved to permanent UTC-3 in Oct 2024; the year picks the tzdata rules in force.
    assert zone_name(*ASUNCION) == "America/Asuncion"
    assert standard_offset_h(*ASUNCION, year=year) == offset


def test_year_is_keyword_only_and_defaults_to_current_utc_year():
    from datetime import UTC, datetime

    with pytest.raises(TypeError):
        standard_offset_h(*ASUNCION, 2024)  # type: ignore[misc]
    year = datetime.now(UTC).year
    assert standard_offset_h(41.88, -87.63) == standard_offset_h(41.88, -87.63, year=year)


def test_zone_comes_from_tzdata_package_not_host_tzpath(monkeypatch):
    # With an empty host TZPATH ...
    monkeypatch.setattr(zoneinfo, "TZPATH", ())
    tz._zone.cache_clear()
    try:
        zoneinfo.ZoneInfo.clear_cache()
        # the tzdata-backed loader does not look at the host TZPATH at all
        assert tz._zone("America/Asuncion").key == "America/Asuncion"
        assert standard_offset_h(*ASUNCION, year=2026) == -3.0
        assert standard_offset_h(27.72, 85.32) == 5.75
    finally:
        tz._zone.cache_clear()


def test_zone_loader_is_cached_and_reads_tzdata_resource(monkeypatch):
    import tzdata

    seen = []
    real = tz.resources.files

    def spy(pkg):
        seen.append(pkg)
        return real(pkg)

    monkeypatch.setattr(tz.resources, "files", spy)
    tz._zone.cache_clear()
    try:
        a = tz._zone("Europe/Madrid")
        b = tz._zone("Europe/Madrid")
        assert a is b and seen == ["tzdata"]
        assert tzdata.__name__ == "tzdata"
    finally:
        tz._zone.cache_clear()
