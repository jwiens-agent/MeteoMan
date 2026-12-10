"""NOAA GHCNh station-observation adapter (PLAN §2.1, T11).

``GhcnhAdapter.fetch_year`` downloads one by-year PSV file for one station
(``.../hourly/access/by-year/{YEAR}/psv/GHCNh_{ID}_{YEAR}.psv``) through the raw cache (D8,
D10; cache key = the GHCN station ID as published) and returns **raw reports**, one row per
report, for ``preprocess.regularise`` (T14).

**Callers pick the UTC years** with ``timegrid.utc_years_needed(lst_years, tz_offset_h,
keyed_by="valid_time", margin_h=0.5)`` (D10a): a file for year Y holds valid times in Y, and
the 30 min report window of §3.2 reaches half an hour across the year boundary.

Frame (the raw-report contract of §2.1; a plain ``RangeIndex``):

* ``obs_time_utc``: tz-aware UTC ``datetime64``; rows without a parsable ``DATE`` are dropped.
* ``report_type``: ``FM15`` (METAR), ``FM16`` (SPECI), ``FM12`` (SYNOP) as ``regularise`` ranks
  them; other spellings are normalised by :func:`normalise_report_type`, other types pass through.
* one ``float64`` column per requested canonical variable, already in EPW units (D4).
* ``precip_period_h``: ``1.0`` where ``precip_mm`` has a value, else NaN. ``precip_mm`` comes
  only from the GHCNh ``precipitation`` field (nominally the hour's running total); the
  ``precipitation_N_hour`` and 5/15-minute fields are never emitted.
* ``<var>_source_code`` (string) for every variable column: that row's ``<var>_Source_Code``
  unchanged, whether or not the value survived QC. Licence filtering (T32) needs it. Drop these
  columns before calling ``regularise``, which accepts only numeric variable columns.
* ``sea_level_pressure_pa`` and ``altimeter_pa`` (with source codes) ride along whenever
  ``station_pressure_pa`` is requested: T17 reduces them to station level where the station
  reports no ``station_level_pressure``.

Units (GHCNh documentation v1.1.0, Table 1) and conversions:

====================  ==========  ==========================================================
GHCNh element         Table 1     Output
====================  ==========  ==========================================================
temperature           °C          ``dry_bulb_c`` °C
dew_point_temperature °C          ``dew_point_c`` °C
station_level_pressure hPa        ``station_pressure_pa`` Pa (x 100)
sea_level_pressure    hPa         ``sea_level_pressure_pa`` Pa (x 100)
altimeter             hPa         ``altimeter_pa`` Pa (x 100)
wind_speed            m/s         ``wind_speed_ms`` m/s
wind_direction        degrees     ``wind_dir_deg`` (999 = variable -> NaN; calm -> 0)
precipitation         mm          ``precip_mm`` mm
visibility            km          ``visibility_km`` km
ceiling_height        m           ``ceiling_height_m`` m (22000 = unlimited, kept)
snow_depth            mm          ``snow_depth_cm`` cm (/ 10)
sky_cover_*           codes       ``total_sky_cover_tenths`` / ``opaque_sky_cover_tenths``
====================  ==========  ==========================================================

Sky cover: oktas -> tenths (x 1.25, so 8 oktas = 10); code 9 (obscured) = 10 tenths; the
partial-obscuration and thin/dark codes (>= 10) carry no usable amount and are ignored. The
total is the maximum over ``sky_cover_layer_1..4`` and ``sky_cover_summation_1..4`` (the
U.S. METARs of source 343/344 write their layers to the summation fields); only when none of
those has a value does ``sky_condition`` (first field = total coverage) supply it. Opaque
cover equals total cover (§2.1).

QC (§2.1, Table 3): a value whose ``_Quality_Code`` marks it erroneous or suspect is set to NaN
and counted per variable in ``meta["qc_failed"]``. The codes are source specific; see
:func:`quality_failed`.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
import re
import time
from collections.abc import Callable

import httpx
import numpy as np
import pandas as pd

from meteoman.core import variables as V
from meteoman.core.cache import RawCache, entry_retrieved
from meteoman.core.errors import SourceUnavailable
from meteoman.core.model import Site
from meteoman.sources.base import SourceData, SourceKind

log = logging.getLogger(__name__)

BASE_URL = (
    "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-year"
)
DOI = "10.25921/jp3d-3v19"
CACHE_SOURCE = "ghcnh"
FIRST_YEAR = 1900  # the archive starts in 1781; stations rarely reach back before 1900

OBS_TIME = "obs_time_utc"
REPORT_TYPE = "report_type"
PRECIP_PERIOD = "precip_period_h"
SEA_LEVEL_PRESSURE = "sea_level_pressure_pa"
ALTIMETER = "altimeter_pa"
SOURCE_CODE_SUFFIX = "_source_code"
ACCUMULATIONS_KEY = "precip_accumulations_dropped"  # key in parse_psv's counts dict

#: Canonical variables this adapter provides.
PROVIDED: frozenset[str] = frozenset(
    {
        V.DRY_BULB,
        V.DEW_POINT,
        V.PRESSURE,
        V.WIND_SPEED,
        V.WIND_DIR,
        V.TOTAL_SKY,
        V.OPAQUE_SKY,
        V.PRECIP,
        V.VISIBILITY,
        V.CEILING,
        V.SNOW_DEPTH,
    }
)

# canonical column -> (GHCNh element, multiplier). hPa -> Pa is x100, mm -> cm is x0.1.
_SIMPLE: dict[str, tuple[str, float]] = {
    V.DRY_BULB: ("temperature", 1.0),
    V.DEW_POINT: ("dew_point_temperature", 1.0),
    V.PRESSURE: ("station_level_pressure", 100.0),
    SEA_LEVEL_PRESSURE: ("sea_level_pressure", 100.0),
    ALTIMETER: ("altimeter", 100.0),
    V.WIND_SPEED: ("wind_speed", 1.0),
    V.PRECIP: ("precipitation", 1.0),
    V.VISIBILITY: ("visibility", 1.0),
    V.CEILING: ("ceiling_height", 1.0),
    V.SNOW_DEPTH: ("snow_depth", 0.1),
}
_WIND_DIR = "wind_direction"
_SKY_LAYERS = [f"sky_cover_layer_{i}" for i in range(1, 5)]
_SKY_SUMMATIONS = [f"sky_cover_summation_{i}" for i in range(1, 5)]
_SKY_CONDITION = "sky_condition"
_SKY_ELEMENTS = [*_SKY_LAYERS, *_SKY_SUMMATIONS, _SKY_CONDITION]

#: Output order of the variable columns.
_ORDER = [
    V.DRY_BULB,
    V.DEW_POINT,
    V.PRESSURE,
    SEA_LEVEL_PRESSURE,
    ALTIMETER,
    V.WIND_SPEED,
    V.WIND_DIR,
    V.TOTAL_SKY,
    V.OPAQUE_SKY,
    V.PRECIP,
    V.VISIBILITY,
    V.CEILING,
    V.SNOW_DEPTH,
]
ATTEMPTS = 3
BACKOFF_S = 2.0  # waits 2 s, then 4 s between the 3 attempts
_MISSING_VALUE = -9999.0  # GHCNh's documented missing marker (e.g. precipitation)


class GhcnhError(SourceUnavailable):
    """The GHCNh download failed (not a 404, which is an empty year)."""


class GhcnhFormatError(SourceUnavailable, ValueError):
    """The PSV file lacks the ``DATE`` column or is unreadable."""


def psv_url(station_id: str, year: int) -> str:
    return f"{BASE_URL}/{year}/psv/GHCNh_{station_id}_{year}.psv"


def location_key(station_id: str) -> str:
    """Cache key: the GHCN station ID as published (e.g. ``USW00094846``, §2.1)."""
    return station_id


def source_code_column(var: str) -> str:
    return f"{var}{SOURCE_CODE_SUFFIX}"


def output_columns(variables: frozenset[str] | set[str]) -> list[str]:
    """Value columns for ``variables`` (sea-level pressure and altimeter ride along with pressure).

    ``precip_period_h`` is not included; ``frame_schema`` and ``parse_psv`` add it after the
    value columns when precipitation is wanted.
    """
    return [c for c in _ORDER if c in variables or _extra_wanted(c, variables)]


def _extra_wanted(col: str, variables: frozenset[str] | set[str]) -> bool:
    return col in (SEA_LEVEL_PRESSURE, ALTIMETER) and V.PRESSURE in variables


def frame_schema(variables: frozenset[str] | set[str]) -> dict[str, str]:
    """Column -> dtype of the frame for ``variables`` (the same for empty and full years)."""
    cols = output_columns(variables)
    schema: dict[str, str] = {OBS_TIME: "datetime64[ns, UTC]", REPORT_TYPE: "str"}
    for c in cols:
        schema[c] = "float64"
    if V.PRECIP in variables:
        schema[PRECIP_PERIOD] = "float64"
    for c in cols:
        schema[source_code_column(c)] = "str"
    return schema


def empty_frame(variables: frozenset[str] | set[str]) -> pd.DataFrame:
    schema = frame_schema(variables)
    return pd.DataFrame({c: pd.Series(dtype=t) for c, t in schema.items()})


# --- report types -------------------------------------------------------------------------

_ALIASES = {"METAR": "FM15", "SPECI": "FM16", "SYNOP": "FM12"}
_FM = re.compile(r"FM-?(\d{2})(?:[-:].*)?\Z")


def normalise_report_type(raw: str) -> str:
    """``FM-15``, ``FM15-METAR-...``, ``FM12:FM12-SYNOP-...``, ``METAR`` -> ``FM15``/``FM12``;
    others upper-cased."""
    s = (raw or "").strip().upper()
    if s in _ALIASES:
        return _ALIASES[s]
    m = _FM.match(s)
    return f"FM{m.group(1)}" if m else s


# --- quality codes (Table 3) --------------------------------------------------------------

_SRC_220 = frozenset({"220", "221", "222", "223", "347", "348"})  # 0-5 scale, 5 = removed
_BAD_220 = frozenset({"2", "3", "5"})
_ACCUM_CODE_220 = "4"  # Table 2: end of an accumulated (multi-hour) period
_SRC_345 = "345"
_BAD_345 = frozenset({"1", "3"})
_SRC_382 = "382"  # C-HPD precipitation letters; "A" (multi-hour accumulation) is counted apart
_BAD_382 = frozenset("XNYKGOZMDQR")
_BAD_LEGACY = frozenset({"2", "3", "6", "7"})  # suspect / erroneous (NCEI variants)


def quality_failed(quality: pd.Series, source: pd.Series) -> pd.Series:
    """True where the ``_Quality_Code`` marks the value erroneous or suspect (Table 3).

    The code depends on the source: legacy NCEI sources (313, 314, 315, 322, 335, 343, 344,
    346 and the merged ones) fail on 2, 3, 6, 7 (``A`` = suspect but accepted, ``U``/``P``/``I``/
    ``M``/``R`` = edited, all kept); sources 220-223, 347, 348 fail on 2, 3, 5 (5 = removed);
    345 on 1, 3; 382 on the C-HPD failure letters. The lower-case letters of the GHCNh checks
    (spike, outlier, ...) fail for every source except 382. Only the first ``;``-separated
    field is read (multi-field elements such as ``sky_condition``).
    """
    q = quality.fillna("").str.split(";").str[0].str.strip()
    s = source.fillna("").str.strip()
    lower = q.str.fullmatch(r"[a-z]").fillna(False).astype(bool)
    is_220, is_345, is_382 = s.isin(_SRC_220), s == _SRC_345, s == _SRC_382
    bad = np.where(
        is_382,
        q.isin(_BAD_382),
        np.where(
            is_220,
            q.isin(_BAD_220) | lower,
            np.where(is_345, q.isin(_BAD_345) | lower, q.isin(_BAD_LEGACY) | lower),
        ),
    )
    return pd.Series(bad, index=quality.index, dtype=bool)


# --- parsing ------------------------------------------------------------------------------


def _column(df: pd.DataFrame, name: str) -> pd.Series:
    """The named column as stripped strings, or empty strings when the file lacks it."""
    if name in df.columns:
        return df[name].fillna("").str.strip()
    return pd.Series("", index=df.index, dtype="str")


def _numeric(text: pd.Series) -> pd.Series:
    x = pd.to_numeric(text, errors="coerce").astype("float64")
    return x.mask(x <= _MISSING_VALUE)


def _okta_tenths(code: int) -> float:
    if 0 <= code <= 8:
        return code * 1.25
    if code == 9:  # sky obscured / vertical visibility
        return 10.0
    return float("nan")


_COLON_CODE = re.compile(r":(\d{1,2})")
_PLAIN_CODE = re.compile(r"(\d{1,2})")


def _sky_tenths(text: pd.Series, element: str) -> pd.Series:
    """Parse ``FEW:02`` (layer), ``BKN:07;07`` (summation; okta code 2 wins over code 1) or
    ``02;;`` (sky_condition)."""
    if element == _SKY_CONDITION:
        code = text.str.split(";").str[0].str.extract(_PLAIN_CODE.pattern, expand=False)
    else:
        code = text.str.split(";").str[0].str.extract(_COLON_CODE.pattern, expand=False)
        if element in _SKY_SUMMATIONS:  # okta code 2 (after ``;``) wins over code 1
            second = (
                text.str.split(";")
                .str[1]
                .astype(object)  # an all-NaN split is float64; fillna("") on that warns
                .fillna("")
                .astype(str)
                .str.extract(_PLAIN_CODE.pattern, expand=False)
            )
            code = second.fillna(code)
    return pd.to_numeric(code, errors="coerce").map(_okta_tenths).astype("float64")


def _read_psv(payload: bytes, wanted: set[str]) -> pd.DataFrame:
    try:
        df = pd.read_csv(
            io.BytesIO(payload),
            sep="|",
            dtype=str,
            keep_default_na=False,
            usecols=lambda c: c.strip() in wanted,
        )
    except (pd.errors.ParserError, UnicodeDecodeError, ValueError) as exc:
        raise GhcnhFormatError(f"unreadable GHCNh PSV: {exc}") from exc
    df.columns = [c.strip() for c in df.columns]
    if "DATE" not in df.columns:
        raise GhcnhFormatError("GHCNh PSV has no DATE column")
    return df


def _wanted_columns(variables: frozenset[str] | set[str]) -> tuple[set[str], list[str]]:
    """PSV columns to read, and the elements (for the report-type fallback chain)."""
    elements: list[str] = []
    for col in output_columns(variables):
        if col in _SIMPLE:
            elements.append(_SIMPLE[col][0])
        elif col == V.WIND_DIR:
            elements.append(_WIND_DIR)
        elif col in (V.TOTAL_SKY, V.OPAQUE_SKY):
            elements.extend(e for e in _SKY_ELEMENTS if e not in elements)
    elements = list(dict.fromkeys(elements))
    cols = {"DATE"}
    for e in elements:
        cols.update(
            {
                e,
                f"{e}_Quality_Code",
                f"{e}_Report_Type",
                f"{e}_Source_Code",
            }
        )
    if V.PRECIP in variables:
        cols.add("precipitation_Measurement_Code")
    if V.WIND_DIR in variables:
        cols.update({"wind_speed", "wind_speed_Quality_Code", "wind_speed_Source_Code"})
    return cols, elements


def parse_psv(
    payload: bytes, variables: frozenset[str] | set[str] = PROVIDED
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Parse a GHCNh by-year PSV into raw reports; returns ``(frame, qc_failed_counts)``.

    Columns are found by header name, never by position; a column absent from the file gives
    NaN for that variable (and an empty source code), not an exception.
    """
    variables = set(variables)
    wanted, elements = _wanted_columns(variables)
    df = _read_psv(payload, wanted)

    times = pd.to_datetime(
        _column(df, "DATE"), format="%Y-%m-%dT%H:%M:%S", utc=True, errors="coerce"
    )
    keep = times.notna().to_numpy()
    df = df[keep].reset_index(drop=True)
    times = times[keep].reset_index(drop=True).astype("datetime64[ns, UTC]")

    rtype = pd.Series("", index=df.index, dtype="str")
    for e in elements:
        rt = _column(df, f"{e}_Report_Type")
        rtype = rtype.where(rtype != "", rt)
    out: dict[str, pd.Series] = {
        OBS_TIME: times,
        REPORT_TYPE: rtype.map(normalise_report_type).astype("str"),
    }
    qc_failed: dict[str, int] = {}
    values: dict[str, pd.Series] = {}
    codes: dict[str, pd.Series] = {}

    def clean(element: str, scale: float = 1.0) -> tuple[pd.Series, pd.Series, pd.Series, int]:
        src = _column(df, f"{element}_Source_Code")
        raw = _numeric(_column(df, element))
        bad = quality_failed(_column(df, f"{element}_Quality_Code"), src) & raw.notna()
        return raw.mask(bad) * scale, src, bad, int(bad.sum())

    for col in output_columns(variables):
        if col in _SIMPLE:
            element, scale = _SIMPLE[col]
            val, src, _, n = clean(element, scale)
            values[col], codes[col] = val, src
            qc_failed[col] = n
    if V.PRECIP in variables:
        accum = _accumulations(df)
        qc_failed[ACCUMULATIONS_KEY] = int((accum & values[V.PRECIP].notna()).sum())
        values[V.PRECIP] = values[V.PRECIP].mask(accum)
    if V.WIND_DIR in variables:
        d, d_src, _, n = clean(_WIND_DIR)
        d = d.where((d >= 0) & (d <= 360))  # 999 = variable direction
        speed, speed_src = values.get(V.WIND_SPEED), codes.get(V.WIND_SPEED)
        if speed is None or speed_src is None:
            speed, speed_src = clean("wind_speed")[:2]
        calm = d.isna() & (speed == 0)
        d = d.mask(calm, 0.0)  # calm: direction 0 (§1), sourced from the wind speed
        d_src = d_src.where(~calm, speed_src)
        values[V.WIND_DIR], codes[V.WIND_DIR] = d, d_src
        qc_failed[V.WIND_DIR] = n
    if V.TOTAL_SKY in variables or V.OPAQUE_SKY in variables:
        total, total_src, n = _sky_total(df)
        for col in (V.TOTAL_SKY, V.OPAQUE_SKY):
            if col in variables:
                values[col], codes[col] = total, total_src
                qc_failed[col] = n

    cols = output_columns(variables)
    for col in cols:
        out[col] = values[col].astype("float64")
    if V.PRECIP in variables:
        out[PRECIP_PERIOD] = pd.Series(
            np.where(values[V.PRECIP].notna(), 1.0, np.nan), index=df.index, dtype="float64"
        )
    for col in cols:
        out[source_code_column(col)] = codes[col].astype("str")
    return pd.DataFrame(out), qc_failed


def _accumulations(df: pd.DataFrame) -> pd.Series:
    """True where the precipitation value spans more than one hour (§3.2 rule 4, Table 2).

    Sources 220-223, 347, 348: Measurement_Code ``4`` ends an accumulated period. Source 382:
    the Measurement_Code is the hour count, so anything but ``1`` is an accumulation, as is
    quality code ``A``. Such values cannot be placed in one hour, so they are dropped.
    """
    src = _column(df, "precipitation_Source_Code")
    mcode = _column(df, "precipitation_Measurement_Code")
    qual = _column(df, "precipitation_Quality_Code").str.split(";").str[0].str.strip()
    hours = pd.to_numeric(mcode, errors="coerce")
    old = src.isin(_SRC_220) & (mcode == _ACCUM_CODE_220)
    chpd = (src == _SRC_382) & (((hours.notna()) & (hours != 1)) | (qual == "A"))
    return (old | chpd).astype(bool)


def _sky_total(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, int]:
    """Total sky cover in tenths = max over layers, summations and ``sky_condition``; the source
    code of the winning element; the QC count."""
    failed = 0
    tenths_cols: list[np.ndarray] = []
    src_cols: list[np.ndarray] = []

    def element(name: str) -> tuple[np.ndarray, np.ndarray]:
        nonlocal failed
        tenths = _sky_tenths(_column(df, name), name)
        src = _column(df, f"{name}_Source_Code")
        bad = quality_failed(_column(df, f"{name}_Quality_Code"), src) & tenths.notna()
        failed += int(bad.sum())
        return tenths.mask(bad).to_numpy(dtype=float), src.to_numpy(dtype=object)

    for name in _SKY_ELEMENTS:
        t, src = element(name)
        tenths_cols.append(t)
        src_cols.append(src)
    mat = np.column_stack(tenths_cols)
    srcs = np.column_stack(src_cols)
    rows = np.arange(len(df))
    best = np.where(np.isnan(mat), -np.inf, mat).argmax(axis=1)  # first element wins ties
    total = np.where(np.isnan(mat).all(axis=1), np.nan, mat[rows, best])
    winner = srcs[rows, best]
    # without any value, carry the first non-empty source code of the row
    first = np.array([next((c for c in row if c), "") for row in srcs.tolist()], dtype=object)
    code = np.where(np.isnan(total), first, winner)
    return (
        pd.Series(total, index=df.index, dtype="float64"),
        pd.Series(code, index=df.index, dtype="str"),
        failed,
    )


# --- the adapter --------------------------------------------------------------------------


class GhcnhAdapter:
    """GHCNh station observations (PLAN §2.1). Callers pick years with ``keyed_by="valid_time"``,
    ``margin_h=0.5`` (D10a)."""

    name = "ghcnh"
    kind = SourceKind.STATION
    licence = "NOAA NCEI public data; per-observation source codes (see DATA_LICENSING.md)"
    attribution = (
        "Menne, M.J. et al. (2023): Global Historical Climatology Network hourly (GHCNh). "
        f"NOAA National Centers for Environmental Information. doi:{DOI}"
    )
    citation = attribution
    variables = PROVIDED

    def __init__(
        self,
        client: httpx.Client | None = None,
        cache: RawCache | None = None,
        now: Callable[[], dt.datetime] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._sleep = sleep
        self._client = client
        self._cache = cache
        self._now: Callable[[], dt.datetime] = now or (lambda: dt.datetime.now(dt.UTC))

    def available_years(self, site: Site) -> range | None:
        """Calendar years that may hold a file; ``None`` without a station ID."""
        if not site.station_id:
            return None
        return range(FIRST_YEAR, self._now().astimezone(dt.UTC).year + 1)

    def fetch_year(self, site: Site, year: int, variables: frozenset[str]) -> SourceData:
        """One UTC year of raw reports for ``site.station_id``, via the raw cache (D10).

        A 404 (no file for that station and year) gives an empty frame of the same typed
        schema, a warning in the log and ``meta["warnings"]``; it is not cached.
        """
        if not site.station_id:
            raise ValueError("GHCNh needs site.station_id (the GHCN station ID)")
        unknown = set(variables) - PROVIDED
        if unknown:
            raise ValueError(f"GHCNh does not provide {sorted(unknown)}")
        station = site.station_id
        url = psv_url(station, year)
        key = location_key(station)
        cache = self._cache
        parsed: tuple[pd.DataFrame, dict[str, int]] | None = None
        retrieved: str | None = None
        cache_hit = False
        if cache is not None:
            cached = None
            side = cache.sidecar(CACHE_SOURCE, key, year)
            if entry_retrieved(side, self._now(), year, 0) is not None:  # D10, from the entry
                cached = cache.get(CACHE_SOURCE, key, year, None)
            if cached is not None and side and side.get("retrieved_utc"):
                try:
                    parsed = parse_psv(cached, variables)
                except GhcnhFormatError:
                    log.warning(
                        "GHCNh: unreadable cache entry for %s %s; refetching", station, year
                    )
                else:
                    retrieved, cache_hit = str(side["retrieved_utc"]), True
        warnings: list[str] = []
        if parsed is None:
            payload = self._download(url)
            if payload is None:
                msg = f"GHCNh: no file for {station} in {year} (HTTP 404): {url}"
                log.warning(msg)
                warnings.append(msg)
                return self._data(
                    site, empty_frame(variables), variables, url, None, False, {}, warnings, 0
                )
            parsed = parse_psv(payload, variables)  # raises GhcnhFormatError; nothing cached
            retrieved = self._now().astimezone(dt.UTC).isoformat(timespec="seconds")
            if cache is not None:
                cache.put(
                    CACHE_SOURCE,
                    key,
                    year,
                    payload,
                    {"url": url, "retrieved_utc": retrieved, "station_id": station},
                )
        frame, counts = parsed
        counts = dict(counts)
        dropped = counts.pop(ACCUMULATIONS_KEY, 0)
        return self._data(
            site, frame, variables, url, retrieved, cache_hit, counts, warnings, len(frame), dropped
        )

    def _download(self, url: str) -> bytes | None:
        """GET with 3 attempts (backoff on transport errors, 429, 5xx); 404 -> ``None``."""
        owned = self._client is None
        client = self._client or httpx.Client(timeout=httpx.Timeout(120.0), follow_redirects=True)
        try:
            last = ""
            for attempt in range(ATTEMPTS):
                if attempt:
                    self._sleep(BACKOFF_S * 2 ** (attempt - 1))
                try:
                    resp = client.get(url)
                except httpx.HTTPError as exc:
                    last = f"GET {url} failed: {exc}"
                    continue
                if resp.status_code == 404:
                    return None
                if resp.status_code == 200:
                    return resp.content
                last = f"GET {url} returned HTTP {resp.status_code}"
                if resp.status_code != 429 and resp.status_code < 500:
                    raise GhcnhError(last)
            raise GhcnhError(f"{last} (after {ATTEMPTS} attempts)")
        finally:
            if owned:
                client.close()

    def _data(
        self,
        site: Site,
        frame: pd.DataFrame,
        variables: frozenset[str],
        url: str,
        retrieved: str | None,
        cache_hit: bool,
        qc_failed: dict[str, int],
        warnings: list[str],
        n_reports: int,
        accumulations_dropped: int = 0,
    ) -> SourceData:
        meta = {
            "source": self.name,
            "station_id": site.station_id,
            "url": url,
            "doi": DOI,
            "location_key": location_key(site.station_id or ""),
            "retrieved_utc": retrieved,
            "cache_hit": cache_hit,
            "reports": n_reports,
            "qc_failed": dict(qc_failed),
            "precip_accumulations_dropped": accumulations_dropped,
            "warnings": warnings,
        }
        return SourceData(source=self.name, frame=frame, raw_obs=True, meta=meta)
