"""DDY products (SPEC D1, D4-D7, AC6; PLAN T24): EnergyPlus design days.

``run_ddy`` builds a history (T18) for a station or a point, computes the monthly design
statistics (T23) and writes ``<name>.ddy`` and ``<name>_design_stats.csv`` with the report.
``run_ddy_upload`` does the same from an uploaded EPW and skips the history.

Eligibility of hours (PLAN §3.7):

* history, station mode: ``OBSERVED`` values only (D23);
* history, reanalysis mode: ``OBSERVED`` and ``SOURCE_GRIDDED`` values (D23);
* uploaded EPW: every value that is not ``MISSING`` and is finite (:data:`UPLOAD_ELIGIBILITY`).
  Real TMYx/TMY3 files mark most values ``?9`` (source unknown), which the EPW reader maps to
  ``MODELLED``; an observed-only rule would leave no hours. The values keep their flags and are
  never relabelled ``OBSERVED``; the report states the rule.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from meteoman.core.config import Settings
from meteoman.core.model import Flag
from meteoman.ddy import DdyFile, write_ddy
from meteoman.ddy.model import DEFAULT_COOLING_CLEARNESS
from meteoman.design.days import build_design_days, report_entries
from meteoman.design.stats import (
    CORE_VARIABLES,
    DEFAULT_COOLING_PERCENTILES,
    DEFAULT_HEATING_PERCENTILES,
    OBSERVED_ONLY,
    DesignStats,
    Eligibility,
    compute_design_stats,
    flags_eligibility,
)
from meteoman.epw import convert
from meteoman.epw import fields as f
from meteoman.epw.reader import read_epw_file
from meteoman.epw.typical import detect_typical
from meteoman.pipeline.history import (
    History,
    HistoryWarning,
    ProgressFn,
    build_history,
)
from meteoman.preprocess.fill import ExcludedMonth
from meteoman.products import common
from meteoman.products.common import ProductResult, RequestError
from meteoman.products.tmy import FEW_YEARS_LIMIT as TMY_FEW_YEARS_LIMIT
from meteoman.products.tmy import MIN_YEARS as TMY_MIN_YEARS
from meteoman.report import model as rm
from meteoman.report.codes import SYNTHETIC_MARKER
from meteoman.sources.registry import SourceRegistry

__all__ = [
    "FEW_YEARS_LIMIT",
    "MAX_YEARS",
    "MIN_YEARS",
    "REANALYSIS_ELIGIBILITY",
    "UPLOAD_ELIGIBILITY",
    "UPLOAD_ELIGIBILITY_TEXT",
    "run_ddy",
    "run_ddy_upload",
]

MAX_YEARS = 40  # PLAN T26: DDY requests cover at most 40 years
# Same minimum as the TMY (T22) and the UI (T29): fewer usable years are refused (RequestError),
# fewer than FEW_YEARS_LIMIT add the report warning FEW_YEARS_DDY. A DDY from an uploaded EPW
# (run_ddy_upload) is one year by nature and is not subject to this rule.
MIN_YEARS = TMY_MIN_YEARS
FEW_YEARS_LIMIT = TMY_FEW_YEARS_LIMIT
FEW_YEARS_DDY = "FEW_YEARS_DDY"

#: Uploaded EPW values of unknown provenance: any value that is not ``MISSING`` (the stats
#: also drop non-finite values). Flags are never rewritten.
UPLOAD_ELIGIBILITY: Eligibility = flags_eligibility({f for f in Flag if f != Flag.MISSING})
#: Reanalysis mode: the reanalysis values themselves are the observations (D23).
REANALYSIS_ELIGIBILITY: Eligibility = flags_eligibility({Flag.OBSERVED, Flag.SOURCE_GRIDDED})
UPLOAD_ELIGIBILITY_TEXT = (
    "Eligibility rule for an uploaded EPW: every value that is present and finite is used, "
    "whatever its source flag, because the file does not say which values were measured "
    "(TMYx and TMY3 files mark most values '?9', source unknown). Flags are kept as read "
    "and no value is relabelled as observed."
)


# --- request ---------------------------------------------------------------------------------


def _percentiles(opts: Mapping[str, Any], key: str, default: Sequence[float]) -> tuple[float, ...]:
    raw = opts.get(key)
    if raw is None:
        return tuple(default)
    ok = (
        isinstance(raw, list | tuple)
        and len(raw) > 0
        and all(isinstance(p, int | float) and not isinstance(p, bool) for p in raw)
        and all(math.isfinite(p) and 0 < p < 100 for p in raw)
    )
    if not ok:
        raise RequestError(f"options.{key} must be a non-empty list of numbers between 0 and 100")
    if len({float(p) for p in raw}) != len(raw):
        raise RequestError(f"options.{key} has a duplicate value")
    return tuple(float(p) for p in raw)


def _design_options(request: Mapping[str, Any]) -> tuple[tuple[float, ...], ...]:
    """(cooling percentiles, heating percentiles, clearness) from ``request['options']``."""
    opts = request.get("options") or {}
    if not isinstance(opts, Mapping):
        raise RequestError(f"request.options must be an object, got {opts!r}")
    cooling = _percentiles(opts, "cooling_percentiles", DEFAULT_COOLING_PERCENTILES)
    heating = _percentiles(opts, "heating_percentiles", DEFAULT_HEATING_PERCENTILES)
    clearness = opts.get("clearness")
    if clearness is None:
        clearness = DEFAULT_COOLING_CLEARNESS
    elif (
        isinstance(clearness, bool)
        or not isinstance(clearness, int | float)
        or not math.isfinite(clearness)
        or not 0.0 <= clearness <= 1.2
    ):
        raise RequestError("options.clearness must be a number between 0 and 1.2")
    return cooling, heating, (float(clearness),)


def _years(request: Mapping[str, Any]) -> range:
    period = request.get("period")
    if not isinstance(period, Mapping):
        raise RequestError("request.period is missing")
    try:
        first, last = period["start_year"], period["end_year"]
    except KeyError:
        raise RequestError("period needs start_year and end_year") from None
    if any(isinstance(y, bool) or not isinstance(y, int) for y in (first, last)):
        raise RequestError("period start_year and end_year must be whole years")
    if last < first:
        raise RequestError(f"period end_year {last} is before start_year {first}")
    if last - first + 1 > MAX_YEARS:
        raise RequestError(f"a DDY request covers at most {MAX_YEARS} years")
    n = last - first + 1
    if n < MIN_YEARS:  # same rule and wording as the UI and the API schema (T22, T29)
        raise RequestError(
            f"A DDY needs at least {MIN_YEARS} years of data; the range {first}-{last} has {n}. "
            "Choose a longer range."
        )
    return range(first, last + 1)


def _usable_years(history: History, years: range) -> list[int]:
    """Years the design statistics can use: as for the TMY (T22), the fewest over the 12 months.

    A year counts for a calendar month unless the month is excluded (too large a share of
    hours the mode's eligibility rule rejects). ``history`` already holds the exclusions.
    """
    out = {m: set(years) for m in range(1, 13)}
    for e in history.stats.excluded_months:
        out[e.month].discard(e.year)
    return sorted(min(out.values(), key=len))


def _few_years_warnings(usable: list[int]) -> list[rm.ReportWarning]:
    if len(usable) >= FEW_YEARS_LIMIT:
        return []
    listed = ", ".join(str(y) for y in usable)
    return [
        rm.ReportWarning(
            code=FEW_YEARS_DDY,
            message=f"Only {len(usable)} usable year(s) ({listed}); fewer than {FEW_YEARS_LIMIT}.",
        )
    ]


def _min_years_error(usable: list[int], years: range) -> RequestError:
    return RequestError(
        f"Only {len(usable)} usable year(s) in {years[0]}-{years[-1]}; a DDY needs at least "
        f"{MIN_YEARS}. A year is not usable when one of its months is excluded (too large a "
        "share of hours the mode's rule rejects)."
    )


def _label(first: int, last: int) -> str:
    return str(first) if first == last else f"{first}-{last}"


# --- shared tail -----------------------------------------------------------------------------


def _write_products(
    stats: DesignStats,
    site,
    clearness: float,
    out: Path,
    label: str,
    header_note: str = "",
) -> tuple[list, list[Path]]:
    if not len(stats):
        raise RequestError("no eligible hours: no design day can be built from these data")
    try:
        days = build_design_days(stats, site, clearness=clearness)
    except ValueError as exc:
        raise RequestError(f"no DDY can be built from these data: {exc}") from None
    ddy_path = out / common.product_name(site, "DDY", label, "ddy")
    csv_path = out / common.product_name(site, "DDY", label, "csv", "_design_stats")
    write_ddy(DdyFile(site, days), ddy_path, header_note)
    stats.to_csv(csv_path)
    return days, [ddy_path, csv_path]


def _finish(
    *,
    out: Path,
    paths: list[Path],
    report: rm.Report,
    site,
    label: str,
) -> ProductResult:
    report_json, report_md = common.write_report_files(report, out)
    bundle = common.write_bundle(
        out / common.product_name(site, "DDY", label, "zip"), paths, report_json, report_md
    )
    return ProductResult(
        files=paths,
        report=report,
        report_json=report_json,
        report_md=report_md,
        bundle=bundle,
        warnings=[w.model_dump() for w in report.warnings],
    )


def _design_section(days, stats: DesignStats, years: tuple[int, int], lead=()) -> dict[str, Any]:
    return {
        "design_days": rm.DesignDaySection(
            year_range=years, days=[*lead, *report_entries(days, stats)]
        )
    }


def _report_outputs(paths: Sequence[Path]) -> list[rm.OutputFile]:
    return [common.output_file(p) for p in paths]


# Code of the history warning this module restates (listed in report/codes.py).
_MONTH_EXCLUDED = "MONTH_EXCLUDED"


def _design_exclusions(
    history: History, eligibility: Eligibility, max_fill_share: float
) -> History:
    """``history`` with the month exclusion of the design statistics.

    The history's own exclusion counts every non-``OBSERVED`` value as filled; in reanalysis
    mode that would exclude every month. Here the share is that of core values the mode's
    eligibility rule rejects (identical to the history's in station mode), and the
    ``MONTH_EXCLUDED`` warnings and the report's excluded months follow.
    """
    data = history.data
    ok = eligibility(data)[list(CORE_VARIABLES)].to_numpy(dtype=bool)
    year, month = common.month_keys(data, history.site.tz_offset_h)
    frame = pd.DataFrame({"y": year, "m": month, "bad": (~ok).sum(axis=1), "n": ok.shape[1]})
    agg = frame.groupby(["y", "m"]).agg(bad=("bad", "sum"), n=("n", "sum"))
    excluded = [
        ExcludedMonth(int(y), int(m), float(r["bad"] / r["n"]))
        for (y, m), r in agg.iterrows()
        if r["bad"] / r["n"] > max_fill_share
    ]
    warnings = [w for w in history.stats.warnings if w.code != _MONTH_EXCLUDED]
    warnings += [
        HistoryWarning(
            _MONTH_EXCLUDED,
            f"{e.year}-{e.month:02d}: {e.filled_share:.1%} of core hours not eligible",
        )
        for e in excluded
    ]
    stats = dataclasses.replace(history.stats, excluded_months=excluded, warnings=warnings)
    return dataclasses.replace(history, stats=stats)


# --- history product -------------------------------------------------------------------------


def run_ddy(
    request: Mapping[str, Any],
    registry: SourceRegistry,
    settings: Settings,
    progress: ProgressFn | None = None,
    *,
    out_dir: Path | None = None,
    job_id: str = "ddy",
) -> ProductResult:
    """Build the DDY of ``request`` (a ``JobRequest`` as a JSON dict) into ``out_dir``.

    ``out_dir`` defaults to ``<settings.jobs_dir>/<job_id>`` (created, one level). Files: the
    ``.ddy``, ``_design_stats.csv``, ``report.json``, ``report.md`` and a zip of all four.
    """
    years = _years(request)
    mode = common.effective_mode(request)
    options = common.processing_options(request)
    cooling, heating, (clearness,) = _design_options(request)
    out = Path(out_dir) if out_dir is not None else settings.jobs_dir / job_id
    out.mkdir(exist_ok=True)

    def prog(stage: str, fraction: float) -> None:
        if progress is not None:
            progress(stage, fraction)

    site, tz_from_coords = common.resolve_site(request, registry, years)
    history = build_history(
        site, years, mode, registry, options, lambda stage, fr: prog(stage, 0.85 * fr)
    )
    mode = history.stats.mode  # a licensing switch to reanalysis changes it (T32)
    prog("design days", 0.88)
    eligibility = OBSERVED_ONLY if mode == "station" else REANALYSIS_ELIGIBILITY
    history = _design_exclusions(history, eligibility, options.max_fill_share)
    usable = _usable_years(history, years)
    if len(usable) < MIN_YEARS:
        raise _min_years_error(usable, years)
    few = _few_years_warnings(usable)
    stats = compute_design_stats(
        history.data,
        site.tz_offset_h,
        cooling_percentiles=cooling,
        heating_percentiles=heating,
        eligibility=eligibility,
        excluded_months=[(e.year, e.month) for e in history.stats.excluded_months],
        years=list(years),
    )
    label = _label(years[0], years[-1])
    days, paths = _write_products(
        stats,
        site,
        clearness,
        out,
        label,
        header_note=SYNTHETIC_MARKER if settings.fake_sources else "",
    )

    data = history.data
    year, _ = common.month_keys(data, site.tz_offset_h)
    rows = np.isin(year, list(years))
    used = common.select_rows(data, rows)
    sources = common.source_infos(
        history, list(years), tz_from_coordinates=tz_from_coords, synthetic=settings.fake_sources
    )
    report = common.build_report(
        job_id=job_id,
        product="ddy",
        request=request,
        history=history,
        mode=mode,
        hourly=used,
        years=list(years),
        sources=sources,
        outputs=_report_outputs(paths),
        warnings=few,
        extra_sections=_design_section(days, stats, (years[0], years[-1])),
        synthetic=settings.fake_sources,
    )
    result = _finish(out=out, paths=paths, report=report, site=site, label=label)
    prog("write", 1.0)
    return result


# --- upload product --------------------------------------------------------------------------


def run_ddy_upload(
    request: Mapping[str, Any],
    epw_path: Path,
    settings: Settings,
    progress: ProgressFn | None = None,
    *,
    out_dir: Path | None = None,
    job_id: str = "ddy_upload",
) -> ProductResult:
    """Build the DDY of an uploaded EPW file (``request`` is the ``ddy_upload`` job request).

    ``epw_path`` is the stored upload. The site, the years and the hourly values come from the
    file (T6); no history is built and the report mode is ``None``. A typical-year file
    (:func:`meteoman.epw.typical.detect_typical`) still gives a DDY, with the
    ``TYPICAL_YEAR_INPUT`` warning. Hours are eligible under :data:`UPLOAD_ELIGIBILITY`.
    """
    cooling, heating, (clearness,) = _design_options(request)
    out = Path(out_dir) if out_dir is not None else settings.jobs_dir / job_id
    out.mkdir(exist_ok=True)

    def prog(stage: str, fraction: float) -> None:
        if progress is not None:
            progress(stage, fraction)

    try:
        epw = read_epw_file(epw_path)
        site, hourly = convert.to_hourly(epw)
    except ValueError as exc:
        raise RequestError(f"the uploaded EPW cannot be used: {exc}") from None
    prog("read", 0.3)
    verdict = detect_typical(epw)
    stats = compute_design_stats(
        hourly,
        site.tz_offset_h,
        cooling_percentiles=cooling,
        heating_percentiles=heating,
        eligibility=UPLOAD_ELIGIBILITY,
    )
    prog("design days", 0.7)
    year_col = epw.data[f.YEAR].to_numpy(dtype=int)
    first, last = int(year_col.min()), int(year_col.max())
    label = _label(first, last)
    days, paths = _write_products(stats, site, clearness, out, label)

    warnings: list[rm.ReportWarning] = []
    if verdict.is_typical:
        warnings.append(
            rm.ReportWarning(
                code="TYPICAL_YEAR_INPUT",
                message="The uploaded EPW looks like a typical year: "
                + "; ".join(verdict.reasons)
                + ".",
            )
        )
    rule = rm.DesignDayEntry(name=UPLOAD_ELIGIBILITY_TEXT, kind="policy")
    report = common.build_report(
        job_id=job_id,
        product="ddy_upload",
        request=request,
        site=site,
        mode=None,
        hourly=hourly,
        sources=[],
        outputs=_report_outputs(paths),
        warnings=warnings,
        extra_sections=_design_section(days, stats, (first, last), lead=[rule]),
    )
    result = _finish(out=out, paths=paths, report=report, site=site, label=label)
    prog("write", 1.0)
    return result
