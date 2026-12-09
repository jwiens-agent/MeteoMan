"""ERA5 adapter: Copernicus CDS time-series dataset (PLAN §2.2, T13).

One request fetches one point for one UTC calendar year (or, for the live test, a shorter
date range) from ``reanalysis-era5-single-levels-timeseries``. The point is the nearest
0.25 degree grid point; the grid point actually used is recorded in ``meta``.

Conventions (PLAN §2.2, §1):

* instantaneous variables are labelled with their valid time;
* accumulations (``ssrd``, ``strd``, ``tp``) cover the hour **ending** at the valid time, so
  the valid time already is the interval-end label and no shift is applied (this was checked
  against a live fetch: ``ssrd`` is zero for the hour ending at 03 UTC in June at 42 N, 88 W
  and non-zero for the hour ending at 11 UTC, the first hour after sunrise);
* J/m² -> Wh/m² by /3600, m -> mm by x1000, cloud cover 0-1 -> tenths, K -> degC.

Credentials come from the environment only (``CDSAPI_URL``, ``CDSAPI_KEY``) and are never
logged, stored in ``meta`` or echoed in an error message.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
import os
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd

from meteoman.core import variables as V
from meteoman.core.errors import MeteoManError
from meteoman.core.model import Site
from meteoman.sources.base import SourceData, SourceKind

log = logging.getLogger(__name__)

DATASET_ID = "reanalysis-era5-single-levels-timeseries"
DOI = "10.24381/1cf1ad76"
DEFAULT_URL = "https://cds.climate.copernicus.eu/api"
URL_VAR = "CDSAPI_URL"
KEY_VAR = "CDSAPI_KEY"

#: CDS variable names requested (PLAN §2.2), in request order.
CDS_VARIABLES: tuple[str, ...] = (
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
)

#: Short names of the CSV columns the dataset returns for those variables.
_CSV_COLUMNS = ("t2m", "d2m", "sp", "msl", "u10", "v10", "tp", "tcc", "ssrd", "strd")

#: Canonical columns this adapter can supply.
PROVIDED: frozenset[str] = frozenset(
    {
        V.DRY_BULB,
        V.DEW_POINT,
        V.PRESSURE,
        V.WIND_SPEED,
        V.WIND_DIR,
        V.TOTAL_SKY,
        V.PRECIP,
        V.GHI,
        V.HORIZ_IR,
    }
)

FIRST_YEAR = 1940  # start of ERA5

_R_DRY = 287.05  # J/(kg K)
_G = 9.80665  # m/s²
_LAPSE = 0.0065  # K/m, only to estimate the mean temperature of the reduction layer


class CredentialsMissing(MeteoManError):
    """The CDS key is not configured. The message names the environment variables."""

    def __init__(self, detail: str = "") -> None:
        msg = (
            f"ERA5 needs Copernicus CDS credentials: set the environment variable {KEY_VAR} "
            f"(your CDS personal access token) and optionally {URL_VAR} "
            f"(default {DEFAULT_URL})."
        )
        super().__init__(f"{msg} {detail}".strip())


class CdsRequestError(MeteoManError):
    """The CDS request failed. The message never contains the key."""


class Era5FormatError(MeteoManError, ValueError):
    """The CDS reply is not the CSV this adapter expects."""


@runtime_checkable
class CdsClient(Protocol):
    """What the adapter needs from a CDS client: run one request, return the reply bytes.

    The reply is the CSV text itself or a zip archive holding one CSV (what the CDS sends).
    """

    def retrieve(self, dataset: str, request: dict) -> bytes: ...


# One process-wide lock: CDS policy asks for sequential requests, and parallel or invalid
# requests can get an account suspended (PLAN risk R2).
_REQUEST_LOCK = threading.Lock()


def _read_credentials() -> tuple[str, str]:
    """Return ``(url, key)`` from the environment, or raise :class:`CredentialsMissing`.

    A legacy ``<UID>:<token>`` key is reduced to the token: the current CDS rejects the
    prefix and cdsapi would otherwise pick its removed legacy endpoint.
    """
    raw = os.environ.get(KEY_VAR, "")
    key = raw.rsplit(":", 1)[-1].strip()
    if not key:
        raise CredentialsMissing()
    url = os.environ.get(URL_VAR, "").strip() or DEFAULT_URL
    return url, key


def check_credentials() -> None:
    """Raise :class:`CredentialsMissing` when no CDS key is configured (no network)."""
    _read_credentials()


def _redact(text: str, key: str, raw_key: str) -> str:
    # longest first, so a "<UID>:<token>" value goes whole before its token part
    for secret in sorted({key, raw_key}, key=len, reverse=True):
        if secret:
            text = text.replace(secret, "***")
    return text


class CdsApiClient:
    """:class:`CdsClient` backed by ``cdsapi``; credentials from the environment only."""

    def retrieve(self, dataset: str, request: dict) -> bytes:
        url, key = _read_credentials()
        raw_key = os.environ.get(KEY_VAR, "")
        import cdsapi  # imported late: importing it is slow and the fake path never needs it

        with _REQUEST_LOCK:
            try:
                client = cdsapi.Client(
                    url=url, key=key, quiet=True, progress=False, retry_max=10, sleep_max=30
                )
                with tempfile.TemporaryDirectory(prefix="meteoman-era5-") as tmp:
                    target = str(Path(tmp) / "reply.bin")
                    client.retrieve(dataset, request, target)
                    return Path(target).read_bytes()
            except Exception as exc:
                msg = _redact(str(exc), key, raw_key)
                # The first lines carry the CDS reason (licence, quota, bad request).
                raise CdsRequestError(
                    f"CDS request for {dataset} failed ({type(exc).__name__}): {msg[:600]}"
                ) from None


def location_key(lat: float, lon: float) -> str:
    """Cache location key: the point rounded to 0.01° (PLAN §2.2)."""
    return f"{round(lat, 2):+.2f},{round(lon, 2):+.2f}"


def build_request(lat: float, lon: float, start: dt.date, end: dt.date) -> dict:
    """The CDS request body for one point and an inclusive UTC date range.

    The point is rounded to 0.01° (same rounding as the cache key).
    """
    return {
        "variable": list(CDS_VARIABLES),
        "location": {"latitude": round(lat, 2), "longitude": round(lon, 2)},
        "date": f"{start.isoformat()}/{end.isoformat()}",
        "data_format": "csv",
    }


def build_year_request(lat: float, lon: float, year: int) -> dict:
    """The request for one UTC calendar year."""
    return build_request(lat, lon, dt.date(year, 1, 1), dt.date(year, 12, 31))


def estimate_elevation_m(sp_pa, msl_pa, t2m_c=15.0) -> float:
    """Elevation (m) from mean surface and mean-sea-level pressure (D22, hypsometric equation).

    ``z = R T_m / g * ln(msl / sp)`` where ``T_m`` is the mean temperature of the layer between
    the surface and sea level: the 2 m temperature plus half the standard lapse over ``z``
    (a few fixed-point iterations). Inputs may be scalars or arrays; hours with NaN are skipped.
    """
    sp = np.asarray(sp_pa, dtype=float)
    msl = np.asarray(msl_pa, dtype=float)
    t_k = np.asarray(t2m_c, dtype=float) + 273.15
    sp, msl, t_k = np.broadcast_arrays(sp, msl, t_k)
    ok = np.isfinite(sp) & np.isfinite(msl) & np.isfinite(t_k) & (sp > 0) & (msl > 0)
    if not ok.any():
        raise ValueError("no valid pressure/temperature pairs to estimate elevation from")
    ln_ratio = float(np.mean(np.log(msl[ok] / sp[ok])))
    t_mean = float(np.mean(t_k[ok]))
    z = 0.0
    for _ in range(5):
        z = _R_DRY * (t_mean + _LAPSE * z / 2.0) / _G * ln_ratio
    return z


def _unzip_csv(payload: bytes) -> str:
    if payload[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if len(names) != 1:
                raise Era5FormatError(f"expected one CSV in the CDS archive, found {names}")
            return zf.read(names[0]).decode("utf-8")
    return payload.decode("utf-8")


def parse_csv(payload: bytes) -> tuple[pd.DataFrame, dict]:
    """Parse a CDS reply into the canonical frame and a dict with the grid point and raw means.

    The frame is indexed by UTC valid time. Accumulations keep their valid time as the label,
    which is the END of the hour they cover.
    """
    text = _unzip_csv(payload)
    try:
        raw = pd.read_csv(io.StringIO(text))
    except Exception as exc:
        raise Era5FormatError(f"cannot read the CDS reply as CSV: {exc}") from None
    needed = ["valid_time", *_CSV_COLUMNS, "latitude", "longitude"]
    missing = [c for c in needed if c not in raw.columns]
    if missing:
        raise Era5FormatError(f"CDS CSV lacks columns {missing}; has {list(raw.columns)}")
    if raw.empty:
        raise Era5FormatError("CDS CSV has no rows")

    index = pd.DatetimeIndex(pd.to_datetime(raw["valid_time"], utc=True), name="valid_time")
    u = raw["u10"].to_numpy(float)
    v = raw["v10"].to_numpy(float)
    speed = np.hypot(u, v)
    # Meteorological direction: where the wind comes FROM, clockwise from north.
    direction = np.mod(270.0 - np.degrees(np.arctan2(v, u)), 360.0)
    direction = np.where(speed == 0.0, 0.0, np.where(direction == 0.0, 360.0, direction))
    # Rounding noise can leave a tiny negative accumulation.
    frame = pd.DataFrame(
        {
            V.DRY_BULB: raw["t2m"].to_numpy(float) - 273.15,
            V.DEW_POINT: raw["d2m"].to_numpy(float) - 273.15,
            V.PRESSURE: raw["sp"].to_numpy(float),
            V.WIND_SPEED: speed,
            V.WIND_DIR: direction,
            V.TOTAL_SKY: np.clip(raw["tcc"].to_numpy(float), 0.0, 1.0) * 10.0,
            V.PRECIP: np.maximum(raw["tp"].to_numpy(float), 0.0) * 1000.0,
            V.GHI: np.maximum(raw["ssrd"].to_numpy(float), 0.0) / 3600.0,
            V.HORIZ_IR: np.maximum(raw["strd"].to_numpy(float), 0.0) / 3600.0,
        },
        index=index,
    )
    frame = frame[~frame.index.duplicated(keep="first")].sort_index()
    raw_by_time = raw.assign(_t=index).drop_duplicates("_t").set_index("_t").sort_index()
    info = {
        "grid_lat": float(raw["latitude"].iloc[0]),
        "grid_lon": float(raw["longitude"].iloc[0]),
        "sp_pa": raw_by_time["sp"].to_numpy(float),
        "msl_pa": raw_by_time["msl"].to_numpy(float),
        "t2m_c": raw_by_time["t2m"].to_numpy(float) - 273.15,
    }
    return frame, info


class Era5Adapter:
    """ERA5 reanalysis source (PLAN §2.2). Callers pick years with ``keyed_by="valid_time"``."""

    name = "era5"
    kind = SourceKind.REANALYSIS
    licence = "CC-BY-4.0"
    attribution = (
        "Contains modified Copernicus Climate Change Service information {years}. "
        "Hersbach et al., ERA5 hourly data on single levels from 1940 to present, "
        f"doi:{DOI}."
    )
    citation = (
        "Hersbach, H. et al. (2023): ERA5 hourly data on single levels from 1940 to present. "
        "Copernicus Climate Change Service (C3S) Climate Data Store (CDS). "
        f"doi:{DOI}"
    )
    variables = PROVIDED

    def __init__(self, client: CdsClient | None = None) -> None:
        self._client: CdsClient = client if client is not None else CdsApiClient()

    def available_years(self, site: Site) -> range | None:
        return range(FIRST_YEAR, dt.datetime.now(dt.UTC).year + 1)

    def fetch_year(self, site: Site, year: int, variables: frozenset[str]) -> SourceData:
        return self.fetch_range(site, dt.date(year, 1, 1), dt.date(year, 12, 31), variables)

    def fetch_range(
        self, site: Site, start: dt.date, end: dt.date, variables: frozenset[str]
    ) -> SourceData:
        """Fetch an inclusive UTC date range (``fetch_year`` is one full calendar year)."""
        unknown = set(variables) - PROVIDED
        if unknown:
            raise ValueError(f"ERA5 does not provide {sorted(unknown)}")
        request = build_request(site.lat, site.lon, start, end)
        log.info(
            "ERA5 request: dataset=%s point=%s dates=%s",
            DATASET_ID,
            location_key(site.lat, site.lon),
            request["date"],
        )
        payload = self._client.retrieve(DATASET_ID, request)
        retrieved = dt.datetime.now(dt.UTC)
        frame, info = parse_csv(payload)

        lo = pd.Timestamp(start, tz="UTC")
        hi = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
        frame = frame[(frame.index >= lo) & (frame.index < hi)]
        if frame.empty:
            raise Era5FormatError(f"CDS reply holds no rows between {start} and {end}")
        frame = frame[[c for c in V.ALL_VARIABLES if c in variables]]

        elevation = estimate_elevation_m(info["sp_pa"], info["msl_pa"], info["t2m_c"])
        meta = {
            "source": self.name,
            "dataset": DATASET_ID,
            "doi": DOI,
            "url": os.environ.get(URL_VAR, "").strip() or DEFAULT_URL,
            "request": request,
            "location_key": location_key(site.lat, site.lon),
            "requested_lat": request["location"]["latitude"],
            "requested_lon": request["location"]["longitude"],
            "grid_lat": info["grid_lat"],
            "grid_lon": info["grid_lon"],
            "elevation_estimate_m": round(elevation, 1),
            "retrieved_utc": retrieved.isoformat(timespec="seconds"),
            "attribution_years": f"{frame.index.min().year}"
            if frame.index.min().year == frame.index.max().year
            else f"{frame.index.min().year}-{frame.index.max().year}",
            "accumulation_label": "interval_end",
            "cache_hit": False,
        }
        return SourceData(source=self.name, frame=frame, raw_obs=False, meta=meta)
