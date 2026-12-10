"""TMY product (SPEC T1, T3-T5; PLAN T22): one typical-year EPW of 8760 rows.

The history of the requested years is built like for the AMY product (``build_history``), the
TMY3 method picks a source year for each calendar month (:mod:`meteoman.tmy.tmy3`), and
:mod:`meteoman.tmy.assemble` splices the months, drops Feb 29 and smooths the month
boundaries. The ``Year`` column of the EPW holds each month's source year (TMY3 convention);
COMMENTS 2 and the report list the same years.

Month exclusion (a month with too large a share of non-observed hours) only means something
for a station history. In reanalysis mode every hour is gridded data, so the fill step marks
every month; the TMY ignores those marks there and leaves them out of the report. In station
mode the excluded months stay out of the candidates and the report states them in one warning.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from meteoman.core.config import Settings
from meteoman.core.model import HourlyData
from meteoman.epw import fields as f
from meteoman.epw import from_hourly, write_epw
from meteoman.epw.model import DataPeriod, weekday_name
from meteoman.epw.reader import read_epw_file
from meteoman.pipeline.history import History, ProgressFn, build_history
from meteoman.products import common
from meteoman.products.common import ProductResult, RequestError
from meteoman.report import model as rm
from meteoman.sources.registry import SourceRegistry
from meteoman.timegrid import epw_fields
from meteoman.tmy.assemble import SMOOTH_HALF_WIDTH_H, TEMPLATE_YEAR, assemble
from meteoman.tmy.fs import daily_indices
from meteoman.tmy.method import InsufficientHistory, InvalidTmyConfig, TmyConfig
from meteoman.tmy.tmy3 import Tmy3Method, TmySelection, candidate_years

__all__ = [
    "FEW_YEARS_LIMIT",
    "MAX_YEARS",
    "MIN_YEARS",
    "RequestRejected",
    "run_tmy",
]

MIN_YEARS = 3  # fewer usable years: the request is rejected (spec T1)
FEW_YEARS_LIMIT = 10  # fewer usable years: warning FEW_YEARS (spec T1)
MAX_YEARS = 40  # PLAN T26: TMY requests cover at most 40 calendar years
METHOD = "TMY3 (Wilcox & Marion 2008, NREL/TP-581-43156): Finkelstein-Schafer, persistence"
_MAX_LISTED = 12
HOLD_NOTE = (
    "nearest value held at a month boundary where a neighbouring hour was unavailable "
    "(range edge or missing data)"
)


class RequestRejected(RequestError):
    """The request is valid but cannot give a typical year (too few usable years)."""


def _years(request: Mapping[str, Any]) -> tuple[int, int]:
    period = request.get("period")
    if not isinstance(period, Mapping):
        raise RequestError("request.period is missing")
    try:
        start = common.whole_number(period.get("start_year"), "period.start_year")
        end = common.whole_number(period.get("end_year"), "period.end_year")
    except RequestError as exc:
        raise RequestError(f"{exc}; period needs integer start_year and end_year") from None
    if end < start:
        raise RequestError(f"period end_year {end} is before start_year {start}")
    if end - start + 1 > MAX_YEARS:
        raise RequestError(f"a TMY request covers at most {MAX_YEARS} calendar years")
    n = end - start + 1
    if n < MIN_YEARS:
        raise RequestRejected(
            f"A typical year needs at least {MIN_YEARS} years of data; the range "
            f"{start}-{end} has {n}. Choose a longer range."
        )
    return start, end


def _config(request: Mapping[str, Any], excluded: frozenset[tuple[int, int]]) -> TmyConfig:
    opts = request.get("options") or {}
    weights = opts.get("tmy_weights")
    if weights is not None and not isinstance(weights, Mapping):
        raise RequestError(f"options.tmy_weights must be an object, got {weights!r}")
    try:
        if weights is None:
            return TmyConfig(excluded_months=excluded)
        return TmyConfig(weights=dict(weights), excluded_months=excluded)
    except (InvalidTmyConfig, TypeError, ValueError) as exc:
        raise RequestError(f"options.tmy_weights: {exc}") from None


def _excluded(history: History, mode: str) -> list[tuple[int, int, float]]:
    """(year, month, share) of the months out of the candidates; none in reanalysis mode."""
    if mode != "station":
        return []
    return [(e.year, e.month, e.filled_share) for e in history.stats.excluded_months]


def _list_text(items: list[str]) -> str:
    shown = ", ".join(items[:_MAX_LISTED])
    return shown + (f" and {len(items) - _MAX_LISTED} more" if len(items) > _MAX_LISTED else "")


def _select_slice(history: History, chosen: Mapping[int, int]) -> HourlyData:
    """The history rows of the selected (year, month) pairs on their real timestamps, without
    Feb 29: exactly the source rows of the output file. Fill counts of COMMENTS 2 and of the
    report are both taken on these rows."""
    data = history.data
    year, month, day, _hour = epw_fields(data.values.index, history.site.tz_offset_h)
    keep = np.zeros(len(year), dtype=bool)
    for m, y in chosen.items():
        keep |= (month == m) & (year == y)
    keep &= ~((month == 2) & (day == 29))
    return HourlyData(
        values=data.values[keep],
        flags=data.flags[keep],
        sources=dict(data.sources),
        qc_failed=data.qc_failed[keep],
    )


def _selected_text(chosen: Mapping[int, int]) -> str:
    parts = [f"{calendar.month_abbr[m]} {y}" for m, y in sorted(chosen.items())]
    return "Typical months (source year): " + ", ".join(parts) + "."


def run_tmy(
    request: Mapping[str, Any],
    registry: SourceRegistry,
    settings: Settings,
    progress: ProgressFn | None = None,
    *,
    out_dir: Path | None = None,
    job_id: str = "tmy",
) -> ProductResult:
    """Build the TMY of ``request`` (a ``JobRequest`` as a JSON dict) into ``out_dir``.

    ``period`` is ``{start_year, end_year}``. A range of fewer than 3 years, or one with fewer
    than 3 usable years, raises :class:`RequestRejected`; fewer than 10 usable years adds the
    report warning ``FEW_YEARS``. ``out_dir`` defaults to ``<settings.jobs_dir>/<job_id>``.
    """
    start, end = _years(request)
    mode = common.effective_mode(request)
    options = common.processing_options(request)
    out = Path(out_dir) if out_dir is not None else settings.jobs_dir / job_id
    out.mkdir(exist_ok=True)

    def prog(stage: str, fraction: float) -> None:
        if progress is not None:
            progress(stage, fraction)

    years = range(start, end + 1)
    site, tz_from_coords = common.resolve_site(request, registry, years)
    history = build_history(
        site, years, mode, registry, options, lambda stage, fr: prog(stage, 0.8 * fr)
    )
    mode = history.stats.mode  # a licensing switch to reanalysis changes it (T32)
    excluded = _excluded(history, mode)
    config = _config(request, frozenset((y, m) for y, m, _ in excluded))

    # --- selection ---------------------------------------------------------------------------
    prog("select", 0.82)
    tz = site.tz_offset_h
    daily = daily_indices(history.data.values, tz)
    candidates = candidate_years(daily, config)
    # usable years = the fewest candidate years over the 12 calendar months
    usable = min(candidates.values(), key=len)
    if len(usable) < MIN_YEARS:
        raise RequestRejected(
            f"Only {len(usable)} usable year(s) in {start}-{end}; a typical year needs at least "
            f"{MIN_YEARS}. Years with too many non-observed hours or missing days are not usable."
        )
    try:
        selection: TmySelection = Tmy3Method().select(daily, config)
    except InsufficientHistory as exc:
        raise RequestRejected(f"No typical year can be chosen: {exc}") from None
    chosen = selection.chosen_years
    fallback = [m for m, s in sorted(selection.months.items()) if s.fallback]
    prog("select", 0.9)

    # --- assemble ----------------------------------------------------------------------------
    asm = assemble(history.data, tz, chosen)
    hourly = asm.hourly
    selected = _select_slice(history, chosen)
    sources = common.source_infos(
        history, list(years), tz_from_coordinates=tz_from_coords, synthetic=settings.fake_sources
    )
    ground = common.ground_layers(history)

    few = len(usable) < FEW_YEARS_LIMIT
    codes = [w.code for w in history.stats.warnings if w.code != "MONTH_EXCLUDED" or excluded]
    if few:
        codes.append("FEW_YEARS")
    comments = common.comments(
        site,
        "TMY",
        mode,
        f"typical year from {start} to {end}",
        sources,
        selected,
        codes,
        synthetic=settings.fake_sources,
    )
    c2 = [comments[1], _selected_text(chosen)]
    c2.append(
        f"Month boundaries smoothed over {2 * SMOOTH_HALF_WIDTH_H} hours (dry bulb, dew point, "
        "wind, pressure); solar not smoothed; Feb 29 removed."
    )
    if asm.hold_used:
        c2.append(f"{HOLD_NOTE}.")
    c2.append(f"Usable years: {len(usable)} of {len(years)}.")
    if excluded:
        c2.append(f"Months excluded from the selection: {len(excluded)}.")
    comments = (comments[0], " ".join(c2))

    period = DataPeriod((1, 1), (12, 31), weekday_name(TEMPLATE_YEAR, 1, 1), "TMY")
    epw = from_hourly(
        site, hourly, comments, data_periods=[period], leap=False, ground_temperatures=ground
    )
    epw.data[f.YEAR] = asm.source_year
    path = out / common.epw_name(site, f"{start}-{end}", "TMY")
    write_epw(epw, path)
    back = read_epw_file(path)  # the written file must pass the reader's validation
    if len(back.data) != 8760:
        raise RuntimeError(f"TMY has {len(back.data)} rows, expected 8760")
    prog("write", 0.95)

    # --- report ------------------------------------------------------------------------------
    report = common.build_report(
        job_id=job_id,
        product="tmy",
        request=request,
        history=history,
        mode=mode,
        hourly=selected,
        years=list(years),
        sources=sources,
        outputs=[common.output_file(path)],
        synthetic=settings.fake_sources,
    )
    warnings = [w for w in report.warnings if w.code != "MONTH_EXCLUDED"]
    if excluded:
        labels = [f"{y}-{m:02d}" for y, m, _ in sorted(excluded)]
        warnings.append(
            rm.ReportWarning(
                code="MONTH_EXCLUDED",
                message=f"{len(excluded)} month(s) excluded from the candidates: "
                f"{_list_text(labels)}.",
            )
        )
    if few:
        years_txt = [str(y) for y in usable]
        warnings.append(
            rm.ReportWarning(
                code="FEW_YEARS",
                message=f"Only {len(usable)} usable year(s) ({_list_text(years_txt)}); "
                f"fewer than {FEW_YEARS_LIMIT}.",
            )
        )
    method = METHOD
    if fallback:
        names = ", ".join(calendar.month_abbr[m] for m in fallback)
        method += f"; first-ranked year used for {names} (every candidate failed persistence)"
    smoothing = (
        f"{2 * SMOOTH_HALF_WIDTH_H}-hour linear blend across each month boundary for dry "
        "bulb, dew point, wind speed, wind direction and pressure; solar not smoothed"
    )
    if asm.hold_used:
        smoothing += f"; {HOLD_NOTE}"
    tmy = rm.TmySection(
        year_range=(start, end),
        months=[rm.TmyMonth(month=m, source_year=y) for m, y in sorted(chosen.items())],
        method=method,
        smoothing=smoothing,
    )
    report = report.model_copy(
        update={
            "tmy": tmy,
            "warnings": warnings,
            "excluded_months": [
                rm.ExcludedMonth(year=y, month=m, filled_share=min(1.0, max(0.0, s)))
                for y, m, s in sorted(excluded)
            ],
        }
    )
    report_json, report_md = common.write_report_files(report, out)
    prog("write", 1.0)
    return ProductResult(
        files=[path],
        report=report,
        report_json=report_json,
        report_md=report_md,
        bundle=None,
        warnings=[w.model_dump() for w in report.warnings],
    )
