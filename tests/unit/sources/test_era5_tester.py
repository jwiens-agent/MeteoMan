"""Independent tester checks for the ERA5 adapter (T13). Offline, behaviour only."""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pytest

from meteoman.core import variables as V
from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.era5 import CredentialsMissing, Era5Adapter

FIXTURE = Path(__file__).parents[2] / "fixtures" / "era5" / "chicago_2023-06-20_22.csv"
SITE = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
DUMMY = "tester-dummy-key-91b7c2"


class Fake:
    def __init__(self):
        self.calls = []

    def retrieve(self, dataset, request):
        self.calls.append((dataset, request))
        return FIXTURE.read_bytes()


def _fetch(variables=None):
    fake = Fake()
    data = Era5Adapter(client=fake).fetch_range(
        SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), variables or frozenset(era5.PROVIDED)
    )
    return fake, data


def test_three_day_fetch_shape_and_utc_hourly_index():
    fake, data = _fetch()
    f = data.frame
    assert len(f) == 72
    assert str(f.index.tz) == "UTC"
    assert f.index[0] == f.index[0].normalize()
    assert (f.index.to_series().diff().dropna() == dt.timedelta(hours=1)).all()
    assert fake.calls[0][0] == "reanalysis-era5-single-levels-timeseries"
    assert fake.calls[0][1]["date"] == "2023-06-20/2023-06-22"


def test_variable_subset_is_respected_and_physical_ranges():
    _, data = _fetch(frozenset({V.DRY_BULB}))
    assert list(data.frame.columns) == [V.DRY_BULB]
    full = _fetch()[1].frame
    for col in full.columns:
        assert full[col].notna().all()
    assert full.iloc[:, 0].between(-60, 60).all()


def test_unknown_variable_rejected():
    with pytest.raises(ValueError):
        Era5Adapter(client=Fake()).fetch_range(
            SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), frozenset({"not_a_variable"})
        )


def test_elevation_estimate_reasonable_for_chicago_fixture():
    _, data = _fetch()
    # O'Hare area is ~200 m; ERA5 orography is smoothed, so allow a wide band.
    assert 100 < data.meta["elevation_estimate_m"] < 320


def test_missing_key_names_both_variables(monkeypatch):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    monkeypatch.delenv("CDSAPI_URL", raising=False)
    with pytest.raises(CredentialsMissing) as exc:
        era5.check_credentials()
    assert "CDSAPI_KEY" in str(exc.value) and "CDSAPI_URL" in str(exc.value)


def test_key_absent_from_logs_and_meta(monkeypatch, caplog):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY)
    caplog.set_level(logging.DEBUG)
    _, data = _fetch()
    assert DUMMY not in caplog.text
    assert DUMMY not in repr(data.meta)
