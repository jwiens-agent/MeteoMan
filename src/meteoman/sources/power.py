"""NASA POWER adapter: hourly all-sky solar irradiance (PLAN §2.3, T12).

One request fetches one point for one UTC calendar year (or, for the live test, a shorter
date range) from the POWER hourly point API. No key is needed.

Conventions (PLAN §2.3, §3.1):

* POWER stamps ``YYYYMMDDHH`` mark the **start** of the hour, so the value stamped ``HH`` is
  the interval ending at ``HH+1`` UTC. The frame is labelled with the interval **end**
  (``timegrid.power_stamp_to_interval_end``). A source file for UTC year Y therefore holds
  the intervals that *start* in Y: callers pick years with
  ``timegrid.utc_years_needed(..., keyed_by="interval_start")`` (D10a). The last interval of
  year Y ends at ``Y+1-01-01 00:00``.
* ``ALLSKY_SFC_SW_DWN`` / ``_DNI`` / ``_DIFF`` are already in Wh/m² per hour; no unit
  conversion is applied. The fill value (``-999.0``, read from the reply header) becomes NaN.

Unpublished dates (R2): measured on 2026-12-09 the newest hourly values were from
2026-08-31, about 100 days behind real time; the days after that came back as fill values.
Nothing later than :func:`latest_available_date` (UTC date of now minus 120 days) is ever
requested. A fully unpublished range sends no request and yields an empty frame plus a
warning. A reply that holds only fill values is also returned empty and is never cached.

Failures: HTTP 429, 5xx and network errors are retried (3 attempts in all, backoff 2 s then
4 s, ``Retry-After`` honoured up to 30 s). When they are exhausted, or on any other HTTP
error, :class:`SourceUnavailable` is raised; the pipeline (T18) falls back to ERA5 solar.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import time
from collections.abc import Callable

import httpx
import numpy as np
import pandas as pd

from meteoman import timegrid
from meteoman.core import variables as V
from meteoman.core.cache import RawCache, entry_max_age
from meteoman.core.errors import SourceUnavailable
from meteoman.core.model import Site
from meteoman.sources.base import SourceData, SourceKind

__all__ = ["SourceUnavailable"]  # re-exported from core.errors (D3)

log = logging.getLogger(__name__)

BASE_URL = "https://power.larc.nasa.gov/api/temporal/hourly/point"
#: Reference page behind the citation (DATA_LICENSING.md §2).
REFERENCING_URL = "https://power.larc.nasa.gov/docs/referencing/"
PARAMETERS: tuple[str, ...] = ("ALLSKY_SFC_SW_DWN", "ALLSKY_SFC_SW_DNI", "ALLSKY_SFC_SW_DIFF")
#: POWER parameter -> canonical column.
_COLUMNS = {
    "ALLSKY_SFC_SW_DWN": V.GHI,
    "ALLSKY_SFC_SW_DNI": V.DNI,
    "ALLSKY_SFC_SW_DIFF": V.DHI,
}
PROVIDED: frozenset[str] = frozenset(_COLUMNS.values())

FIRST_YEAR = 2001
#: Days the hourly values lag behind real time: measured about 100 (see module docstring),
#: plus a margin.
LATENCY_DAYS = 120
FILL_VALUE = -999.0

MAX_ATTEMPTS = 3
BACKOFF_S = (2.0, 4.0)  # sleep before attempt 2 and 3
MAX_RETRY_AFTER_S = 30.0
TIMEOUT_S = 60.0


class PowerFormatError(SourceUnavailable, ValueError):
    """The POWER reply is not the JSON this adapter expects (T18 falls back to ERA5 solar)."""


def latest_available_date(now: dt.datetime) -> dt.date:
    """UTC date of ``now`` minus 120 days: the newest date a request may ask for (R2)."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(dt.UTC).date() - dt.timedelta(days=LATENCY_DAYS)


def location_key(lat: float, lon: float) -> str:
    """Cache location key: the point rounded to 0.01° (PLAN §2.2, same format as ERA5)."""
    return f"{round(lat, 2):+.2f},{round(lon, 2):+.2f}"


def build_url(lat: float, lon: float, start: dt.date, end: dt.date) -> str:
    """The request URL of PLAN §2.3 for one point and an inclusive UTC date range.

    The point is rounded to 0.01° (same rounding as the cache key).
    """
    return (
        f"{BASE_URL}?parameters={','.join(PARAMETERS)}&community=RE"
        f"&longitude={round(lon, 2):.2f}&latitude={round(lat, 2):.2f}"
        f"&start={start:%Y%m%d}&end={end:%Y%m%d}&format=JSON&time-standard=UTC"
    )


def build_year_url(lat: float, lon: float, year: int) -> str:
    """The request URL for one UTC calendar year (``start=YYYY0101&end=YYYY1231``)."""
    return build_url(lat, lon, dt.date(year, 1, 1), dt.date(year, 12, 31))


def parse_json(payload: bytes) -> tuple[pd.DataFrame, dict]:
    """Parse a POWER reply into the canonical frame and a dict of header facts.

    The frame is indexed by UTC interval END (stamp + 1 h); fill values are NaN.
    """
    try:
        doc = json.loads(payload)
        params = doc["properties"]["parameter"]
        header = doc.get("header", {})
        coords = doc.get("geometry", {}).get("coordinates", [])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise PowerFormatError("POWER reply is not the expected JSON document") from None
    missing = [p for p in PARAMETERS if p not in params]
    if missing:
        raise PowerFormatError(f"POWER reply lacks parameters {missing}; has {list(params)}")
    fill = float(header.get("fill_value", FILL_VALUE))
    columns = {}
    for name, col in _COLUMNS.items():
        series = pd.Series(params[name], dtype=float)
        columns[col] = series.where(series != fill)
    frame = pd.DataFrame(columns)
    try:
        stamps = pd.DatetimeIndex(pd.to_datetime(frame.index, format="%Y%m%d%H"))
    except ValueError:
        raise PowerFormatError("POWER reply has a timestamp that is not YYYYMMDDHH") from None
    frame.index = timegrid.power_stamp_to_interval_end(stamps.tz_localize("UTC"))
    frame.index.name = "interval_end"
    frame = frame[~frame.index.duplicated(keep="first")].sort_index()
    info = {
        "api_version": (header.get("api") or {}).get("version"),
        "sources": header.get("sources"),
        "point_lon": float(coords[0]) if len(coords) > 0 else None,
        "point_lat": float(coords[1]) if len(coords) > 1 else None,
        "point_elevation_m": float(coords[2]) if len(coords) > 2 else None,
    }
    return frame, info


class PowerAdapter:
    """NASA POWER solar source (PLAN §2.3). Callers use ``keyed_by="interval_start"``."""

    name = "power"
    kind = SourceKind.SOLAR
    licence = "No use restriction; citation requested (NASA POWER)"
    attribution = (
        "The data was obtained from National Aeronautics and Space Administration (NASA) "
        "Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project "
        "funded through the NASA Earth Science Division. "
        "The data was obtained from the POWER Project's Hourly {version} version on {date}."
    )
    citation = f"NASA Langley Research Center (LaRC) POWER Project, Hourly API. {REFERENCING_URL}"
    variables = PROVIDED

    def __init__(
        self,
        client: httpx.Client | None = None,
        cache: RawCache | None = None,
        now: Callable[[], dt.datetime] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._client = client
        self._cache = cache
        self._now: Callable[[], dt.datetime] = now or (lambda: dt.datetime.now(dt.UTC))
        self._sleep: Callable[[float], None] = sleep or time.sleep

    def latest_available_date(self, now: dt.datetime | None = None) -> dt.date:
        """Last UTC date POWER can be assumed to hold: the UTC date of now minus 120 days."""
        return latest_available_date(now or self._now())

    def available_years(self, site: Site) -> range | None:
        return range(FIRST_YEAR, self._now().astimezone(dt.UTC).year + 1)

    def _check_year(self, year: int) -> None:
        last = self._now().astimezone(dt.UTC).year
        if not FIRST_YEAR <= year <= last:
            raise ValueError(f"POWER covers {FIRST_YEAR}..{last}; got year {year}")

    @staticmethod
    def _check_variables(variables: frozenset[str]) -> None:
        unknown = set(variables) - PROVIDED
        if unknown:
            raise ValueError(f"POWER does not provide {sorted(unknown)}")

    def fetch_year(self, site: Site, year: int, variables: frozenset[str]) -> SourceData:
        """One UTC calendar year, read through the raw cache (D10) when one is configured.

        The end date is clamped to :meth:`latest_available_date`; a year with nothing
        published yet sends no request, is not cached and comes back empty. The cached
        payload is the JSON reply; its sidecar keeps the URL, API version and retrieval time.
        """
        self._check_year(year)
        self._check_variables(variables)
        if not variables:
            return self._empty(site, dt.date(year, 1, 1), dt.date(year, 12, 31), variables)
        start = dt.date(year, 1, 1)
        end = min(dt.date(year, 12, 31), self.latest_available_date())
        if end < start:
            return self._empty(site, start, end, variables)
        cache = self._cache
        if cache is not None:
            data = self._read_cached(cache, site, year, start, end, variables)
            if data is not None:
                return data
        return self._fetch(site, start, end, variables, cache_year=year)

    def _read_cached(
        self,
        cache: RawCache,
        site: Site,
        year: int,
        start: dt.date,
        end: dt.date,
        variables: frozenset[str],
    ) -> SourceData | None:
        """A cache hit, or ``None`` (refetch). Permanence comes from the entry itself (D10).

        The sidecar must say which date the entry runs to (``end``): older than the current
        clamped ``end`` means the entry misses days that are published now. The entry's own
        ``retrieved_utc`` decides its age limit: permanent only when retrieved more than 90
        days after the year was fully published, else good for 24 h from retrieval.
        """
        key = location_key(site.lat, site.lon)
        side = cache.sidecar("power", key, year)
        if not side:
            return None
        try:
            entry_end = dt.date.fromisoformat(str(side["end"]))
            retrieved = dt.datetime.fromisoformat(str(side["retrieved_utc"]))
        except (KeyError, ValueError):
            return None
        if retrieved.tzinfo is None or entry_end < end:
            return None
        max_age = entry_max_age(year, retrieved, LATENCY_DAYS)
        if max_age is not None and self._now() - retrieved > max_age:
            return None
        payload = cache.get("power", key, year, None)  # hash check; age was judged above
        if payload is None:
            return None
        data = self._build(
            site,
            payload,
            end,
            variables,
            build_url(site.lat, site.lon, start, end),
            retrieved=retrieved.isoformat(timespec="seconds"),
            cache_hit=True,
        )
        if side.get("url"):
            data.meta["url"] = side["url"]
        return data

    def fetch_range(
        self, site: Site, start: dt.date, end: dt.date, variables: frozenset[str]
    ) -> SourceData:
        """Fetch an inclusive UTC date range, clamped to the published dates (never cached)."""
        self._check_variables(variables)
        for d in (start, end):
            self._check_year(d.year)
        if not variables:
            return self._empty(site, start, end, variables)
        end = min(end, self.latest_available_date())
        if end < start:
            return self._empty(site, start, end, variables)
        return self._fetch(site, start, end, variables, cache_year=None)

    def _empty(
        self, site: Site, start: dt.date, end: dt.date, variables: frozenset[str], **extra
    ) -> SourceData:
        log.warning(
            "POWER: nothing published for %s..%s (latest available %s); no cache entry made",
            start,
            end,
            self.latest_available_date(),
        )
        cols = [c for c in V.ALL_VARIABLES if c in variables]
        frame = pd.DataFrame(
            {c: pd.Series(dtype=float) for c in cols},
            index=pd.DatetimeIndex([], tz="UTC", name="interval_end"),
        )
        meta = self._meta(site, extra.get("url"), retrieved=extra.get("retrieved"))
        return SourceData(source=self.name, frame=frame, raw_obs=False, meta=meta)

    def _meta(
        self,
        site: Site,
        url: str | None,
        *,
        retrieved: str | None,
        cache_hit: bool = False,
        info: dict | None = None,
        frame: pd.DataFrame | None = None,
    ) -> dict:
        info = info or {}
        years = ""
        if frame is not None and not frame.empty:
            starts = frame.index - pd.Timedelta(hours=1)  # labels are interval ENDs
            first, last = starts.min().year, starts.max().year
            years = f"{first}" if first == last else f"{first}-{last}"
        return {
            "source": self.name,
            "url": url,  # the request URL, for the citation (DATA_LICENSING.md §8 row 4)
            "reference_url": REFERENCING_URL,
            "api_version": info.get("api_version"),
            "data_sources": info.get("sources"),
            "location_key": location_key(site.lat, site.lon),
            "requested_lat": round(site.lat, 2),
            "requested_lon": round(site.lon, 2),
            "point_elevation_m": info.get("point_elevation_m"),
            "retrieved_utc": retrieved,
            "attribution_years": years,
            "interval_label": "interval_end",
            "cache_hit": cache_hit,
        }

    def _get(self, url: str) -> bytes:
        """GET, retrying 429, 5xx and network errors; :class:`SourceUnavailable` at the end."""
        client = self._client
        owned = client is None
        if client is None:
            client = httpx.Client(timeout=httpx.Timeout(TIMEOUT_S), follow_redirects=True)
        reason = "no attempt made"
        try:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                delay = BACKOFF_S[attempt - 1] if attempt <= len(BACKOFF_S) else BACKOFF_S[-1]
                try:
                    resp = client.get(url, headers={"User-Agent": "MeteoMan"})
                except httpx.HTTPError as exc:
                    reason = f"network error {type(exc).__name__}"
                else:
                    code = resp.status_code
                    if code == 200:
                        return resp.content
                    reason = f"HTTP {code}"
                    if code != 429 and code < 500:
                        raise SourceUnavailable(f"NASA POWER request failed: {reason} ({url})")
                    retry_after = resp.headers.get("Retry-After", "")
                    if retry_after.isdigit():
                        delay = min(float(retry_after), MAX_RETRY_AFTER_S)
                    elif retry_after:
                        log.info("POWER: Retry-After %r is not seconds; using backoff", retry_after)
                log.warning("POWER attempt %d/%d failed: %s", attempt, MAX_ATTEMPTS, reason)
                if attempt < MAX_ATTEMPTS:
                    self._sleep(delay)
        finally:
            if owned:
                client.close()
        raise SourceUnavailable(
            f"NASA POWER request failed after {MAX_ATTEMPTS} attempts: {reason} ({url})"
        )

    def _fetch(
        self,
        site: Site,
        start: dt.date,
        end: dt.date,
        variables: frozenset[str],
        cache_year: int | None,
    ) -> SourceData:
        url = build_url(site.lat, site.lon, start, end)
        log.info("POWER request: %s", url)
        payload = self._get(url)
        retrieved = self._now().astimezone(dt.UTC).isoformat(timespec="seconds")
        data = self._build(site, payload, end, variables, url, retrieved=retrieved, cache_hit=False)
        if cache_year is not None and self._cache is not None and not data.frame.empty:
            self._cache.put(
                "power",
                location_key(site.lat, site.lon),
                cache_year,
                payload,
                {
                    "url": url,
                    "api_version": data.meta["api_version"],
                    "end": end.isoformat(),
                    "retrieved_utc": retrieved,
                },
            )
        return data

    def _build(
        self,
        site: Site,
        payload: bytes,
        end: dt.date,
        variables: frozenset[str],
        url: str,
        *,
        retrieved: str,
        cache_hit: bool,
    ) -> SourceData:
        frame, info = parse_json(payload)
        # keep the intervals that START on or before the clamped end date
        frame = frame[frame.index <= pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)]
        frame = frame[[c for c in V.ALL_VARIABLES if c in variables]]
        if frame.empty or not np.isfinite(frame.to_numpy(float)).any():
            log.warning("POWER: the reply holds only fill values up to %s; treated as empty", end)
            return self._empty(site, end, end, variables, url=url, retrieved=retrieved)
        meta = self._meta(
            site, url, retrieved=retrieved, cache_hit=cache_hit, info=info, frame=frame
        )
        return SourceData(source=self.name, frame=frame, raw_obs=False, meta=meta)
