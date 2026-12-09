"""EPW -> pipeline types: ``to_hourly`` tests (T6)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from canned import COMMENTS, canned_epw, canned_hourly  # noqa: E402

from meteoman.core import variables as v  # noqa: E402
from meteoman.core.model import Flag  # noqa: E402
from meteoman.epw import fields as f  # noqa: E402
from meteoman.epw import from_hourly, to_hourly, write_epw  # noqa: E402
from meteoman.epw.reader import read_epw, read_epw_file  # noqa: E402

FIXTURES = Path(__file__).parents[2] / "fixtures" / "epw"
GOLDEN = FIXTURES / "golden_3row.epw"


def test_site_and_grid_from_the_golden():
    site, hourly = to_hourly(read_epw(GOLDEN.read_text(), check_rows=False))
    assert (site.lat, site.lon, site.elevation_m, site.tz_offset_h) == (41.9, -87.9, 201.5, -6.0)
    assert site.name == "Chicago Ohare" and site.country == "USA" and site.wmo_id == "725300"
    assert hourly.values.index.equals(canned_hourly().values.index)  # UTC interval ends
    assert str(hourly.values.index.tz) == "UTC"


def test_values_and_flags_from_the_golden():
    _, h = to_hourly(read_epw(GOLDEN.read_text(), check_rows=False))
    assert h.values[v.DRY_BULB].tolist() == [-5.0, -5.6, -6.0]
    assert h.flags[v.DRY_BULB].tolist() == [  # noqa: E501
        Flag.OBSERVED,
        Flag.INTERPOLATED,
        Flag.FILLED_REANALYSIS,
    ]
    assert h.flags[v.GHI].tolist() == [Flag.SOURCE_GRIDDED] * 3
    assert h.flags[v.DNI].tolist() == [Flag.FILLED_REANALYSIS] * 3  # H8 is shared; first wins
    assert h.flags[v.DHI].tolist() == [Flag.DERIVED] * 3
    assert h.flags[v.PRECIP].tolist() == [Flag.OBSERVED, Flag.OBSERVED, Flag.MISSING]
    assert (h.flags[v.VISIBILITY] == Flag.MISSING).all() and h.values[v.VISIBILITY].isna().all()
    assert h.flags.dtypes.eq(np.uint8).all()
    assert not h.qc_failed.to_numpy().any()
    assert set(h.values.columns) <= set(v.ALL_VARIABLES)


def test_written_again_through_the_builder_gives_the_same_text():
    text = GOLDEN.read_text()
    epw = read_epw(text, check_rows=False)
    site, hourly = to_hourly(epw)
    h = epw.header
    again = from_hourly(
        site,
        hourly,
        (h.comments_1, h.comments_2),
        data_periods=h.data_periods,
        leap=h.leap_year_observed,
        ground_temperatures=h.ground_temperatures,
    )
    assert write_epw(again, check=False) == text


def test_hour_24_is_midnight_of_the_next_day():
    epw = read_epw_file(FIXTURES / "real_year_small.epw")
    _, h = to_hourly(epw)
    assert h.values.index[0] == pd.Timestamp("2023-01-01 07:00", tz="UTC")  # tz -6, hour 1
    assert h.values.index[-1] == pd.Timestamp("2023-01-02 06:00", tz="UTC")  # hour 24
    assert h.values.index.is_unique and len(h.values) == 24


def test_fractional_time_zone_and_placeholder_ids():
    text = GOLDEN.read_text().replace("-6.0,201.5", "5.5,201.5").replace("725300", "999999")
    text = text.replace("USA,MeteoMan", "-,MeteoMan")
    site, h = to_hourly(read_epw(text, check_rows=False))
    assert site.tz_offset_h == 5.5 and site.wmo_id is None and site.country is None
    assert h.values.index[0] == pd.Timestamp("2022-12-31 19:30", tz="UTC")


def test_tmyx_layout_months_from_different_years():
    _, h = to_hourly(read_epw_file(FIXTURES / "tmyx_small.epw"))
    assert len(h.values) == 288 and h.values.index.is_unique
    assert sorted({t.year for t in h.values.index}) == [1998, 1999, 2001, 2004, 2005, 2007, 2009,
                                                        2011, 2012, 2013, 2016, 2018]  # fmt: skip


def test_third_party_flags_use_the_source_letter():
    # the fixture's flags are A7... (observed); change dry bulb pair to E8 and B8
    lines = (FIXTURES / "real_year_small.epw").read_text().split("\n")
    r = lines[8].split(",")
    r[5] = "E8B8" + r[5][4:]
    lines[8] = ",".join(r)
    r = lines[9].split(",")
    r[5] = "Z9" + r[5][2:]  # unknown letter, value present: modelled
    lines[9] = ",".join(r)
    r = lines[10].split(",")  # noqa: E501
    r[5] = "short"  # not 44 characters: no pair information
    lines[10] = ",".join(r)
    _, h = to_hourly(read_epw("\n".join(lines)))
    assert h.flags[v.DRY_BULB].tolist()[:3] == [
        Flag.FILLED_REANALYSIS,
        Flag.MODELLED,
        Flag.MODELLED,
    ]
    assert h.flags[v.DEW_POINT].iloc[0] == Flag.INTERPOLATED
    assert h.flags[v.DEW_POINT].iloc[2] == Flag.MODELLED


def test_builder_comments_survive_a_text_round_trip():
    x = canned_epw()
    y = read_epw(write_epw(x, check=False), check_rows=False)
    assert y.header.comments_1 == COMMENTS[0].replace(",", ";")
    assert f.DATA_FLAGS in y.data.columns
