"""Independent tester checks for T11 (GHCNh adapter), written from the card's acceptance list."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.preprocess.regularise import regularise
from meteoman.sources.ghcnh import PROVIDED, GhcnhAdapter, parse_psv

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "ghcnh" / "USW00094846_2023-01-01_03.psv"
SITE = Site(
    lat=41.96,
    lon=-87.93,
    elevation_m=204.8,
    tz_offset_h=-6.0,
    name="O'Hare",
    station_id="USW00094846",
)
SUF = "_source_code"
RAW = FIX.read_bytes()


def _rows() -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(FIX.read_text()), delimiter="|"))


def _client(status: int, body: bytes = b"") -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, content=body))
    )


def _frame() -> pd.DataFrame:
    return parse_psv(RAW)[0]


def test_fixture_values_match_independent_csv_read():
    rows = _rows()
    df = _frame()
    assert len(df) == len(rows)
    r0 = rows[0]
    assert df[V.DRY_BULB].iloc[0] == float(r0["temperature"])
    assert df[V.DEW_POINT].iloc[0] == float(r0["dew_point_temperature"])
    assert df[V.PRESSURE].iloc[0] == float(r0["station_level_pressure"]) * 100
    assert df[V.WIND_SPEED].iloc[0] == float(r0["wind_speed"])
    types = set(df["report_type"])
    assert {"FM15", "FM16", "FM12"} <= types
    # the fixture contains an exact duplicate row, which is kept as a raw report
    key = df[["obs_time_utc", "report_type"]].astype(str).agg("|".join, axis=1)
    assert key.duplicated().sum() >= 1


def test_every_variable_has_unchanged_source_code():
    df = _frame()
    rows = _rows()
    pairs = {
        V.DRY_BULB: "temperature",
        V.DEW_POINT: "dew_point_temperature",
        V.PRESSURE: "station_level_pressure",
        V.WIND_SPEED: "wind_speed",
        V.PRECIP: "precipitation",
        V.VISIBILITY: "visibility",
        V.CEILING: "ceiling_height",
        V.SNOW_DEPTH: "snow_depth",
    }
    for col, elem in pairs.items():
        assert col + SUF in df.columns
        expected = [r[f"{elem}_Source_Code"] for r in rows]
        got = ["" if pd.isna(x) else str(x) for x in df[col + SUF]]
        assert got == expected, col
    for v in PROVIDED:
        assert v + SUF in df.columns


def test_reordered_header_identical():
    lines = FIX.read_text().splitlines()
    cells = [ln.split("|") for ln in lines]
    order = list(range(len(cells[0])))[::-1]
    shuffled = "\n".join("|".join(c[i] for i in order) for c in cells) + "\n"
    pd.testing.assert_frame_equal(_frame(), parse_psv(shuffled.encode())[0])


def test_missing_column_is_nan_not_error():
    lines = FIX.read_text().splitlines()
    cells = [ln.split("|") for ln in lines]
    drop = {i for i, h in enumerate(cells[0]) if h.startswith("visibility")}
    assert drop
    text = "\n".join("|".join(x for i, x in enumerate(c) if i not in drop) for c in cells) + "\n"
    df = parse_psv(text.encode())[0]
    assert df[V.VISIBILITY].isna().all()
    ref = _frame()
    pd.testing.assert_series_equal(df[V.DRY_BULB], ref[V.DRY_BULB])


def test_precip_only_hourly_and_no_n_hour_columns():
    df = _frame()
    assert not [c for c in df.columns if "precipitation" in c or "_hour" in c]
    has = df[V.PRECIP].notna()
    assert has.any()
    assert (df.loc[has, "precip_period_h"] == 1).all()


def test_404_gives_same_typed_schema():
    full = _frame()
    got = GhcnhAdapter(client=_client(404)).fetch_year(SITE, 1950, PROVIDED).frame
    assert len(got) == 0
    assert list(got.columns) == list(full.columns)
    assert got.dtypes.to_dict() == full.dtypes.to_dict()


def test_regularise_accepts_frame_without_source_codes_unchanged():
    df = _frame()
    plain = df.drop(columns=[c for c in df.columns if c.endswith(SUF)])
    before = plain.copy(deep=True)
    grid = pd.date_range("2023-01-01", periods=72, freq="h", tz="UTC")
    out = regularise(plain, grid)
    pd.testing.assert_frame_equal(plain, before)
    assert out is not None


def test_cache_hit_on_second_fetch_keyed_by_station(tmp_path):
    cache = RawCache(tmp_path)
    a = GhcnhAdapter(client=_client(200, RAW), cache=cache).fetch_year(SITE, 2023, PROVIDED)
    assert a.meta["cache_hit"] is False
    b = GhcnhAdapter(client=_client(500), cache=cache).fetch_year(SITE, 2023, PROVIDED)
    assert b.meta["cache_hit"] is True
    assert cache.years("ghcnh", SITE.station_id) == [2023]
    assert np.array_equal(
        a.frame[V.DRY_BULB].to_numpy(), b.frame[V.DRY_BULB].to_numpy(), equal_nan=True
    )
