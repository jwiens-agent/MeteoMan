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

Unpublished dates (R2): ERA5T lags real time by about 5 days, so nothing later than
:func:`latest_available_date` (UTC date of now minus 7 days) is ever requested. A fully
unpublished range sends no request and yields an empty frame plus a warning.

:meth:`Era5Adapter.fetch_years` is the batched form: one request per contiguous run of
uncached years, split afterwards into the same per-year cache entries ``fetch_year`` writes
(so each reader understands the other's entries). A request the CDS rejects as too large, or
for cost or limit reasons, is retried as two half runs, down to single years.

Credentials come from the environment only (``CDSAPI_URL``, ``CDSAPI_KEY``) and are never
logged, stored in ``meta`` or echoed in an error message.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import logging
import os
import re
import tempfile
import threading
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd

from meteoman.core import variables as V
from meteoman.core.cache import RawCache, entry_retrieved
from meteoman.core.errors import MeteoManError, SourceUnavailable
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
#: Days ERA5T lags behind real time (dataset page: about 5), plus a margin.
LATENCY_DAYS = 7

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


class CdsRequestError(SourceUnavailable):
    """The CDS request failed. The message never contains the key."""


class CdsTransportError(CdsRequestError):
    """The request never got a CDS answer (connection failure, timeout).

    A smaller request does not help, so :func:`is_size_error` is always ``False`` for it.
    """


class Era5FormatError(SourceUnavailable, ValueError):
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


def _is_transport_failure(exc: BaseException) -> bool:
    """True for everything that is not a provider rejection.

    Every ``OSError`` except ``requests.HTTPError`` counts: all Requests exceptions
    (connection, timeout, chunked or content decoding), the builtin connection and timeout
    errors and local file errors. Only an HTTP error status or a CDS processing failure is a
    rejection a smaller request can fix; :func:`is_size_error` judges those by message.
    """
    if not isinstance(exc, OSError):
        return False
    return not any(
        c.__module__.startswith("requests.") and c.__name__ == "HTTPError"
        for c in type(exc).__mro__
    )


class CdsApiClient:
    """:class:`CdsClient` backed by ``cdsapi``; credentials from the environment only.

    The client is built with ``retry_max=3`` (the same budget as POWER, T12) and
    ``sleep_max=30``. Worst case with the process-wide request lock held: the retries add at
    most 3 x 30 s = 90 s of sleeping on top of the time CDS needs for the job (queue plus
    processing). cdsapi polls until the job ends and has no overall timeout, so the queue
    wait itself is not bounded here; a 3-day request took 2.3 s in the live test. Other
    ERA5 requests in the same process wait for the lock for that long.
    """

    RETRY_MAX = 3
    SLEEP_MAX = 30

    @property
    def url(self) -> str:
        """The CDS endpoint this client uses (never the key)."""
        return os.environ.get(URL_VAR, "").strip() or DEFAULT_URL

    def retrieve(self, dataset: str, request: dict) -> bytes:
        url, key = _read_credentials()
        raw_key = os.environ.get(KEY_VAR, "")
        import cdsapi  # imported late: importing it is slow and the fake path never needs it

        with _REQUEST_LOCK:
            try:
                client = cdsapi.Client(
                    url=url,
                    key=key,
                    quiet=True,
                    progress=False,
                    retry_max=self.RETRY_MAX,
                    sleep_max=self.SLEEP_MAX,
                )
                with tempfile.TemporaryDirectory(prefix="meteoman-era5-") as tmp:
                    target = str(Path(tmp) / "reply.bin")
                    client.retrieve(dataset, request, target)
                    return Path(target).read_bytes()
            except Exception as exc:
                msg = _redact(str(exc), key, raw_key)
                # Classified by exception type, never by message text: a Requests
                # connection error also says "Max retries exceeded".
                kind = CdsTransportError if _is_transport_failure(exc) else CdsRequestError
                # The first lines carry the CDS reason (licence, quota, bad request).
                raise kind(
                    f"CDS request for {dataset} failed ({type(exc).__name__}): {msg[:600]}"
                ) from None


def latest_available_date(now: dt.datetime) -> dt.date:
    """UTC date of ``now`` minus 7 days: the newest date a request may ask for (R2)."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(dt.UTC).date() - dt.timedelta(days=LATENCY_DAYS)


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


_SIZE_ERROR = re.compile(r"too large|cost|limits? exceeded", re.IGNORECASE)
_NOT_SIZE_ERROR = re.compile(r"rate.?limit|too many requests", re.IGNORECASE)
_VALID_TIME = re.compile(
    r"(\d{4})-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?"
)

#: Called by :meth:`Era5Adapter.fetch_years` as ``(years_done, years_total, note)``.
#: ``years_done`` counts half a year for every year of a request in flight; ``note`` is a
#: short text while a CDS request is waiting, else ``None``.
BatchProgress = Callable[[float, int, "str | None"], None]


def is_size_error(exc: BaseException) -> bool:
    """True when ``exc`` is a CDS rejection that splitting the request can fix.

    That is a too-large, cost or limit error. Rate limits (a smaller request does not help)
    and errors that are not :class:`CdsRequestError` do not count.
    """
    if not isinstance(exc, CdsRequestError) or isinstance(exc, CdsTransportError):
        return False
    msg = str(exc)
    return bool(_SIZE_ERROR.search(msg)) and not _NOT_SIZE_ERROR.search(msg)


def split_csv_by_year(text: str) -> dict[int, bytes]:
    """Split a CDS CSV into one CSV (header plus its rows, text unchanged) per UTC year.

    The year is the UTC year of ``valid_time`` (no offset, ``Z`` or ``+00:00``; any other
    offset raises :class:`Era5FormatError`). Malformed rows raise it too. Lines are kept
    verbatim, so each
    piece parses to exactly the values the one-year request would have returned.
    """
    lines = text.lstrip("\ufeff").splitlines(keepends=True)  # a BOM is accepted, as parse_csv
    if not lines:
        raise Era5FormatError("CDS CSV has no rows")
    header = lines[0]
    cols = [c.strip() for c in _csv_fields(header)]
    if "valid_time" not in cols:
        raise Era5FormatError(f"CDS CSV lacks columns ['valid_time']; has {cols}")
    idx = cols.index("valid_time")
    head = header if header.endswith("\n") else header + "\n"
    rows: dict[int, list[str]] = {}
    for row_no, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        fields = _csv_fields(line)
        if len(fields) != len(cols):
            raise Era5FormatError(
                f"CDS CSV row {row_no} has {len(fields)} field(s), the header has "
                f"{len(cols)}: {line.strip()[:80]!r}"
            )
        year = _utc_year(fields[idx])
        rows.setdefault(year, []).append(line if line.endswith("\n") else line + "\n")
    return {year: (head + "".join(body)).encode("utf-8") for year, body in rows.items()}


def _csv_fields(line: str) -> list[str]:
    try:
        return next(csv.reader([line.rstrip("\r\n")]), [])
    except csv.Error as exc:
        raise Era5FormatError(f"cannot read a CDS CSV line: {exc}") from None


def _utc_year(value: str) -> int:
    """UTC year of a ``valid_time``: no offset, ``Z`` or a zero offset; any other is refused."""
    m = _VALID_TIME.fullmatch(value.strip())
    if m is None:
        raise Era5FormatError(f"cannot read a year from valid_time {value.strip()!r}")
    offset = m.group(2)
    if offset is not None and offset != "Z" and offset[1:].replace(":", "").strip("0"):
        raise Era5FormatError(
            f"valid_time {value.strip()!r} has a non-UTC offset; ERA5 times must be UTC"
        )
    return int(m.group(1))


def _contiguous_runs(years: list[int]) -> list[list[int]]:
    """Group sorted ``years`` into runs of consecutive years."""
    runs: list[list[int]] = []
    for year in years:
        if runs and runs[-1][-1] == year - 1:
            runs[-1].append(year)
        else:
            runs.append([year])
    return runs


def _span_label(run: list[int]) -> str:
    return f"{run[0]}" if len(run) == 1 else f"{run[0]}-{run[-1]}"


def _unzip_csv(payload: bytes) -> str:
    try:
        if payload[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(payload)) as zf:
                names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
                if len(names) != 1:
                    raise Era5FormatError(f"expected one CSV in the CDS archive, found {names}")
                return zf.read(names[0]).decode("utf-8")
        return payload.decode("utf-8")
    except zipfile.BadZipFile as exc:
        raise Era5FormatError(f"the CDS reply is a corrupt zip archive: {exc}") from None
    except (UnicodeDecodeError, EOFError, zlib.error) as exc:
        raise Era5FormatError(f"cannot decode the CDS reply: {exc}") from None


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

    try:
        index = pd.DatetimeIndex(
            pd.to_datetime(raw["valid_time"], utc=True, format="ISO8601"), name="valid_time"
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise Era5FormatError(f"CDS CSV has an unreadable valid_time: {exc}") from None
    if index.isna().any():
        raise Era5FormatError("CDS CSV has an empty valid_time")
    numbers: dict[str, np.ndarray] = {}
    for col in (*_CSV_COLUMNS, "latitude", "longitude"):
        try:
            values = raw[col].to_numpy(float)
        except (ValueError, TypeError) as exc:
            raise Era5FormatError(f"CDS CSV column {col} is not numeric: {exc}") from None
        if not np.isfinite(values).all():
            raise Era5FormatError(f"CDS CSV column {col} has an empty or non-finite value")
        numbers[col] = values
    u = numbers["u10"]
    v = numbers["v10"]
    speed = np.hypot(u, v)
    # Meteorological direction: where the wind comes FROM, clockwise from north.
    direction = np.mod(270.0 - np.degrees(np.arctan2(v, u)), 360.0)
    direction = np.where(speed == 0.0, 0.0, np.where(direction == 0.0, 360.0, direction))
    # Rounding noise can leave a tiny negative accumulation.
    frame = pd.DataFrame(
        {
            V.DRY_BULB: numbers["t2m"] - 273.15,
            V.DEW_POINT: numbers["d2m"] - 273.15,
            V.PRESSURE: numbers["sp"],
            V.WIND_SPEED: speed,
            V.WIND_DIR: direction,
            V.TOTAL_SKY: np.clip(numbers["tcc"], 0.0, 1.0) * 10.0,
            V.PRECIP: np.maximum(numbers["tp"], 0.0) * 1000.0,
            V.GHI: np.maximum(numbers["ssrd"], 0.0) / 3600.0,
            V.HORIZ_IR: np.maximum(numbers["strd"], 0.0) / 3600.0,
        },
        index=index,
    )
    frame = frame[~frame.index.duplicated(keep="first")].sort_index()
    raw_by_time = raw.assign(_t=index).drop_duplicates("_t").set_index("_t").sort_index()
    info = {
        "grid_lat": float(numbers["latitude"][0]),
        "grid_lon": float(numbers["longitude"][0]),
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

    def __init__(
        self,
        client: CdsClient | None = None,
        cache: RawCache | None = None,
        now: Callable[[], dt.datetime] | None = None,
    ) -> None:
        self._client: CdsClient = client if client is not None else CdsApiClient()
        self._cache = cache
        self._now: Callable[[], dt.datetime] = now or (lambda: dt.datetime.now(dt.UTC))

    def latest_available_date(self, now: dt.datetime | None = None) -> dt.date:
        """Last UTC date ERA5T can be assumed to hold: the UTC date of now minus 7 days."""
        return latest_available_date(now or self._now())

    def available_years(self, site: Site) -> range | None:
        return range(FIRST_YEAR, self._now().astimezone(dt.UTC).year + 1)

    def _check_year(self, year: int) -> None:
        last = self._now().astimezone(dt.UTC).year
        if not FIRST_YEAR <= year <= last:
            raise ValueError(f"ERA5 covers {FIRST_YEAR}..{last}; got year {year}")

    @staticmethod
    def _check_variables(variables: frozenset[str]) -> None:
        unknown = set(variables) - PROVIDED
        if unknown:
            raise ValueError(f"ERA5 does not provide {sorted(unknown)}")

    def _url(self) -> str:
        return getattr(self._client, "url", None) or (
            os.environ.get(URL_VAR, "").strip() or DEFAULT_URL
        )

    def fetch_year(self, site: Site, year: int, variables: frozenset[str]) -> SourceData:
        """One UTC calendar year, read through the raw cache (D10) when one is configured.

        The end date is clamped to :meth:`latest_available_date`; a year with nothing
        published yet sends no request, is not cached and comes back empty.
        """
        self._check_year(year)
        self._check_variables(variables)
        start = dt.date(year, 1, 1)
        end = min(dt.date(year, 12, 31), self.latest_available_date())
        if end < start:
            return self._empty(site, start, end, variables)
        cache = self._cache
        if cache is not None:
            key = location_key(site.lat, site.lon)
            side = cache.sidecar("era5", key, year)
            retrieved = entry_retrieved(side, self._now(), year, LATENCY_DAYS, end=end)
            # age was judged above from the entry itself (D10), so no max_age here
            payload = cache.get("era5", key, year, None) if retrieved is not None else None
            if payload is not None and side is not None and retrieved is not None:
                return self._build(
                    site,
                    payload,
                    start,
                    end,
                    variables,
                    build_request(site.lat, site.lon, start, end),
                    retrieved=retrieved.isoformat(timespec="seconds"),
                    cache_hit=True,
                    url=side.get("url"),
                )
        return self._fetch(site, start, end, variables, cache_year=year)

    def fetch_years(
        self,
        site: Site,
        years: list[int] | range,
        variables: frozenset[str],
        progress: BatchProgress | None = None,
    ) -> dict[int, SourceData]:
        """Several UTC years with one CDS request per contiguous run of uncached years.

        Each year is first looked up in the raw cache exactly as :meth:`fetch_year` does.
        The missing years are grouped into contiguous runs; each run is one ``retrieve`` (end
        date clamped to :meth:`latest_available_date`) whose CSV is split by UTC calendar
        year into SourceData and the same per-year cache entries ``fetch_year`` writes.
        Years with nothing published come back empty, send no request and are not cached.
        A request the CDS rejects as too large (or for cost or limit reasons) is split in
        half and retried, down to single years; a single year that fails is raised.

        Returns ``{year: SourceData}`` for every requested year.
        """
        ys = sorted(set(years))
        for year in ys:
            self._check_year(year)
        self._check_variables(variables)
        now = self._now()
        latest = self.latest_available_date(now)
        total = len(ys)
        results: dict[int, SourceData] = {}
        ends: dict[int, dt.date] = {}
        missing: list[int] = []
        for year in ys:
            start = dt.date(year, 1, 1)
            end = min(dt.date(year, 12, 31), latest)
            ends[year] = end
            if end < start:
                results[year] = self._empty(site, start, end, variables)
                continue
            hit = self._cached_year(site, year, start, end, variables, now)
            if hit is not None:
                results[year] = hit
            else:
                missing.append(year)
        done = float(len(results))
        if progress is not None:
            progress(done, total, None)
        for run in _contiguous_runs(missing):
            done = self._fetch_run(site, run, variables, ends, results, progress, done, total)
        return {y: results[y] for y in ys}

    def _cached_year(
        self,
        site: Site,
        year: int,
        start: dt.date,
        end: dt.date,
        variables: frozenset[str],
        now: dt.datetime,
    ) -> SourceData | None:
        """The cache hit :meth:`fetch_year` would return for this year, else ``None``."""
        cache = self._cache
        if cache is None:
            return None
        key = location_key(site.lat, site.lon)
        side = cache.sidecar("era5", key, year)
        retrieved = entry_retrieved(side, now, year, LATENCY_DAYS, end=end)
        payload = cache.get("era5", key, year, None) if retrieved is not None else None
        if payload is None or side is None or retrieved is None:
            return None
        return self._build(
            site,
            payload,
            start,
            end,
            variables,
            build_request(site.lat, site.lon, start, end),
            retrieved=retrieved.isoformat(timespec="seconds"),
            cache_hit=True,
            url=side.get("url"),
        )

    def _fetch_run(
        self,
        site: Site,
        run: list[int],
        variables: frozenset[str],
        ends: dict[int, dt.date],
        results: dict[int, SourceData],
        progress: BatchProgress | None,
        done: float,
        total: int,
    ) -> float:
        """One request for the contiguous ``run``; on a size error two half requests."""
        first, last = run[0], run[-1]
        request = build_request(site.lat, site.lon, dt.date(first, 1, 1), ends[last])
        label = _span_label(run)
        log.info(
            "ERA5 request: dataset=%s point=%s dates=%s (%d year(s))",
            DATASET_ID,
            location_key(site.lat, site.lon),
            request["date"],
            len(run),
        )
        if progress is not None:
            progress(done + len(run) / 2, total, f"waiting for the CDS to deliver ERA5 {label}")
        try:
            payload = self._client.retrieve(DATASET_ID, request)
        except CdsRequestError as exc:
            if len(run) == 1 or not is_size_error(exc):
                raise
            mid = len(run) // 2
            log.warning(
                "ERA5: CDS rejected the request for %s as too large or over a limit; "
                "splitting into %s and %s",
                label,
                _span_label(run[:mid]),
                _span_label(run[mid:]),
            )
            done = self._fetch_run(site, run[:mid], variables, ends, results, progress, done, total)
            return self._fetch_run(site, run[mid:], variables, ends, results, progress, done, total)
        retrieved = self._now().astimezone(dt.UTC).isoformat(timespec="seconds")
        chunks = split_csv_by_year(_unzip_csv(payload))
        url = self._url()
        problem: Exception | None = None
        for year in run:
            start, end = dt.date(year, 1, 1), ends[year]
            chunk = chunks.get(year)
            try:
                if chunk is None:
                    raise Era5FormatError(f"CDS reply holds no rows between {start} and {end}")
                data = self._build(
                    site,
                    chunk,
                    start,
                    end,
                    variables,
                    request,
                    retrieved=retrieved,
                    cache_hit=False,
                    url=url,
                )
            except Era5FormatError as exc:
                problem = problem or exc
                continue
            results[year] = data
            if self._cache is not None:
                # the same entry fetch_year writes: no credentials, only url, dataset,
                # request, grid point, retrieval time and the clamped end date
                self._cache.put(
                    "era5",
                    location_key(site.lat, site.lon),
                    year,
                    chunk,
                    {
                        "url": data.meta["url"],
                        "dataset": DATASET_ID,
                        "request": request,
                        "grid_lat": data.meta["grid_lat"],
                        "grid_lon": data.meta["grid_lon"],
                        "retrieved_utc": retrieved,
                        "end": end.isoformat(),
                    },
                )
        if problem is not None:
            raise problem
        done += len(run)
        if progress is not None:
            progress(done, total, None)
        return done

    def fetch_range(
        self, site: Site, start: dt.date, end: dt.date, variables: frozenset[str]
    ) -> SourceData:
        """Fetch an inclusive UTC date range, clamped to the published dates (never cached)."""
        self._check_variables(variables)
        for d in (start, end):
            self._check_year(d.year)
        end = min(end, self.latest_available_date())
        if end < start:
            return self._empty(site, start, end, variables)
        return self._fetch(site, start, end, variables, cache_year=None)

    def _empty(
        self, site: Site, start: dt.date, end: dt.date, variables: frozenset[str]
    ) -> SourceData:
        log.warning(
            "ERA5: nothing published yet for %s..%s (latest available %s); no request sent",
            start,
            end,
            self.latest_available_date(),
        )
        cols = [c for c in V.ALL_VARIABLES if c in variables]
        frame = pd.DataFrame(
            {c: pd.Series(dtype=float) for c in cols},
            index=pd.DatetimeIndex([], tz="UTC", name="valid_time"),
        )
        meta = {
            "source": self.name,
            "dataset": DATASET_ID,
            "doi": DOI,
            "url": self._url(),
            "request": None,
            "location_key": location_key(site.lat, site.lon),
            "requested_lat": round(site.lat, 2),
            "requested_lon": round(site.lon, 2),
            "grid_lat": None,
            "grid_lon": None,
            "elevation_estimate_m": None,
            "retrieved_utc": None,
            "attribution_years": "",
            "accumulation_label": "interval_end",
            "cache_hit": False,
        }
        return SourceData(source=self.name, frame=frame, raw_obs=False, meta=meta)

    def _fetch(
        self,
        site: Site,
        start: dt.date,
        end: dt.date,
        variables: frozenset[str],
        cache_year: int | None,
    ) -> SourceData:
        request = build_request(site.lat, site.lon, start, end)
        log.info(
            "ERA5 request: dataset=%s point=%s dates=%s",
            DATASET_ID,
            location_key(site.lat, site.lon),
            request["date"],
        )
        payload = self._client.retrieve(DATASET_ID, request)
        # the injected clock, so the entry's age is judged on the same clock when it is read
        retrieved = self._now().astimezone(dt.UTC).isoformat(timespec="seconds")
        csv_bytes = _unzip_csv(payload).encode("utf-8")
        data = self._build(
            site,
            csv_bytes,
            start,
            end,
            variables,
            request,
            retrieved=retrieved,
            cache_hit=False,
            url=self._url(),
        )
        if cache_year is not None and self._cache is not None:
            # _build raises on an empty reply, so only a non-empty year is stored. The meta
            # holds no credentials: url, dataset, request and the grid point only.
            self._cache.put(
                "era5",
                location_key(site.lat, site.lon),
                cache_year,
                csv_bytes,
                {
                    "url": data.meta["url"],
                    "dataset": DATASET_ID,
                    "request": request,
                    "grid_lat": data.meta["grid_lat"],
                    "grid_lon": data.meta["grid_lon"],
                    "retrieved_utc": retrieved,
                    "end": end.isoformat(),
                },
            )
        return data

    def _build(
        self,
        site: Site,
        payload: bytes,
        start: dt.date,
        end: dt.date,
        variables: frozenset[str],
        request: dict,
        *,
        retrieved: str,
        cache_hit: bool,
        url: str | None,
    ) -> SourceData:
        frame, info = parse_csv(payload)
        lo = pd.Timestamp(start, tz="UTC")
        hi = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
        frame = frame[(frame.index >= lo) & (frame.index < hi)]
        if frame.empty:
            raise Era5FormatError(f"CDS reply holds no rows between {start} and {end}")
        frame = frame[[c for c in V.ALL_VARIABLES if c in variables]]

        elevation = estimate_elevation_m(info["sp_pa"], info["msl_pa"], info["t2m_c"])
        first, last = frame.index.min().year, frame.index.max().year
        meta = {
            "source": self.name,
            "dataset": DATASET_ID,
            "doi": DOI,
            "url": url or self._url(),
            "request": request,
            "location_key": location_key(site.lat, site.lon),
            "requested_lat": request["location"]["latitude"],
            "requested_lon": request["location"]["longitude"],
            "grid_lat": info["grid_lat"],
            "grid_lon": info["grid_lon"],
            "elevation_estimate_m": round(elevation, 1),
            "retrieved_utc": retrieved,
            "attribution_years": f"{first}" if first == last else f"{first}-{last}",
            "accumulation_label": "interval_end",
            "cache_hit": cache_hit,
        }
        return SourceData(source=self.name, frame=frame, raw_obs=False, meta=meta)
