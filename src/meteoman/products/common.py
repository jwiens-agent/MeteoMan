"""Pieces shared by the product runners: AMY (T20), TMY (T22) and DDY (T24).

* request parsing: site, effective mode, processing options (``JobRequest`` as a JSON dict);
* EPW header assembly: LOCATION from the :class:`Site`, COMMENTS 1 (sources and attribution),
  COMMENTS 2 (processing summary), ground temperatures;
* output naming ``MeteoMan_<PRODUCT>_<siteid>_<...>.<ext>``;
* the :class:`~meteoman.report.model.Report` of a history-based product;
* the zip bundle holding the files plus ``report.json`` and ``report.md``.

Nothing here touches the network except through the registry passed in.
"""

from __future__ import annotations

import hashlib
import platform
import re
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from meteoman import __version__
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.epw.model import GroundTemperatureLayer
from meteoman.pipeline.history import History, ProcessingOptions, SourceUse
from meteoman.preprocess.ground import ground_temperature_layers, monthly_mean_dry_bulb
from meteoman.report import model as rm
from meteoman.report.attribution import SOURCES
from meteoman.report.build import source_info
from meteoman.report.codes import SYNTHETIC_CODE, SYNTHETIC_MARKER
from meteoman.report.markdown import render_markdown
from meteoman.report.model import Report, render_json
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import load_restrictions
from meteoman.timegrid import epw_fields

__all__ = [
    "ENERGYPLUS_TARGET",
    "ProductResult",
    "RequestError",
    "build_report",
    "comments",
    "effective_mode",
    "epw_name",
    "fill_stats",
    "ground_layers",
    "month_keys",
    "output_file",
    "processing_options",
    "product_name",
    "qc_stats",
    "resolve_site",
    "scoped_warnings",
    "select_rows",
    "site_id",
    "software_versions",
    "source_infos",
    "source_key",
    "whole_number",
    "iso_date",
    "write_bundle",
    "write_report_files",
]

ENERGYPLUS_TARGET = "26.2"
REPORT_JSON = "report.json"
REPORT_MD = "report.md"
Mode = Literal["station", "reanalysis"]


class RequestError(ValueError):
    """The job request cannot be run (bad or missing field); the message says which."""


@dataclass
class ProductResult:
    """What a product run produced. Every path is inside the output directory.

    ``files`` lists the data files (EPWs, DDYs); ``report_json`` and ``report_md`` are the
    report; ``bundle`` is the zip (data files plus both report files) and is ``None`` when the
    product made a single data file.
    """

    files: list[Path]
    report: Report
    report_json: Path
    report_md: Path
    bundle: Path | None = None
    warnings: list[dict[str, str]] = field(default_factory=list)

    @property
    def deliverables(self) -> list[Path]:
        """Everything a user can download, bundle last."""
        out = [*self.files, self.report_json, self.report_md]
        if self.bundle is not None:
            out.append(self.bundle)
        return out


# --- request ---------------------------------------------------------------------------------


def _num(loc: Mapping[str, Any], key: str) -> float | None:
    val = loc.get(key)
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, int | float) or not np.isfinite(val):
        raise RequestError(f"location.{key} must be a finite number, got {val!r}")
    return float(val)


def effective_mode(request: Mapping[str, Any]) -> Mode:
    """The mode after defaulting: ``station`` for a station location, else ``reanalysis``.

    A ``station`` mode needs a station: asking for it with a free lat/lon is an error.
    """
    loc = request.get("location") or {}
    mode = request.get("mode")
    if mode is None:
        return "station" if loc.get("station_id") else "reanalysis"
    if mode not in ("station", "reanalysis"):
        raise RequestError(f"mode must be 'station' or 'reanalysis', got {mode!r}")
    if mode == "station" and not loc.get("station_id"):
        raise RequestError("station mode needs location.station_id")
    return mode  # type: ignore[return-value]


def _is_number(val: object) -> bool:
    return not isinstance(val, bool) and isinstance(val, int | float) and bool(np.isfinite(val))


def whole_number(val: object, what: str) -> int:
    """``val`` as an int: an int, or a float with no fractional part. Anything else (a string,
    a bool, 2.9, NaN) raises :class:`RequestError` naming ``what``."""
    if not _is_number(val) or val != int(val):  # type: ignore[call-overload]
        raise RequestError(f"{what} must be a whole number, got {val!r}")
    return int(val)  # type: ignore[call-overload]


_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def iso_date(val: object, what: str) -> date:
    """A ``YYYY-MM-DD`` string as a date; other types and other formats raise ``RequestError``."""
    if not isinstance(val, str) or not _ISO_DATE.fullmatch(val):
        raise RequestError(f"{what} must be a date string YYYY-MM-DD, got {val!r}")
    try:
        return date.fromisoformat(val)
    except ValueError:
        raise RequestError(f"{what} is not a valid date: {val!r}") from None


def processing_options(request: Mapping[str, Any]) -> ProcessingOptions:
    """:class:`ProcessingOptions` from ``request['options']`` (unknown keys are ignored).

    A wrong type (a string, a bool, a non-integral ``short_gap_hours``) raises
    :class:`RequestError`.
    """
    opts = request.get("options") or {}
    if not isinstance(opts, Mapping):
        raise RequestError(f"request.options must be an object, got {opts!r}")
    kwargs: dict[str, Any] = {}
    if opts.get("short_gap_hours") is not None:
        kwargs["short_gap_hours"] = whole_number(opts["short_gap_hours"], "options.short_gap_hours")
    if opts.get("max_fill_share") is not None:
        share = opts["max_fill_share"]
        if not _is_number(share):
            raise RequestError(f"options.max_fill_share must be a number, got {share!r}")
        kwargs["max_fill_share"] = float(share)
    try:
        return ProcessingOptions(**kwargs)
    except ValueError as exc:
        raise RequestError(str(exc)) from None


def resolve_site(
    request: Mapping[str, Any],
    registry: SourceRegistry,
    years: Sequence[int] | None = None,
) -> tuple[Site, bool]:
    """The :class:`Site` of the request, and whether its time zone came from coordinates.

    ``location`` is ``{station_id}`` (looked up in the registry's catalog) or ``{lat, lon,
    elevation_m?, tz_offset_h?, name?}``. A missing offset is taken from the coordinates
    (``timezonefinder``); a missing elevation in a coordinate request is estimated from the
    reanalysis (D22) for the first of the requested ``years`` that it has, falling back to 0 m
    when the source gives no estimate. Without ``years`` the latest complete year is used.
    """
    from meteoman.stations.timezone import standard_offset_h

    loc = request.get("location")
    if not isinstance(loc, Mapping):
        raise RequestError("request.location is missing")
    tz = _num(loc, "tz_offset_h")
    station_id = loc.get("station_id")
    if station_id:
        if registry.catalog is None:
            raise RequestError("this registry has no station catalog")
        try:
            info = registry.catalog().get(str(station_id))
        except KeyError as exc:
            raise RequestError(str(exc.args[0])) from None
        derived = tz is None
        if tz is None:
            tz = standard_offset_h(info.lat, info.lon)
        elevation = info.elevation_m if info.elevation_m is not None else _num(loc, "elevation_m")
        site = Site(
            lat=info.lat,
            lon=info.lon,
            elevation_m=float(elevation if elevation is not None else 0.0),
            tz_offset_h=tz,
            name=str(loc.get("name") or info.name),
            country=info.iso_code or info.country,
            station_id=info.id,
            wmo_id=info.wmo_id,
        )
        return site, derived

    lat, lon = _num(loc, "lat"), _num(loc, "lon")
    if lat is None or lon is None:
        raise RequestError("location needs station_id, or lat and lon")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise RequestError(f"lat/lon out of range: {lat}, {lon}")
    derived = tz is None
    if tz is None:
        tz = standard_offset_h(lat, lon)
    elevation = _num(loc, "elevation_m")
    site = Site(
        lat=lat,
        lon=lon,
        elevation_m=0.0 if elevation is None else elevation,
        tz_offset_h=tz,
        name=str(loc.get("name") or f"{lat:.4f}, {lon:.4f}"),
    )
    if elevation is None:
        site = replace(site, elevation_m=_estimate_elevation(site, registry, years))
    return site, derived


def _estimate_elevation(
    site: Site, registry: SourceRegistry, years: Sequence[int] | None = None
) -> float:
    """ERA5 elevation estimate (D22) from one cached year; 0 m when the source gives none.

    The year is the first requested one that the reanalysis has, so the history finds it in the
    cache; with no ``years`` it is the latest complete year.
    """
    reanalysis = registry.reanalysis
    avail = reanalysis.available_years(site)
    if avail is None or len(avail) == 0:
        return 0.0
    registry.require_reanalysis()
    if years is None:
        year = avail[-1] - 1 if len(avail) > 1 else avail[-1]
    else:
        usable = [int(y) for y in years if int(y) in avail]
        if not usable:
            return 0.0
        year = usable[0]
    data = reanalysis.fetch_year(site, year, frozenset({v.PRESSURE, v.DRY_BULB}))
    est = data.meta.get("elevation_estimate_m")
    return float(est) if est is not None else 0.0


# --- naming ----------------------------------------------------------------------------------


def site_id(site: Site) -> str:
    """File-name-safe id: the station id, else ``N41.98_W087.91`` style coordinates."""
    if site.station_id:
        return re.sub(r"[^A-Za-z0-9]+", "-", site.station_id).strip("-") or "site"
    ns = "N" if site.lat >= 0 else "S"
    ew = "E" if site.lon >= 0 else "W"
    return f"{ns}{abs(site.lat):05.2f}_{ew}{abs(site.lon):06.2f}"


def product_name(
    site: Site, product: str, label: object, ext: str = "epw", suffix: str = ""
) -> str:
    """``MeteoMan_<PRODUCT>_<siteid>_<label><suffix>.<ext>``, the one naming rule of all products.

    ``label`` is the year or year range, ``suffix`` an optional tail such as ``_design_stats``.
    """
    return f"MeteoMan_{product}_{site_id(site)}_{label}{suffix}.{ext}"


def epw_name(site: Site, year: int | str, product: str = "AMY") -> str:
    """``MeteoMan_AMY_<siteid>_<year>.epw`` (TMY: pass ``product='TMY'`` and a year label)."""
    return product_name(site, product, year)


# --- sources and comments --------------------------------------------------------------------


def source_key(name: str) -> str:
    """Attribution key of an adapter name; test fakes (``fake-era5``) use their real twin's text."""
    return name.removeprefix("fake-")


def _used(stats_sources: Sequence[SourceUse]) -> list[SourceUse]:
    return [u for u in stats_sources if u.years]


def _merge_uses(uses: Sequence[SourceUse]) -> dict[str, list[SourceUse]]:
    by_key: dict[str, list[SourceUse]] = {}
    for u in _used(uses):
        by_key.setdefault(source_key(u.name), []).append(u)
    return by_key


def synthetic_source_info(key: str, years: list[int]) -> rm.SourceInfo:
    """Source entry of demo data standing in for ``key``: marker text, no real provider named."""
    return rm.SourceInfo(
        key=key,  # type: ignore[arg-type]
        name=f"Synthetic demo data (stands in for the {key} source)",
        licence="Synthetic data generated by MeteoMan; no provider licence applies",
        attribution=f"{SYNTHETIC_MARKER}. Generated by MeteoMan; not from any weather service.",
        citation="",
        url="",
        retrieved_utc=None,
        years=years,
    )


def source_infos(
    history: History,
    years: Sequence[int],
    *,
    tz_from_coordinates: bool,
    synthetic: bool = False,
) -> list[rm.SourceInfo]:
    """Report ``sources`` of a history: one entry per source that delivered data.

    ``synthetic`` (demo mode, ``Settings.fake_sources``): the data are generated by MeteoMan, so
    no entry names or credits NOAA, NASA or Copernicus; each says it is synthetic.
    """
    out: list[rm.SourceInfo] = []
    for key, uses in _merge_uses(history.stats.sources).items():
        if synthetic:
            out.append(synthetic_source_info(key, sorted({y for u in uses for y in u.years})))
            continue
        metas = [m for u in uses for m in u.meta]
        retrieved = max((m["retrieved_utc"] for m in metas if m.get("retrieved_utc")), default=None)
        if key not in SOURCES:
            raise ValueError(f"no attribution text for source {key!r}")
        utc_years = sorted({y for u in uses for y in u.years})
        kwargs: dict[str, Any] = {}
        if key == "ghcnh" and history.site.station_id:
            kwargs["subset"] = f"Station {history.site.station_id}"
        if key == "ghcnh" and history.stats.licence_non_us and not history.stats.licence_switched:
            kwargs["cc_by_providers"] = [
                (p.code, p.name) for p in load_restrictions().cc_by_providers
            ]
        if key == "power":
            versions = [m.get("api_version") for m in metas if m.get("api_version")]
            if versions:
                kwargs["version"] = str(versions[-1])
        # ERA5 text names the years of the data used: the requested years (LST)
        text_years = sorted(set(years)) if key == "era5" else utc_years
        info = source_info(key, years=text_years, retrieved_utc=retrieved, **kwargs)
        info.years = utc_years
        out.append(info)
    if tz_from_coordinates:
        out.append(source_info("timezonefinder"))
    return out


def _fill_totals(hourly: HourlyData) -> tuple[int, int]:
    f = hourly.flags
    return int((f == Flag.INTERPOLATED).to_numpy().sum()), int(
        (f == Flag.FILLED_REANALYSIS).to_numpy().sum()
    )


def comments(
    site: Site,
    product: str,
    mode: str,
    period: str,
    sources: Sequence[rm.SourceInfo],
    hourly: HourlyData,
    warning_codes: Sequence[str],
    *,
    synthetic: bool = False,
) -> tuple[str, str]:
    """COMMENTS 1 (sources and attribution) and COMMENTS 2 (processing summary), one line each.

    The writer replaces commas and line breaks, so both texts are plain sentences. With
    ``synthetic`` (demo mode) COMMENTS 1 starts with the demo marker.
    """
    c1 = [f"{product} weather file for {site.name} made by MeteoMan {__version__}."]
    if synthetic:
        c1.insert(0, f"{SYNTHETIC_MARKER}.")
    for s in sources:
        text = s.attribution
        if s.citation:
            text += f" {s.citation}"
        c1.append(f"{s.name}: {text}")
    interp, filled = _fill_totals(hourly)
    c2 = [
        f"Mode: {mode}.",
        f"Period: {period}.",
        "Hourly values on local standard time, hour-ending; no daylight saving.",
        f"Short gaps interpolated: {interp} values.",
        f"Gaps filled from ERA5: {filled} values.",
    ]
    if warning_codes:
        c2.append("Warnings: " + " ".join(sorted(set(warning_codes))) + ".")
    return " ".join(c1), " ".join(c2)


def ground_layers(history: History) -> list[GroundTemperatureLayer]:
    """Ground temperatures (D16) from the monthly mean dry bulb of the whole history.

    Empty when a month has no dry-bulb value (the EPW then gets ``GROUND TEMPERATURES,0``).
    """
    try:
        monthly = monthly_mean_dry_bulb(history.data, history.site.tz_offset_h)
    except ValueError:
        return []
    return ground_temperature_layers(monthly)


# --- report ----------------------------------------------------------------------------------


def software_versions() -> rm.SoftwareVersions:
    import pandas
    import pvlib

    return rm.SoftwareVersions(
        meteoman=__version__,
        python=platform.python_version(),
        numpy=np.__version__,
        pandas=pandas.__version__,
        pvlib=pvlib.__version__,
        energyplus_target=ENERGYPLUS_TARGET,
    )


def month_keys(hourly: HourlyData, tz: float) -> tuple[np.ndarray, np.ndarray]:
    year, month, _day, _hour = epw_fields(hourly.values.index, tz)
    return year, month


def fill_stats(hourly: HourlyData, tz: float) -> list[rm.FillStat]:
    """Interpolated and reanalysis-filled counts per variable and LST month of ``hourly``."""
    year, month = month_keys(hourly, tz)
    rows: list[rm.FillStat] = []
    for col in hourly.flags.columns:
        flags = hourly.flags[col].to_numpy()
        interp = flags == Flag.INTERPOLATED
        filled = flags == Flag.FILLED_REANALYSIS
        if not (interp.any() or filled.any()):
            continue
        frame = pd.DataFrame({"y": year, "m": month, "i": interp, "f": filled})
        agg = frame.groupby(["y", "m"]).sum()
        for (y, m), r in agg.iterrows():
            if r["i"] or r["f"]:
                rows.append(
                    rm.FillStat(
                        variable=str(col),
                        year=int(y),  # type: ignore[arg-type]
                        month=int(m),  # type: ignore[arg-type]
                        interpolated=int(r["i"]),
                        filled_reanalysis=int(r["f"]),
                    )
                )
    return rows


def select_rows(hourly: HourlyData, rows: np.ndarray) -> HourlyData:
    """The rows of ``hourly`` where the boolean array ``rows`` is true (all columns)."""
    return HourlyData(
        values=hourly.values[rows],
        flags=hourly.flags[rows],
        sources=dict(hourly.sources),
        qc_failed=hourly.qc_failed[rows],
    )


def qc_stats(hourly: HourlyData) -> list[rm.QcStat]:
    out = []
    for col in hourly.qc_failed.columns:
        failed = int(hourly.qc_failed[col].to_numpy().sum())
        out.append(rm.QcStat(variable=str(col), n_values=len(hourly.values), n_failed=failed))
    return out


def _unfilled_rows(hourly: HourlyData, column: str) -> int:
    """Rows of ``hourly`` where ``column`` has no value or is flagged MISSING."""
    missing = hourly.flags[column].to_numpy() == Flag.MISSING
    return int((missing | hourly.values[column].isna().to_numpy()).sum())


def scoped_warnings(history: History, hourly: HourlyData) -> list[rm.ReportWarning]:
    """The history's warnings that concern the rows of ``hourly`` (the delivered days).

    The history always spans whole calendar years, so its warnings cover more than a partial
    request delivers. ``MONTH_EXCLUDED`` is kept for the (year, month) pairs present in
    ``hourly``; ``GAPS_UNFILLED`` is kept for a variable that has unfilled rows in ``hourly``,
    with the message restated for those rows; every other warning passes through unchanged.
    """
    keys = {
        f"{int(y)}-{int(m):02d}"
        for y, m in zip(*month_keys(hourly, history.site.tz_offset_h), strict=True)
    }
    out: list[rm.ReportWarning] = []
    for w in history.stats.warnings:
        label = w.message.split(":", 1)[0]
        if w.code == "MONTH_EXCLUDED":
            if label not in keys:
                continue
        elif w.code == "GAPS_UNFILLED" and label in hourly.flags.columns:
            n = _unfilled_rows(hourly, label)
            if not n:
                continue
            w = type(w)(w.code, f"{label}: {n} hour(s) in the delivered rows were not filled.")
        item = rm.ReportWarning(code=w.code, message=w.message)
        if item not in out:
            out.append(item)
    return out


_EXTRA_SECTIONS = frozenset({"design_days", "tmy"})


def build_report(
    *,
    job_id: str,
    product: Literal["amy", "tmy", "ddy", "ddy_upload"],
    request: Mapping[str, Any],
    history: History | None = None,
    mode: Mode | None = None,
    hourly: HourlyData,
    years: Sequence[int] = (),
    sources: Sequence[rm.SourceInfo],
    outputs: Sequence[rm.OutputFile] = (),
    created_utc: str | None = None,
    site: Site | None = None,
    warnings: Sequence[rm.ReportWarning] = (),
    extra_sections: Mapping[str, Any] | None = None,
    scope_warnings: bool = False,
    synthetic: bool = False,
) -> Report:
    """The :class:`Report` of a product (T19 contract).

    ``request`` is stored verbatim (``JobRequest.model_dump(mode="json")``), ``mode`` is the
    effective mode, and the counts are those of ``hourly``, the rows that went into the files.

    A history-based product passes ``history``. A product made from an uploaded EPW
    (``ddy_upload``) has no history: it passes ``site`` and no ``mode`` (``None``), and the
    report then has no QC, fill, excluded-month or solar entries. ``warnings`` follow the
    history's own; with ``scope_warnings`` the history's warnings are limited to the rows of
    ``hourly`` (:func:`scoped_warnings`). ``extra_sections`` are further :class:`Report` fields
    (only ``design_days`` and ``tmy`` are accepted).
    """
    sections = dict(extra_sections or {})
    if not set(sections) <= _EXTRA_SECTIONS:
        raise ValueError(
            f"extra_sections may only hold {sorted(_EXTRA_SECTIONS)}, got {sorted(sections)}"
        )
    if history is not None:
        site = history.site
    elif site is None:
        raise ValueError("build_report needs a history or a site")
    if mode is None and product != "ddy_upload":
        raise ValueError(f"mode is required for product {product!r}; only ddy_upload has none")
    solar_years: list[rm.SolarYear] = []
    excluded: list[rm.ExcludedMonth] = []
    qc: list[rm.QcStat] = []
    fill: list[rm.FillStat] = []
    all_warnings: list[rm.ReportWarning] = []
    if history is not None:
        solar_years = [
            rm.SolarYear(year=int(y), source="era5" if source_key(n) == "era5" else "power")
            for y, n in sorted(history.stats.solar_by_year.items())
        ]
        periods = {(y, m) for y, m in zip(*month_keys(hourly, site.tz_offset_h), strict=True)}
        excluded = [
            rm.ExcludedMonth(
                year=e.year, month=e.month, filled_share=min(1.0, max(0.0, e.filled_share))
            )
            for e in history.stats.excluded_months
            if (e.year, e.month) in periods
        ]
        qc = qc_stats(hourly)
        fill = fill_stats(hourly, site.tz_offset_h)
        all_warnings = (
            scoped_warnings(history, hourly)
            if scope_warnings
            else [rm.ReportWarning(code=w.code, message=w.message) for w in history.stats.warnings]
        )
    if synthetic:  # demo mode: the report says so first (warning, and a banner in report.md)
        all_warnings.insert(
            0, rm.ReportWarning(code=SYNTHETIC_CODE, message=f"{SYNTHETIC_MARKER}.")
        )
    return Report(
        job=rm.JobInfo(
            job_id=job_id,
            product=product,
            created_utc=created_utc or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            request=dict(request),
        ),
        site=rm.SiteInfo(
            name=site.name,
            lat=site.lat,
            lon=site.lon,
            elevation_m=site.elevation_m,
            tz_offset_h=site.tz_offset_h,
            country=site.country,
            station_id=site.station_id,
            wmo_id=site.wmo_id,
        ),
        mode=mode,
        sources=list(sources),
        software=software_versions(),
        qc=qc,
        fill=fill,
        excluded_months=excluded,
        solar=rm.SolarSection(years=solar_years),
        outputs=list(outputs),
        warnings=[*all_warnings, *warnings],
        licensing=(
            licensing_section(history, synthetic=synthetic) if history is not None else None
        ),
        **sections,
    )


def licensing_section(history: History, *, synthetic: bool = False) -> rm.LicensingSection | None:
    """The report's data-licensing section (T32); ``None`` when no licence rule had an effect.

    Present when the station was switched to reanalysis for licensing, when source 357 values
    were dropped, and for a non-US station that stayed in station mode (the CC BY providers are
    named). Counts are LST hours of the delivered period, once per hour and variable.

    With ``synthetic=True`` (demo data, ``fake_sources``) it always returns ``None``: demo data
    carry no provider licence.
    """
    if synthetic:  # demo data carry no provider licence (as synthetic_source_info)
        return None
    stats = history.stats
    uses_ghcnh = stats.licence_non_us and not stats.licence_switched
    if not (stats.licence_switched or stats.licence_excluded or uses_ghcnh):
        return None
    providers = (
        [rm.CcByProviderInfo(code=p.code, name=p.name) for p in load_restrictions().cc_by_providers]
        if uses_ghcnh
        else []
    )
    return rm.LicensingSection(
        non_us_rule=stats.licence_non_us,
        switched_to_reanalysis=stats.licence_switched,
        restricted=[
            rm.LicenceCount(variable=k, hours=n)
            for k, n in sorted(stats.licence_restricted.items())
        ],
        excluded_357=[
            rm.LicenceCount(variable=k, hours=n) for k, n in sorted(stats.licence_excluded.items())
        ],
        cc_by_providers=providers,
    )


def output_file(path: Path) -> rm.OutputFile:
    """Name, sha256 and size of a written file."""
    data = path.read_bytes()
    return rm.OutputFile(
        name=path.name, sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data)
    )


def write_report_files(report: Report, out_dir: Path) -> tuple[Path, Path]:
    """Write ``report.json`` and ``report.md`` into ``out_dir``."""
    js, md = out_dir / REPORT_JSON, out_dir / REPORT_MD
    js.write_text(render_json(report), encoding="utf-8")
    md.write_text(render_markdown(report), encoding="utf-8")
    return js, md


def write_bundle(zip_path: Path, files: Sequence[Path], report_json: Path, report_md: Path) -> Path:
    """Zip ``files`` plus the two report files (flat, deflated, fixed timestamps)."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in [*files, report_json, report_md]:
            info = zipfile.ZipInfo(p.name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    return zip_path
