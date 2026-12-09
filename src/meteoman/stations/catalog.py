"""GHCNh station catalog (PLAN §2.1, T10).

The station list and the inventory are downloaded through :class:`RawCache` (TTL 30 days).
The ~93 MB inventory is streamed and reduced once to a per-station/year summary
(observed hours and completeness = Σ min(count, hours in month) / hours in year), which is what
gets cached; later loads read only the list and that summary and make no HTTP request.

``StationInfo.country`` is the two-letter prefix of the station ID (used by T32). The catalog
never marks stations as restricted: source codes are per observation, not per station.
"""

from __future__ import annotations

import calendar
import csv
import io
import math
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import timedelta

import httpx
import numpy as np

from meteoman.core.cache import RawCache
from meteoman.core.errors import MeteoManError

BASE_URL = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc"
STATION_LIST_URL = f"{BASE_URL}/ghcnh-station-list.csv"
INVENTORY_URL = f"{BASE_URL}/ghcnh-inventory.txt"

CACHE_SOURCE = "stations"
KEY_LIST = "station-list"
KEY_SUMMARY = "summary"
#: Catalog files are not per year; the RawCache year slot is fixed.
CACHE_SLOT = 0
CACHE_TTL = timedelta(days=30)

EARTH_RADIUS_KM = 6371.0088

_LIST_COLUMNS = ("GHCN_ID", "LATITUDE", "LONGITUDE", "ELEVATION", "NAME")
_SUMMARY_HEADER = ("id", "year", "observed_h", "completeness")

Summary = dict[str, dict[int, tuple[int, float]]]


class StationCatalogError(MeteoManError):
    """The station list or inventory could not be downloaded or parsed."""


@dataclass(frozen=True)
class StationInfo:
    id: str
    name: str
    lat: float
    lon: float
    elevation_m: float | None
    state: str | None
    country: str  # first two characters of the station ID
    iso_code: str | None
    wmo_id: str | None
    icao: str | None
    por_start: int | None  # first / last year with at least one observation
    por_end: int | None


@dataclass(frozen=True)
class Nearby:
    station: StationInfo
    distance_km: float


def parse_station_list(text: str) -> list[dict]:
    """Rows of ``ghcnh-station-list.csv`` (columns by name).

    Rows whose coordinates are empty or out of range are skipped. A row that is short (a
    required column is absent) or has an empty NAME raises :class:`StationCatalogError`
    naming the row.
    """
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in _LIST_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise StationCatalogError(f"station list lacks columns {missing}")
    rows = []
    for row in reader:
        where = f"station list row {reader.line_num}"
        short = [c for c in _LIST_COLUMNS if row.get(c) is None]
        if short:
            raise StationCatalogError(f"{where}: missing field(s) {short}: {_row_text(row)}")
        if not row["NAME"].strip():
            raise StationCatalogError(f"{where}: empty NAME: {_row_text(row)}")
        try:
            lat, lon = float(row["LATITUDE"]), float(row["LONGITUDE"])
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not row["GHCN_ID"].strip():
            continue
        rows.append(row)
    return rows


def _row_text(row: dict) -> str:
    return repr(",".join(str(v) for v in row.values() if v is not None))[:80]


def hours_in_year(year: int) -> int:
    return 8784 if calendar.isleap(year) else 8760


def reduce_inventory(lines: Iterable[str]) -> Summary:
    """``{id: {year: (observed_h, completeness)}}`` from inventory lines.

    Observed hours = Σ over months of min(count, hours in that month); completeness is that
    divided by the hours in the year. Years without any observation are left out.
    """
    out: Summary = {}
    for line in lines:
        parts = line.split()
        if not parts or parts[0] == "GHCNh_ID":
            continue
        if len(parts) != 14 or not parts[1].isdigit():
            raise StationCatalogError(f"malformed inventory line: {line[:80]!r}")
        year = int(parts[1])
        try:
            counts = [int(p) for p in parts[2:]]
        except ValueError as exc:
            raise StationCatalogError(f"malformed inventory line: {line[:80]!r}") from exc
        observed = sum(
            min(max(c, 0), calendar.monthrange(year, m)[1] * 24)
            for m, c in enumerate(counts, start=1)
        )
        if observed:
            out.setdefault(parts[0], {})[year] = (observed, observed / hours_in_year(year))
    return out


def summary_to_csv(summary: Summary) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(_SUMMARY_HEADER)
    for sid in sorted(summary):
        for year in sorted(summary[sid]):
            observed, comp = summary[sid][year]
            w.writerow([sid, year, observed, f"{comp:.6f}"])
    return buf.getvalue()


def summary_from_csv(text: str) -> Summary:
    reader = csv.reader(io.StringIO(text))
    if tuple(next(reader, ())) != _SUMMARY_HEADER:
        raise StationCatalogError("station summary has an unexpected header")
    out: Summary = {}
    for fields in reader:
        try:
            sid, year, observed, comp = fields
            out.setdefault(sid, {})[int(year)] = (int(observed), float(comp))
        except ValueError as exc:
            raise StationCatalogError(
                f"station summary row {reader.line_num} is malformed: {fields!r}"
            ) from exc
    return out


def _haversine_km(lat: float, lon: float, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    p1, p2 = math.radians(lat), np.radians(lats)
    dphi = p2 - p1
    dlmb = np.radians(lons) - math.radians(lon)
    a = np.sin(dphi / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).casefold()


def _float_or_none(v: str | None) -> float | None:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


class Catalog:
    """Searchable station catalog. Build with :meth:`from_text` or :meth:`load`."""

    def __init__(self, rows: list[dict], summary: Summary) -> None:
        self._summary = summary
        self._stations: dict[str, StationInfo] = {}
        for r in rows:
            sid = r["GHCN_ID"].strip()
            years = summary.get(sid)
            elev = _float_or_none(r.get("ELEVATION"))
            self._stations[sid] = StationInfo(
                id=sid,
                name=" ".join(r["NAME"].split()),
                lat=float(r["LATITUDE"]),
                lon=float(r["LONGITUDE"]),
                elevation_m=None if elev is None or elev <= -999 else elev,
                state=(r.get("STATE") or "").strip() or None,
                country=sid[:2],
                iso_code=(r.get("ISO_CODE") or "").strip() or None,
                wmo_id=(r.get("WMO_ID") or "").strip() or None,
                icao=(r.get("ICAO") or "").strip() or None,
                por_start=min(years) if years else None,
                por_end=max(years) if years else None,
            )
        self._ids = list(self._stations)
        self._lats = np.array([s.lat for s in self._stations.values()])
        self._lons = np.array([s.lon for s in self._stations.values()])

    # ---- construction -------------------------------------------------------------------
    @classmethod
    def from_text(cls, station_list: str, inventory_lines: Iterable[str]) -> Catalog:
        return cls(parse_station_list(station_list), reduce_inventory(inventory_lines))

    @classmethod
    def load(cls, cache: RawCache, client: httpx.Client | None = None) -> Catalog:
        """Read the list and summary from ``cache`` (30-day TTL), downloading what is missing."""
        own = client is None
        client = client or httpx.Client(timeout=httpx.Timeout(60.0), follow_redirects=True)
        try:
            list_bytes = cache.get(CACHE_SOURCE, KEY_LIST, CACHE_SLOT, CACHE_TTL)
            if list_bytes is None:
                list_bytes = _download(client, STATION_LIST_URL)
                cache.put(CACHE_SOURCE, KEY_LIST, CACHE_SLOT, list_bytes, {"url": STATION_LIST_URL})
            summary_bytes = cache.get(CACHE_SOURCE, KEY_SUMMARY, CACHE_SLOT, CACHE_TTL)
            if summary_bytes is None:
                summary = reduce_inventory(_stream_lines(client, INVENTORY_URL))
                summary_bytes = summary_to_csv(summary).encode()
                cache.put(
                    CACHE_SOURCE, KEY_SUMMARY, CACHE_SLOT, summary_bytes, {"url": INVENTORY_URL}
                )
        finally:
            if own:
                client.close()
        text = list_bytes.decode("utf-8", errors="replace")
        return cls(parse_station_list(text), summary_from_csv(summary_bytes.decode()))

    # ---- queries ------------------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._stations)

    def get(self, station_id: str) -> StationInfo:
        try:
            return self._stations[station_id.strip()]
        except KeyError:
            raise KeyError(f"unknown GHCNh station {station_id!r}") from None

    def completeness(self, station_id: str, year: int) -> float:
        """Fraction of the year's hours with an observation (0.0 when none or unknown)."""
        return self._summary.get(station_id, {}).get(year, (0, 0.0))[1]

    def years(self, station_id: str) -> dict[int, float]:
        """``{year: completeness}`` for the station."""
        return {y: v[1] for y, v in sorted(self._summary.get(station_id, {}).items())}

    def search(self, q: str, limit: int = 20) -> list[StationInfo]:
        """Stations matching ``q`` by ID, WMO, ICAO, name or country.

        Ranking: exact ID, exact WMO/ICAO, name prefix, word prefix in the name, ID prefix,
        name substring, ISO code. (The two-letter country is the ID prefix, so it is covered by
        the ID-prefix rank.) Ties: longer record first, then ID.
        """
        needle = _norm(q)
        if not needle or limit <= 0:
            return []
        scored: list[tuple[int, int, str]] = []
        for sid, s in self._stations.items():
            rank = _rank(needle, s)
            if rank is not None:
                span = (s.por_end - s.por_start + 1) if s.por_start is not None else 0
                scored.append((rank, -span, sid))
        scored.sort()
        return [self._stations[sid] for _, _, sid in scored[:limit]]

    def nearby(self, lat: float, lon: float, radius_km: float, limit: int = 10) -> list[Nearby]:
        """Stations within ``radius_km`` of the point, nearest first (haversine)."""
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"lat/lon out of range: {lat}, {lon}")
        if radius_km < 0 or limit <= 0 or not self._ids:
            return []
        dist = _haversine_km(lat, lon, self._lats, self._lons)
        order = [i for i in np.argsort(dist, kind="stable") if dist[i] <= radius_km]
        return [Nearby(self._stations[self._ids[i]], float(dist[i])) for i in order[:limit]]


def _rank(needle: str, s: StationInfo) -> int | None:
    sid = s.id.casefold()
    name = _norm(s.name)
    if needle == sid:
        return 0
    if needle in (_norm(s.wmo_id), _norm(s.icao)):
        return 1
    if name.startswith(needle):
        return 2
    if any(w.startswith(needle) for w in name.split()):
        return 3
    if sid.startswith(needle):
        return 4
    if needle in name:
        return 5
    if needle == _norm(s.iso_code):
        return 6
    return None


def _check(resp: httpx.Response, url: str) -> None:
    if resp.status_code != 200:
        raise StationCatalogError(f"GET {url} returned HTTP {resp.status_code}")


def _download(client: httpx.Client, url: str) -> bytes:
    try:
        resp = client.get(url)
    except httpx.HTTPError as exc:
        raise StationCatalogError(f"GET {url} failed: {exc}") from exc
    _check(resp, url)
    return resp.content


def _stream_lines(client: httpx.Client, url: str) -> Iterator[str]:
    try:
        with client.stream("GET", url) as resp:
            _check(resp, url)
            yield from resp.iter_lines()
    except httpx.HTTPError as exc:
        raise StationCatalogError(f"GET {url} failed: {exc}") from exc
