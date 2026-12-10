"""SourceRegistry and the fake adapters (PLAN T18): offline, no network."""

from __future__ import annotations

import socket

import pandas as pd
import pytest
from support.synth import CHICAGO

from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.sources.base import SourceAdapter, SourceKind
from meteoman.sources.era5 import CredentialsMissing, Era5Adapter
from meteoman.sources.fake import (
    FakeReanalysisAdapter,
    FakeSolarAdapter,
    FakeStationAdapter,
    fake_catalog,
    synthetic_weather,
)
from meteoman.sources.ghcnh import GhcnhAdapter
from meteoman.sources.power import PowerAdapter
from meteoman.sources.registry import SourceRegistry


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def _settings(tmp_path, **env):
    base = {"METEOMAN_DATA_DIR": str(tmp_path)}
    return Settings.from_env({**base, **env})


def test_from_settings_uses_fakes_when_flagged(tmp_path):
    registry = SourceRegistry.from_settings(_settings(tmp_path, METEOMAN_FAKE_SOURCES="1"))
    assert isinstance(registry.station, FakeStationAdapter)
    assert isinstance(registry.reanalysis, FakeReanalysisAdapter)
    assert isinstance(registry.solar, FakeSolarAdapter)
    assert registry.solar_fallback is registry.reanalysis
    assert registry.catalog().get("SP000003195").name == "MADRID RETIRO"


def test_from_settings_builds_real_adapters_without_network(tmp_path):
    registry = SourceRegistry.from_settings(_settings(tmp_path))
    assert isinstance(registry.station, GhcnhAdapter)
    assert isinstance(registry.solar, PowerAdapter)
    assert isinstance(registry.reanalysis, Era5Adapter)
    assert registry.solar_fallback is registry.reanalysis


def test_real_registry_requires_the_cds_key(tmp_path, monkeypatch):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    monkeypatch.delenv("CDSAPI_URL", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.cdsapirc either
    registry = SourceRegistry.from_settings(_settings(tmp_path))
    with pytest.raises(CredentialsMissing):
        registry.require_reanalysis()


def test_fakes_satisfy_the_adapter_protocol():
    registry = SourceRegistry.fakes()
    for adapter, kind in (
        (registry.station, SourceKind.STATION),
        (registry.reanalysis, SourceKind.REANALYSIS),
        (registry.solar, SourceKind.SOLAR),
    ):
        assert isinstance(adapter, SourceAdapter)
        assert adapter.kind == kind
        assert adapter.name.startswith("fake-")


def test_fakes_reject_unknown_arguments():
    with pytest.raises(TypeError):
        SourceRegistry.fakes(bogus=1)


def test_fake_catalog_has_three_stations():
    cat = fake_catalog()
    for station_id, name in (
        ("USW00094846", "CHICAGO"),
        ("SP000003195", "MADRID"),
        ("ASN00023034", "ADELAIDE"),
    ):
        assert cat.get(station_id).name.startswith(name)
        assert [s.id for s in cat.search(name.lower())] == [station_id]


def test_synthetic_weather_is_deterministic_and_plausible():
    idx = pd.date_range("2022-01-01 01:00", periods=24 * 365, freq="h", tz="UTC")
    a = synthetic_weather(CHICAGO, idx)
    b = synthetic_weather(CHICAGO, idx)
    pd.testing.assert_frame_equal(a, b)
    assert (a[v.DEW_POINT] < a[v.DRY_BULB]).all()
    assert -30 < a[v.DRY_BULB].min() and a[v.DRY_BULB].max() < 45
    assert a[v.DRY_BULB].mean() > a[v.DRY_BULB].min() + 5
    with pytest.raises(ValueError, match="UTC"):
        synthetic_weather(CHICAGO, idx.tz_localize(None))


def test_fixture_backed_fakes_serve_the_committed_files():
    station = FakeStationAdapter.from_psv().fetch_year(CHICAGO, 2023, frozenset({v.DRY_BULB}))
    assert station.raw_obs and len(station.frame) > 40
    assert FakeStationAdapter.from_psv().fetch_year(CHICAGO, 2022, frozenset()).frame.empty

    era5 = FakeReanalysisAdapter.from_csv().fetch_year(CHICAGO, 2023, frozenset())
    assert not era5.frame.empty and not era5.raw_obs

    power = FakeSolarAdapter.from_json().fetch_year(CHICAGO, 2023, frozenset())
    assert not power.frame.empty
    assert power.frame.index.min() > pd.Timestamp("2023-06-21", tz="UTC")  # interval ends


def test_fake_era5_without_key_raises_credentials_missing():
    era5 = FakeReanalysisAdapter(has_key=False)
    with pytest.raises(CredentialsMissing):
        era5.check_credentials()
    with pytest.raises(CredentialsMissing):
        era5.fetch_year(CHICAGO, 2022, frozenset())
