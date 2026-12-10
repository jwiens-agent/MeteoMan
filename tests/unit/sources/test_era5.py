"""ERA5 adapter tests (PLAN T13), offline: a fake CDS client replays a recorded 3-day CSV."""

from __future__ import annotations

import datetime as dt
import io
import logging
import sys
import types
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.errors import MeteoManError
from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.base import SourceAdapter, SourceKind
from meteoman.sources.era5 import (
    CdsApiClient,
    CdsClient,
    CdsRequestError,
    CredentialsMissing,
    Era5Adapter,
    Era5FormatError,
)

FIXTURE = Path(__file__).parents[2] / "fixtures" / "era5" / "chicago_2023-06-20_22.csv"
SITE = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
ALL = frozenset(era5.PROVIDED)
DUMMY_KEY = "dummy-key-0f8e7d6c-DO-NOT-LEAK"


class FakeClient:
    def __init__(self, payload: bytes | None = None):
        self.payload = FIXTURE.read_bytes() if payload is None else payload
        self.calls: list[tuple[str, dict]] = []

    def retrieve(self, dataset: str, request: dict) -> bytes:
        self.calls.append((dataset, request))
        return self.payload


def _fetch(client=None, variables=ALL):
    client = client or FakeClient()
    data = Era5Adapter(client).fetch_range(
        SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), variables
    )
    return data, client


# ---- request ---------------------------------------------------------------------------


def test_request_dict_field_by_field():
    _, client = _fetch()
    dataset, request = client.calls[0]
    assert dataset == "reanalysis-era5-single-levels-timeseries"
    assert set(request) == {"variable", "location", "date", "data_format"}
    assert request["variable"] == [
        "2m_temperature",
        "2m_dewpoint_temperature",
        "surface_pressure",
        "mean_sea_level_pressure",
        "10m_u_component_of_wind",
        "10m_v_component_of_wind",
        "total_precipitation",
        "total_cloud_cover",
        "surface_solar_radiation_downwards",
        "surface_thermal_radiation_downwards",
    ]
    assert request["location"] == {"latitude": 41.98, "longitude": -87.9}
    assert request["date"] == "2023-06-20/2023-06-22"
    assert request["data_format"] == "csv"


def test_year_request_covers_one_utc_calendar_year():
    req = era5.build_year_request(41.984, -87.904, 2022)
    assert req["date"] == "2022-01-01/2022-12-31"
    assert req["location"] == {"latitude": 41.98, "longitude": -87.9}  # rounded to 0.01


def test_location_key_format():
    assert era5.location_key(41.984, -87.896) == "+41.98,-87.90"
    assert era5.location_key(-3.5, 7.004) == "-3.50,+7.00"


def test_fetch_year_requests_whole_year():
    client = FakeClient()
    data = Era5Adapter(client).fetch_year(SITE, 2023, ALL)
    assert client.calls[0][1]["date"] == "2023-01-01/2023-12-31"
    assert len(data.frame) == 72  # the fake replays only three days; all lie in 2023


def test_fetch_year_drops_rows_outside_the_year():
    with pytest.raises(Era5FormatError, match="no rows"):
        Era5Adapter(FakeClient()).fetch_year(SITE, 2024, ALL)


# ---- parsing and units -----------------------------------------------------------------


def test_frame_shape_and_index():
    data, _ = _fetch()
    f = data.frame
    assert len(f) == 72
    assert str(f.index.tz) == "UTC"
    assert f.index[0] == pd.Timestamp("2023-06-20 00:00", tz="UTC")
    assert f.index[-1] == pd.Timestamp("2023-06-22 23:00", tz="UTC")
    assert f.index.is_monotonic_increasing and f.index.is_unique
    assert set(f.columns) == set(era5.PROVIDED)
    assert not f.isna().any().any()
    assert data.raw_obs is False and data.source == "era5"


def test_unit_conversions_against_raw_csv():
    raw = pd.read_csv(FIXTURE)
    f = _fetch()[0].frame
    np.testing.assert_allclose(f[V.DRY_BULB], raw["t2m"] - 273.15, atol=1e-9)
    np.testing.assert_allclose(f[V.DEW_POINT], raw["d2m"] - 273.15, atol=1e-9)
    np.testing.assert_allclose(f[V.PRESSURE], raw["sp"], atol=1e-6)
    np.testing.assert_allclose(f[V.GHI], raw["ssrd"] / 3600.0, atol=1e-9)
    np.testing.assert_allclose(f[V.HORIZ_IR], raw["strd"] / 3600.0, atol=1e-9)
    np.testing.assert_allclose(f[V.PRECIP], raw["tp"] * 1000.0, atol=1e-9)
    np.testing.assert_allclose(f[V.TOTAL_SKY], raw["tcc"] * 10.0, atol=1e-9)
    np.testing.assert_allclose(f[V.WIND_SPEED], np.hypot(raw["u10"], raw["v10"]), atol=1e-9)
    # first row: u=-2.28, v=-2.65 -> wind blowing toward the south-west, FROM the north-east
    assert f[V.WIND_DIR].iloc[0] == pytest.approx(40.7, abs=0.1)


def test_physical_ranges():
    f = _fetch()[0].frame
    assert f[V.WIND_DIR].between(0, 360).all()
    assert f[V.TOTAL_SKY].between(0, 10).all()
    assert (f[V.PRECIP] >= 0).all() and (f[V.GHI] >= 0).all()
    assert (f[V.DEW_POINT] <= f[V.DRY_BULB] + 1e-6).all()


def _csv(rows: list[dict]) -> bytes:
    cols = ["valid_time", "u10", "v10", "d2m", "t2m", "msl", "sp", "ssrd", "strd", "tcc", "tp"]
    base = dict(
        valid_time="2023-06-20 00:00:00",
        u10=0.0,
        v10=0.0,
        d2m=280.0,
        t2m=290.0,
        msl=101325.0,
        sp=101325.0,
        ssrd=0.0,
        strd=0.0,
        tcc=0.0,
        tp=0.0,
    )
    df = pd.DataFrame([{**base, **r} for r in rows])[cols]
    df["latitude"] = 42.0
    df["longitude"] = -88.0
    return df.to_csv(index=False).encode()


@pytest.mark.parametrize(
    ("u", "v", "speed", "direction"),
    [
        (0.0, -5.0, 5.0, 360.0),  # from the north (0 means calm, so north is 360)
        (-5.0, 0.0, 5.0, 90.0),  # from the east
        (0.0, 5.0, 5.0, 180.0),  # from the south
        (5.0, 0.0, 5.0, 270.0),  # from the west
        (0.0, 0.0, 0.0, 0.0),  # calm
    ],
)
def test_wind_components_to_speed_and_direction(u, v, speed, direction):
    frame, _ = era5.parse_csv(_csv([{"u10": u, "v10": v}]))
    assert frame[V.WIND_SPEED].iloc[0] == pytest.approx(speed)
    assert frame[V.WIND_DIR].iloc[0] == pytest.approx(direction)


def test_small_negative_accumulation_is_clipped():
    frame, _ = era5.parse_csv(_csv([{"tp": -1e-9, "ssrd": -2.0, "strd": -3.0}]))
    assert frame[V.PRECIP].iloc[0] == 0.0
    assert frame[V.GHI].iloc[0] == 0.0 and frame[V.HORIZ_IR].iloc[0] == 0.0


def test_accumulations_are_labelled_interval_end():
    """ssrd/tp cover the hour ENDING at valid_time: the stamp is kept, nothing is shifted.

    In the recording (42 N, 88 W, 21 June), sunrise is about 10:20 UTC and sunset about
    01:25 UTC. The hour ending 10 UTC is dark and the hour ending 11 UTC has 40 min of sun;
    the hour ending 02 UTC holds the last 25 min of sun and the hour ending 04 UTC is dark.
    """
    data, _ = _fetch()
    ghi = data.frame[V.GHI]
    raw = pd.read_csv(FIXTURE, index_col="valid_time", parse_dates=True)
    raw.index = raw.index.tz_localize("UTC")
    # label unchanged: same instants, value = raw J/m² / 3600
    assert (ghi.index == raw.index).all()
    assert ghi.loc["2023-06-21 10:00"] == 0.0
    assert ghi.loc["2023-06-21 11:00"] > 0.0
    assert ghi.loc["2023-06-21 02:00"] > 0.0
    assert ghi.loc["2023-06-21 04:00"] == 0.0
    assert data.meta["accumulation_label"] == "interval_end"


def test_variables_argument_selects_columns():
    data, _ = _fetch(variables=frozenset({V.DRY_BULB, V.GHI}))
    assert list(data.frame.columns) == [V.DRY_BULB, V.GHI]


def test_unknown_variable_rejected():
    with pytest.raises(ValueError, match="does not provide"):
        Era5Adapter(FakeClient()).fetch_year(SITE, 2023, frozenset({V.VISIBILITY}))


def test_zip_reply_is_unpacked():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("reply.csv", FIXTURE.read_bytes())
    data, _ = _fetch(FakeClient(buf.getvalue()))
    assert len(data.frame) == 72


def test_bad_replies_raise_format_error():
    with pytest.raises(Era5FormatError, match="lacks columns"):
        era5.parse_csv(b"valid_time,t2m\n2023-01-01 00:00:00,280\n")
    with pytest.raises(Era5FormatError):
        era5.parse_csv(b"")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.txt", "x")
    with pytest.raises(Era5FormatError, match="one CSV"):
        era5.parse_csv(buf.getvalue())


# ---- meta, grid point ------------------------------------------------------------------


def test_meta_records_grid_point_dataset_and_attribution_inputs():
    data, _ = _fetch()
    m = data.meta
    assert (m["grid_lat"], m["grid_lon"]) == (42.0, -88.0)
    assert (m["requested_lat"], m["requested_lon"]) == (41.98, -87.9)
    assert m["dataset"] == "reanalysis-era5-single-levels-timeseries"
    assert m["doi"] == "10.24381/1cf1ad76"
    assert m["location_key"] == "+41.98,-87.90"
    assert m["attribution_years"] == "2023"
    assert m["cache_hit"] is False
    retrieved = dt.datetime.fromisoformat(m["retrieved_utc"])
    assert retrieved.tzinfo is not None
    assert abs((dt.datetime.now(dt.UTC) - retrieved).total_seconds()) < 120


def test_adapter_satisfies_protocol():
    a = Era5Adapter(FakeClient())
    assert isinstance(a, SourceAdapter) and isinstance(FakeClient(), CdsClient)
    assert a.kind is SourceKind.REANALYSIS and a.name == "era5"
    assert a.licence == "CC-BY-4.0" and "10.24381/1cf1ad76" in a.citation
    assert a.available_years(SITE).start == 1940


# ---- elevation (D22) -------------------------------------------------------------------


def _isa_pressure(z):
    return 101325.0 * (1 - 0.0065 * z / 288.15) ** 5.25588


@pytest.mark.parametrize("z", [0.0, 190.0, 800.0, 1650.0, 3000.0])
def test_elevation_estimate_within_30_m_synthetic(z):
    t_station = 15.0 - 0.0065 * z
    est = era5.estimate_elevation_m(_isa_pressure(z), 101325.0, t_station)
    assert est == pytest.approx(z, abs=30.0)


def test_elevation_estimate_uses_means_and_skips_nan():
    z = 500.0
    sp = np.array([_isa_pressure(z), np.nan, _isa_pressure(z) + 100])
    est = era5.estimate_elevation_m(sp, np.full(3, 101325.0), 11.75)
    assert est == pytest.approx(z, abs=30.0)
    with pytest.raises(ValueError):
        era5.estimate_elevation_m(np.array([np.nan]), np.array([np.nan]))


def test_elevation_estimate_on_recorded_data_is_plausible():
    # Chicago O'Hare is about 200 m; the ERA5 cell at 42.0, -88.0 is in the same range
    assert 150 < _fetch()[0].meta["elevation_estimate_m"] < 300


# ---- credentials -----------------------------------------------------------------------


def test_missing_key_raises_credentials_missing_naming_variables(monkeypatch):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    monkeypatch.delenv("CDSAPI_URL", raising=False)
    with pytest.raises(CredentialsMissing) as exc:
        Era5Adapter().fetch_year(SITE, 2023, ALL)
    assert "CDSAPI_KEY" in str(exc.value) and "CDSAPI_URL" in str(exc.value)
    assert isinstance(exc.value, MeteoManError)
    with pytest.raises(CredentialsMissing):
        era5.check_credentials()


def test_blank_key_counts_as_missing(monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", "   ")
    with pytest.raises(CredentialsMissing):
        era5.check_credentials()


def test_fake_client_needs_no_key(monkeypatch):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    assert len(_fetch()[0].frame) == 72


class _RecordingCdsapi(types.ModuleType):
    """Stands in for the ``cdsapi`` module; records constructor arguments."""

    def __init__(self, fail_with: str | None = None):
        super().__init__("cdsapi")
        outer = self
        self.init_kwargs: dict = {}
        self.retrieves: list = []
        self.fail_with = fail_with

        class Client:
            def __init__(self, **kw):
                outer.init_kwargs = kw

            def retrieve(self, dataset, request, target):
                outer.retrieves.append((dataset, request))
                if outer.fail_with:
                    raise RuntimeError(outer.fail_with)
                Path(target).write_bytes(FIXTURE.read_bytes())

        self.Client = Client


def test_dummy_key_never_appears_in_logs_or_meta(monkeypatch, caplog):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY_KEY)
    monkeypatch.delenv("CDSAPI_URL", raising=False)
    fake = _RecordingCdsapi()
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    caplog.set_level(logging.DEBUG)
    data = Era5Adapter().fetch_range(SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), ALL)
    # the client received the key and the default URL ...
    assert fake.init_kwargs["key"] == DUMMY_KEY
    assert fake.init_kwargs["url"] == "https://cds.climate.copernicus.eu/api"
    # ... and nothing we log or return contains it
    assert DUMMY_KEY not in caplog.text
    assert DUMMY_KEY not in repr(data.meta)
    assert DUMMY_KEY not in repr(fake.retrieves)
    assert "era5" in caplog.text.lower()  # we do log the request, just not the key


def test_legacy_uid_prefix_is_dropped_before_calling_cdsapi(monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", f"12345:{DUMMY_KEY}")
    fake = _RecordingCdsapi()
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    CdsApiClient().retrieve("ds", {})
    assert fake.init_kwargs["key"] == DUMMY_KEY


def test_custom_url_is_used(monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY_KEY)
    monkeypatch.setenv("CDSAPI_URL", "https://example.test/api")
    fake = _RecordingCdsapi()
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    CdsApiClient().retrieve("ds", {})
    assert fake.init_kwargs["url"] == "https://example.test/api"


def test_failure_message_is_redacted_and_chained_without_cause(monkeypatch, caplog):
    monkeypatch.setenv("CDSAPI_KEY", f"777:{DUMMY_KEY}")
    fake = _RecordingCdsapi(fail_with=f"401 Unauthorized for key {DUMMY_KEY} / 777:{DUMMY_KEY}")
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(CdsRequestError) as exc:
        CdsApiClient().retrieve("ds", {})
    text = str(exc.value)
    assert DUMMY_KEY not in text and "777" not in text.replace("401", "")
    assert "401 Unauthorized" in text
    assert exc.value.__cause__ is None and exc.value.__suppress_context__
    assert DUMMY_KEY not in caplog.text


def test_requests_are_serialised_by_one_process_wide_lock(monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY_KEY)
    seen = []

    class Probe(_RecordingCdsapi):
        def __init__(self):
            super().__init__()
            outer = self

            class Client(self.Client):
                def retrieve(self, dataset, request, target):
                    seen.append(era5._REQUEST_LOCK.locked())
                    super().retrieve(dataset, request, target)

            outer.Client = Client

    monkeypatch.setitem(sys.modules, "cdsapi", Probe())
    CdsApiClient().retrieve("ds", {})
    assert seen == [True]
    assert not era5._REQUEST_LOCK.locked()  # released afterwards, also after a failure


def test_client_built_with_retry_max_3_and_sleep_max_30(monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY_KEY)
    fake = _RecordingCdsapi()
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    CdsApiClient().retrieve("ds", {})
    assert fake.init_kwargs["retry_max"] == 3
    assert fake.init_kwargs["sleep_max"] <= 30
    assert fake.init_kwargs["quiet"] is True


def test_lock_is_released_after_a_failing_retrieve(monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY_KEY)
    fake = _RecordingCdsapi(fail_with="boom")
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    with pytest.raises(CdsRequestError):
        CdsApiClient().retrieve("ds", {})
    assert not era5._REQUEST_LOCK.locked()
    assert era5._REQUEST_LOCK.acquire(blocking=False)  # and can be taken again
    era5._REQUEST_LOCK.release()


def test_client_exposes_the_url_it_uses(monkeypatch):
    monkeypatch.setenv("CDSAPI_URL", "https://example.test/api")
    assert CdsApiClient().url == "https://example.test/api"
    monkeypatch.delenv("CDSAPI_URL")
    assert CdsApiClient().url == era5.DEFAULT_URL


# ---- unpublished-date clamp (R2) -------------------------------------------------------

NOW = dt.datetime(2025, 3, 10, 15, 30, tzinfo=dt.UTC)  # latest available: 2025-03-03


def _adapter(client=None, cache=None, now=NOW):
    return Era5Adapter(client or FakeClient(), cache=cache, now=lambda: now)


def test_latest_available_date_is_utc_date_minus_7_days():
    assert era5.latest_available_date(NOW) == dt.date(2025, 3, 3)
    # 23:30 at UTC-6 is already the next UTC day
    local = dt.datetime(2025, 3, 10, 23, 30, tzinfo=dt.timezone(dt.timedelta(hours=-6)))
    assert era5.latest_available_date(local) == dt.date(2025, 3, 4)
    assert _adapter().latest_available_date() == dt.date(2025, 3, 3)
    with pytest.raises(ValueError):
        era5.latest_available_date(dt.datetime(2025, 3, 10))


def test_current_year_request_ends_at_the_clamp_date():
    client = FakeClient(_csv_days("2025-01-01", 62))
    data = _adapter(client).fetch_year(SITE, 2025, ALL)
    assert client.calls[0][1]["date"] == "2025-01-01/2025-03-03"
    assert data.meta["request"]["date"] == "2025-01-01/2025-03-03"
    assert data.frame.index.max() == pd.Timestamp("2025-03-03 23:00", tz="UTC")


def test_earlier_year_request_is_unchanged():
    client = FakeClient(_csv_days("2024-01-01", 366))
    _adapter(client).fetch_year(SITE, 2024, ALL)
    assert client.calls[0][1]["date"] == "2024-01-01/2024-12-31"


def test_fetch_range_is_clamped_too():
    client = FakeClient(_csv_days("2025-03-01", 3))
    _adapter(client).fetch_range(SITE, dt.date(2025, 3, 1), dt.date(2025, 3, 9), ALL)
    assert client.calls[0][1]["date"] == "2025-03-01/2025-03-03"


def test_fully_unpublished_year_sends_no_request(caplog):
    now = dt.datetime(2025, 1, 5, 12, tzinfo=dt.UTC)  # latest available: 2024-12-29
    client = FakeClient()
    caplog.set_level(logging.WARNING)
    data = _adapter(client, now=now).fetch_year(SITE, 2025, ALL)
    assert client.calls == []
    assert data.frame.empty and len(data.frame) == 0
    assert set(data.frame.columns) == set(era5.PROVIDED)
    assert str(data.frame.index.tz) == "UTC"
    assert data.meta["elevation_estimate_m"] is None
    assert data.meta["request"] is None and data.meta["cache_hit"] is False
    assert "no request" in caplog.text


def test_fully_unpublished_range_sends_no_request_and_keeps_requested_columns():
    client = FakeClient()
    data = _adapter(client).fetch_range(
        SITE, dt.date(2025, 3, 4), dt.date(2025, 3, 8), frozenset({V.DRY_BULB, V.GHI})
    )
    assert client.calls == []
    assert list(data.frame.columns) == [V.DRY_BULB, V.GHI]
    assert data.meta["elevation_estimate_m"] is None


def test_empty_year_is_never_cached(tmp_path):
    cache = RawCache(tmp_path)
    now = dt.datetime(2025, 1, 5, 12, tzinfo=dt.UTC)
    _adapter(cache=cache, now=now).fetch_year(SITE, 2025, ALL)
    assert cache.keys("era5") == []


@pytest.mark.parametrize("year", [1939, 0, 2026, 3000])
def test_out_of_range_years_raise_before_any_request(year):
    client = FakeClient()
    with pytest.raises(ValueError, match="1940"):
        _adapter(client).fetch_year(SITE, year, ALL)
    assert client.calls == []


def test_out_of_range_range_raises_before_any_request():
    client = FakeClient()
    with pytest.raises(ValueError):
        _adapter(client).fetch_range(SITE, dt.date(1939, 12, 31), dt.date(1940, 1, 2), ALL)
    with pytest.raises(ValueError):
        _adapter(client).fetch_range(SITE, dt.date(2025, 12, 30), dt.date(2026, 1, 2), ALL)
    assert client.calls == []


def test_boundary_years_are_accepted():
    client = FakeClient(_csv_days("1940-01-01", 3))
    data = _adapter(client).fetch_year(SITE, 1940, ALL)
    assert len(client.calls) == 1 and len(data.frame) == 72
    assert _adapter().available_years(SITE) == range(1940, 2026)


# ---- RawCache (D10) --------------------------------------------------------------------


def _csv_days(first: str, days: int) -> bytes:
    times = pd.date_range(first, periods=days * 24, freq="h")
    return _csv([{"valid_time": t.strftime("%Y-%m-%d %H:%M:%S")} for t in times])


def _stored_age(
    cache: RawCache, key: str, year: int, hours: float, now: dt.datetime | None = None
) -> None:
    """Rewrite the sidecar so the entry looks ``hours`` old."""
    import json

    meta_path = cache.root / "era5" / key / f"{year}.json"
    side = json.loads(meta_path.read_text())
    side["retrieved_utc"] = (
        (now or dt.datetime.now(dt.UTC)) - dt.timedelta(hours=hours)
    ).isoformat()
    meta_path.write_text(json.dumps(side))


KEY = era5.location_key(SITE.lat, SITE.lon)


def test_second_fetch_year_is_served_from_cache(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    ad = _adapter(client, cache)
    first = ad.fetch_year(SITE, 2024, ALL)
    second = ad.fetch_year(SITE, 2024, ALL)
    assert len(client.calls) == 1
    assert first.meta["cache_hit"] is False and second.meta["cache_hit"] is True
    pd.testing.assert_frame_equal(first.frame, second.frame)
    assert second.meta["retrieved_utc"] == first.meta["retrieved_utc"]
    assert second.meta["elevation_estimate_m"] == first.meta["elevation_estimate_m"]
    assert cache.years("era5", KEY) == [2024]


def test_cache_stores_unzipped_csv_and_safe_meta(tmp_path):
    cache = RawCache(tmp_path)
    csv = _csv_days("2024-01-01", 1)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("reply.csv", csv)
    _adapter(FakeClient(buf.getvalue()), cache).fetch_year(SITE, 2024, ALL)
    assert cache.get("era5", KEY, 2024, None) == csv  # unzipped bytes
    side = cache.sidecar("era5", KEY, 2024)
    assert {"url", "dataset", "request", "grid_lat", "grid_lon"} <= set(side)
    assert side["dataset"] == era5.DATASET_ID
    assert (side["grid_lat"], side["grid_lon"]) == (42.0, -88.0)
    assert side["request"]["date"] == "2024-01-01/2024-12-31"


def test_recent_year_older_than_24h_is_fetched_again(tmp_path):
    now = dt.datetime(2025, 2, 1, tzinfo=dt.UTC)  # 2024 ended 31 days ago: expires after 24 h
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    ad = _adapter(client, cache, now)
    ad.fetch_year(SITE, 2024, ALL)
    _stored_age(cache, KEY, 2024, hours=23, now=now)
    assert ad.fetch_year(SITE, 2024, ALL).meta["cache_hit"] is True
    assert len(client.calls) == 1
    _stored_age(cache, KEY, 2024, hours=25, now=now)
    again = ad.fetch_year(SITE, 2024, ALL)
    assert again.meta["cache_hit"] is False and len(client.calls) == 2


def test_year_ended_over_90_days_ago_is_never_fetched_again(tmp_path):
    now = dt.datetime(2025, 6, 1, tzinfo=dt.UTC)  # 2024 ended 151 days ago
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    ad = _adapter(client, cache, now)
    ad.fetch_year(SITE, 2024, ALL)
    _stored_age(
        cache, KEY, 2024, hours=24 * 30, now=now
    )  # retrieved 2025-05-02, after 2024 was final
    again = ad.fetch_year(SITE, 2024, ALL)
    assert again.meta["cache_hit"] is True and len(client.calls) == 1


def test_fetch_range_does_not_touch_the_cache(tmp_path):
    cache = RawCache(tmp_path)
    ad = _adapter(FakeClient(_csv_days("2024-06-01", 3)), cache)
    ad.fetch_range(SITE, dt.date(2024, 6, 1), dt.date(2024, 6, 3), ALL)
    assert cache.keys("era5") == []


def test_cache_files_and_sidecar_hold_no_key(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", f"777:{DUMMY_KEY}")
    fake = _RecordingCdsapi()
    monkeypatch.setitem(sys.modules, "cdsapi", fake)
    cache = RawCache(tmp_path)
    Era5Adapter(cache=cache, now=lambda: NOW).fetch_year(SITE, 2023, ALL)
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) == 2  # payload and sidecar
    import gzip

    for p in files:
        raw = p.read_bytes()
        blob = gzip.decompress(raw) if p.suffix == ".gz" else raw
        assert DUMMY_KEY.encode() not in blob


def test_missing_data_dir_propagates(tmp_path):
    from meteoman.core.errors import DataDirMissing

    with pytest.raises(DataDirMissing):
        RawCache(tmp_path / "absent")


def test_meta_url_comes_from_the_client_in_use():
    class UrlClient(FakeClient):
        url = "https://client.test/api"

    data = _adapter(UrlClient()).fetch_range(SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), ALL)
    assert data.meta["url"] == "https://client.test/api"
