"""AMY product (SPEC A1, A2; PLAN T20): actual-meteorological-year EPW files for a date range.

One EPW per calendar year of the range (local standard time). The first and last years may be
partial: the file holds only the requested days and its DATA PERIODS record says so. The leap
flag of every file is ``calendar.isleap(year)``. More than one EPW is delivered as a zip with
``report.json`` and ``report.md``.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from meteoman.core.config import Settings
from meteoman.core.model import HourlyData
from meteoman.epw import from_hourly, write_epw
from meteoman.epw.reader import read_epw_file
from meteoman.pipeline.history import ProgressFn, build_history
from meteoman.products import common
from meteoman.products.common import ProductResult, RequestError
from meteoman.sources.registry import SourceRegistry
from meteoman.timegrid import epw_fields

__all__ = ["MAX_YEARS", "run_amy"]

MAX_YEARS = 30  # PLAN T26: AMY requests cover at most 30 years


def _period(request: Mapping[str, Any]) -> tuple[date, date]:
    period = request.get("period")
    if not isinstance(period, Mapping):
        raise RequestError("request.period is missing")
    try:
        start = common.iso_date(period.get("start"), "period.start")
        end = common.iso_date(period.get("end"), "period.end")
    except common.RequestError as exc:
        raise common.RequestError(f"{exc}; period needs ISO dates start and end") from None
    if end < start:
        raise RequestError(f"period end {end} is before start {start}")
    if end.year - start.year + 1 > MAX_YEARS:
        raise RequestError(f"an AMY request covers at most {MAX_YEARS} calendar years")
    return start, end


def _slice(hourly: HourlyData, rows: np.ndarray) -> HourlyData:
    return HourlyData(
        values=hourly.values[rows],
        flags=hourly.flags[rows],
        sources=dict(hourly.sources),
        qc_failed=hourly.qc_failed[rows],
    )


def _ymd(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def run_amy(
    request: Mapping[str, Any],
    registry: SourceRegistry,
    settings: Settings,
    progress: ProgressFn | None = None,
    *,
    out_dir: Path | None = None,
    job_id: str = "amy",
) -> ProductResult:
    """Build the AMY files of ``request`` (a ``JobRequest`` as a JSON dict) into ``out_dir``.

    ``out_dir`` defaults to ``<settings.jobs_dir>/<job_id>`` (created, one level). The history
    always covers whole calendar years; the requested days are cut from it, and the ground
    temperatures come from the whole history.
    """
    start, end = _period(request)
    mode = common.effective_mode(request)
    options = common.processing_options(request)
    out = Path(out_dir) if out_dir is not None else settings.jobs_dir / job_id
    out.mkdir(exist_ok=True)

    def prog(stage: str, fraction: float) -> None:
        if progress is not None:
            progress(stage, fraction)

    site, tz_from_coords = common.resolve_site(request, registry, range(start.year, end.year + 1))
    years = range(start.year, end.year + 1)
    history = build_history(
        site,
        years,
        mode,
        registry,
        options,
        lambda stage, fr: prog(stage, 0.9 * fr),
        period=(start, end),
    )
    mode = history.stats.mode  # a licensing switch to reanalysis changes it (T32)

    data = history.data
    year, month, day, _hour = epw_fields(data.values.index, site.tz_offset_h)
    ymd = year * 10000 + month * 100 + day
    in_range = (ymd >= _ymd(start)) & (ymd <= _ymd(end))
    sources = common.source_infos(
        history, list(years), tz_from_coordinates=tz_from_coords, synthetic=settings.fake_sources
    )
    ground = common.ground_layers(history)

    paths: list[Path] = []
    for y in years:
        hourly = _slice(data, in_range & (year == y))
        first, last = max(start, date(y, 1, 1)), min(end, date(y, 12, 31))
        codes = [w.code for w in common.scoped_warnings(history, hourly)]
        comments = common.comments(
            site,
            "AMY",
            mode,
            f"{first.isoformat()} to {last.isoformat()}",
            sources,
            hourly,
            codes,
            synthetic=settings.fake_sources,
        )
        epw = from_hourly(
            site, hourly, comments, leap=calendar.isleap(y), ground_temperatures=ground
        )
        path = out / common.epw_name(site, y)
        write_epw(epw, path)
        read_epw_file(path)  # the written file must pass the reader's validation
        paths.append(path)
        prog("write", 0.9 + 0.08 * (y - years[0] + 1) / len(years))

    report = common.build_report(
        job_id=job_id,
        product="amy",
        request=request,
        history=history,
        mode=mode,
        hourly=_slice(data, in_range),
        years=list(years),
        sources=sources,
        outputs=[common.output_file(p) for p in paths],
        scope_warnings=True,
        synthetic=settings.fake_sources,
    )
    report_json, report_md = common.write_report_files(report, out)
    bundle = None
    if len(paths) > 1:
        name = f"MeteoMan_AMY_{common.site_id(site)}_{start:%Y%m%d}-{end:%Y%m%d}.zip"
        bundle = common.write_bundle(out / name, paths, report_json, report_md)
    prog("write", 1.0)
    return ProductResult(
        files=paths,
        report=report,
        report_json=report_json,
        report_md=report_md,
        bundle=bundle,
        warnings=[w.model_dump() for w in report.warnings],
    )
