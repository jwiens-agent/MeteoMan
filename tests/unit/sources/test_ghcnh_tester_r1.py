"""Tester round 1 checks for T11 (GHCNh): architect items 1-8, with independent inputs."""

from __future__ import annotations

import math
from pathlib import Path

import httpx
import pytest

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import ghcnh
from meteoman.sources.ghcnh import (
    GhcnhAdapter,
    GhcnhError,
    GhcnhFormatError,
    normalise_report_type,
    parse_psv,
)

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "ghcnh" / "USW00094846_2023-01-01_03.psv"
HEADER = FIX.read_text().splitlines()[0].split("|")
GOOD = FIX.read_bytes()
SITE = Site(lat=41.96, lon=-87.93, elevation_m=204.8, tz_offset_h=-6.0, name="x",
            station_id="USW00094846")  # fmt: skip
ALL = ghcnh.PROVIDED


def psv(*rows: dict[str, str]) -> bytes:
    lines = ["|".join(HEADER)]
    for r in rows:
        full = {"STATION": "USW00094846", "DATE": "2023-03-01T12:00:00"} | r
        lines.append("|".join(full.get(c, "") for c in HEADER))
    return ("\n".join(lines) + "\n").encode()


def precip(value: str, src: str, mcode: str = "", q: str = "") -> bytes:
    return psv(
        {
            "precipitation": value,
            "precipitation_Source_Code": src,
            "precipitation_Measurement_Code": mcode,
            "precipitation_Quality_Code": q,
            "precipitation_Report_Type": "FM-15",
        }
    )


def PP(payload: bytes):
    return parse_psv(payload, frozenset({V.PRECIP}))


def adapter(handler, cache=None, sleeps=None):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    sl = [] if sleeps is None else sleeps
    return GhcnhAdapter(client=client, cache=cache, sleep=sl.append), sl


# 1 -- only payloads that parse are cached ------------------------------------------------
def test_html_200_not_cached_and_valid_retry_is_cached(tmp_path):
    cache = RawCache(tmp_path)
    ad, _ = adapter(lambda r: httpx.Response(200, content=b"<html>maintenance</html>"), cache)
    with pytest.raises(GhcnhFormatError):
        ad.fetch_year(SITE, 2023, ALL)
    assert cache.get("ghcnh", ghcnh.location_key("USW00094846"), 2023, None) is None
    ad2, _ = adapter(lambda r: httpx.Response(200, content=GOOD), cache)
    d = ad2.fetch_year(SITE, 2023, ALL)
    assert len(d.frame) > 0 and d.meta["cache_hit"] is False
    assert cache.get("ghcnh", ghcnh.location_key("USW00094846"), 2023, None) == GOOD


def test_bad_cache_entry_for_complete_year_is_refetched(tmp_path):
    cache = RawCache(tmp_path)
    key = ghcnh.location_key("USW00094846")
    cache.put("ghcnh", key, 2022, b"<html>oops</html>",
              {"url": "u", "retrieved_utc": "2023-01-01T00:00:00+00:00"})  # fmt: skip
    calls = []

    def h(r):
        calls.append(1)
        return httpx.Response(200, content=GOOD)

    ad, _ = adapter(h, cache)
    d = ad.fetch_year(SITE, 2022, ALL)
    assert len(calls) == 1 and d.meta["cache_hit"] is False and len(d.frame) > 0
    assert cache.get("ghcnh", key, 2022, None) == GOOD
    d2 = ad.fetch_year(SITE, 2022, ALL)  # now a real hit
    assert len(calls) == 1 and d2.meta["cache_hit"] is True


# 2 -- accumulations ---------------------------------------------------------------------
@pytest.mark.parametrize("src", ["220", "221", "222", "223", "347", "348"])
def test_accumulation_code_4_dropped_and_counted(src):
    df, counts = PP(precip("12.5", src, "4"))
    assert math.isnan(df[V.PRECIP].iloc[0])
    assert counts[ghcnh.ACCUMULATIONS_KEY] == 1
    assert math.isnan(df["precip_period_h"].iloc[0])


@pytest.mark.parametrize("src", ["220", "347"])
def test_non_accumulation_code_kept(src):
    df, counts = PP(precip("12.5", src, "2"))
    assert df[V.PRECIP].iloc[0] == 12.5
    assert counts[ghcnh.ACCUMULATIONS_KEY] == 0


def test_382_hour_counts_and_quality_a():
    df, counts = PP(precip("3.0", "382", "6"))
    assert math.isnan(df[V.PRECIP].iloc[0]) and counts[ghcnh.ACCUMULATIONS_KEY] == 1
    df, counts = PP(precip("3.0", "382", "1", "A"))
    assert math.isnan(df[V.PRECIP].iloc[0])
    assert counts[ghcnh.ACCUMULATIONS_KEY] == 1
    assert counts[V.PRECIP] == 0  # A is no longer a QC failure
    df, counts = PP(precip("3.0", "382", "1"))
    assert df[V.PRECIP].iloc[0] == 3.0 and counts[ghcnh.ACCUMULATIONS_KEY] == 0


def test_accumulation_meta_via_adapter():
    ad, _ = adapter(lambda r: httpx.Response(200, content=precip("5", "220", "4")))
    d = ad.fetch_year(SITE, 2023, frozenset({V.PRECIP}))
    assert d.meta["precip_accumulations_dropped"] == 1
    assert "precip_accumulations_dropped" not in d.meta["qc_failed"]


# 3 / 4 -- sky ---------------------------------------------------------------------------
def sky(**kw: str) -> tuple[float, str]:
    row = {f"sky_cover_summation_{i}": "CLR:00;00" for i in range(1, 5)} | kw
    df, _ = parse_psv(psv(row), frozenset({V.TOTAL_SKY, V.OPAQUE_SKY}))
    return df[V.TOTAL_SKY].iloc[0], df[f"{V.TOTAL_SKY}_source_code"].iloc[0]


def test_sky_max_picks_sky_condition_and_its_source():
    t, s = sky(sky_cover_layer_1="FEW:02", sky_cover_layer_1_Source_Code="343",
               sky_condition="06;;", sky_condition_Source_Code="345")  # fmt: skip
    assert (t, s) == (7.5, "345")


def test_sky_max_picks_layer_when_largest():
    t, s = sky(sky_cover_layer_2="OVC:08", sky_cover_layer_2_Source_Code="343",
               sky_cover_summation_1="SCT:03;03", sky_cover_summation_1_Source_Code="344",
               sky_condition="02;;", sky_condition_Source_Code="345")  # fmt: skip
    assert (t, s) == (10.0, "343")


def test_sky_summation_okta_code_2_wins_over_1():
    t, _ = sky(sky_cover_summation_1="BKN:04;06", sky_cover_summation_1_Source_Code="343")
    assert t == 7.5
    t, _ = sky(sky_cover_summation_1="BKN:06;04", sky_cover_summation_1_Source_Code="343")
    assert t == 5.0


# 5 -- report types ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "want"),
    [("FM12:FM12-SYNOP-xyz", "FM12"), ("FM-15", "FM15"), ("FM15-METAR-ABC", "FM15"),
     ("FM16:SPECI", "FM16"), ("SYNOP", "FM12"), ("metar", "FM15"), ("SOD", "SOD")],
)  # fmt: skip
def test_report_types(raw, want):
    assert normalise_report_type(raw) == want


def test_report_type_in_parsed_frame():
    df, _ = parse_psv(
        psv({"temperature": "5", "temperature_Report_Type": "FM12:FM12-SYNOP-1"}),
        frozenset({V.DRY_BULB}),
    )
    assert df["report_type"].iloc[0] == "FM12"


# 6 -- retries ---------------------------------------------------------------------------
def test_retries_500_then_ok_sleeps_injected():
    seq = [500, 429, 200]
    calls = []

    def h(r):
        calls.append(1)
        s = seq[len(calls) - 1]
        return httpx.Response(s, content=GOOD if s == 200 else b"")

    ad, sl = adapter(h)
    assert len(ad.fetch_year(SITE, 2023, ALL).frame) > 0
    assert len(calls) == 3 and len(sl) == 2 and sl[1] > sl[0] > 0


def test_transport_errors_exhaust_three_attempts():
    calls = []

    def h(r):
        calls.append(1)
        raise httpx.ConnectError("down")

    ad, sl = adapter(h)
    with pytest.raises(GhcnhError):
        ad.fetch_year(SITE, 2023, ALL)
    assert len(calls) == 3 and len(sl) == 2


def test_persistent_503_raises_after_three():
    calls = []

    def h(r):
        calls.append(1)
        return httpx.Response(503)

    ad, _ = adapter(h)
    with pytest.raises(GhcnhError):
        ad.fetch_year(SITE, 2023, ALL)
    assert len(calls) == 3


def test_404_gives_empty_frame_no_retry():
    calls = []

    def h(r):
        calls.append(1)
        return httpx.Response(404)

    ad, sl = adapter(h)
    d = ad.fetch_year(SITE, 1950, ALL)
    assert len(d.frame) == 0 and len(calls) == 1 and sl == [] and d.meta["warnings"]


@pytest.mark.parametrize("status", [400, 401, 403, 410])
def test_other_4xx_raises_immediately(status):
    calls = []

    def h(r):
        calls.append(1)
        return httpx.Response(status)

    ad, sl = adapter(h)
    with pytest.raises(GhcnhError):
        ad.fetch_year(SITE, 2023, ALL)
    assert len(calls) == 1 and sl == []


def test_created_client_is_closed(monkeypatch):
    made = []
    real = httpx.Client

    def factory(*a, **k):
        c = real(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=GOOD)))
        made.append(c)
        return c

    monkeypatch.setattr(ghcnh.httpx, "Client", factory)
    GhcnhAdapter(sleep=lambda s: None).fetch_year(SITE, 2023, ALL)
    assert len(made) == 1 and made[0].is_closed


def test_injected_client_is_not_closed():
    ad, _ = adapter(lambda r: httpx.Response(200, content=GOOD))
    ad.fetch_year(SITE, 2023, ALL)
    assert not ad._client.is_closed


# 7 -- calm direction provenance -----------------------------------------------------------
def test_calm_direction_takes_wind_speed_source():
    df, _ = parse_psv(
        psv(
            {
                "wind_speed": "0",
                "wind_speed_Source_Code": "343",
                "wind_speed_Report_Type": "FM-15",
                "wind_direction": "",
                "wind_direction_Source_Code": "999",
            }
        ),
        frozenset({V.WIND_DIR, V.WIND_SPEED}),
    )
    assert df[V.WIND_DIR].iloc[0] == 0.0
    assert df[f"{V.WIND_DIR}_source_code"].iloc[0] == "343"


def test_non_calm_direction_keeps_own_source():
    df, _ = parse_psv(
        psv(
            {
                "wind_speed": "3",
                "wind_speed_Source_Code": "343",
                "wind_speed_Report_Type": "FM-15",
                "wind_direction": "90",
                "wind_direction_Source_Code": "344",
            }
        ),
        frozenset({V.WIND_DIR, V.WIND_SPEED}),
    )
    assert df[V.WIND_DIR].iloc[0] == 90.0
    assert df[f"{V.WIND_DIR}_source_code"].iloc[0] == "344"


# regression probe: no summation carries a ``;`` second code (e.g. columns absent/empty)
def test_sky_parses_when_no_summation_has_a_second_code():
    df, _ = parse_psv(
        psv({"sky_cover_layer_1": "BKN:06", "sky_cover_layer_1_Source_Code": "343"}),
        frozenset({V.TOTAL_SKY}),
    )
    assert df[V.TOTAL_SKY].iloc[0] == 7.5
