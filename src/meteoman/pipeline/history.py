"""The history pipeline: acquire, regularise, LST grid, QC, fill, derive (PLAN §1, T18).

:func:`build_history` returns a :class:`History`: an ``HourlyData`` on the LST hour-ending grid
plus :class:`HistoryStats`. Products (AMY, TMY, DDY) consume it.

Order of work in station mode, and where the pipeline may stop (D11):

1. fetch the station years (GHCNh, ``keyed_by="valid_time"``, margin 0.5 h; D10a). Licence
   check first (T32): a non-US station with a value from a restricted source in the delivered
   period is switched to reanalysis mode (the run continues as the reanalysis path below, with
   a warning naming the reason; no partial files). Otherwise source 357 is removed, the
   ``*_source_code`` columns are dropped and the reports are regularised onto the LST grid;
2. decide whether ERA5 is needed. It is *mandatory* for a gap longer than ``short_gap_hours`` in
   a core variable or a solar year POWER does not cover: without the CDS key
   :class:`~meteoman.sources.era5.CredentialsMissing` is raised here, before any other source is
   called. It is only *wanted* for a long gap in another reanalysis-provided variable (wind
   direction, sky cover, precipitation): without a key the run goes on and a ``GAPS_UNFILLED``
   warning names the hours left MISSING. QC needs the solar columns, so long gaps that QC
   creates in a core variable can raise ``CredentialsMissing`` only after POWER was fetched;
3. fetch POWER solar (``keyed_by="interval_start"``); a year POWER cannot deliver (before 2001,
   after its latency, or a :class:`~meteoman.core.errors.SourceUnavailable`) uses ERA5 solar and
   adds a ``SOLAR_FALLBACK_ERA5`` warning;
4. QC, fill (ERA5 is fetched once, ``keyed_by="valid_time"``), derive. Single missing hours
   inside a delivered POWER year are not filled; they are counted in ``GAPS_UNFILLED``.

Reanalysis mode is the same path with ERA5 as the base source: no regularisation, no gap fill
from itself, every value ``SOURCE_GRIDDED``. ERA5 ``strd`` is not used: derive computes the
horizontal IR with Clark-Allen in every mode (D13).

Progress: ``progress(stage, fraction)`` is called with ``fraction`` rising monotonically from 0
to 1; the last call is ``("derive", 1.0)``. A stage name can repeat: ``fetch`` is reported
whenever a source is called, and ERA5 is fetched lazily.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.errors import SourceUnavailable
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.pipeline.align import align_gridded, concat_years
from meteoman.preprocess.derive import derive
from meteoman.preprocess.fill import BIAS_KIND, CORE_VARIABLES, ExcludedMonth, fill_gaps
from meteoman.preprocess.qc import QcConfig, qc
from meteoman.preprocess.regularise import regularise
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.base import SourceAdapter, SourceData
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import (
    PeriodCheck,
    check_period,
    remove_restricted,
    station_mode_blocked,
)

log = logging.getLogger(__name__)

__all__ = [
    "History",
    "HistoryStats",
    "HistoryWarning",
    "ProcessingOptions",
    "ProgressFn",
    "SourceUse",
    "build_history",
]

ProgressFn = Callable[[str, float], None]
Mode = Literal["station", "reanalysis"]

#: Wording of the codes this module emits (messages for the report come from report.codes).
SOLAR_FALLBACK = "SOLAR_FALLBACK_ERA5"
REANALYSIS_SMOOTHS = "REANALYSIS_SMOOTHS_EXTREMES"
GAPS_UNFILLED = "GAPS_UNFILLED"
LICENCE_SWITCHED = "LICENCE_SWITCHED_TO_REANALYSIS"
LICENCE_357 = "LICENCE_SOURCE_357_DROPPED"

_SOLAR = (v.GHI, v.DNI, v.DHI)
_GHCNH_MARGIN_H = 0.5


@dataclass(frozen=True)
class ProcessingOptions:
    """Knobs of the history pipeline; the defaults are the PLAN values (§3.3, §3.4)."""

    qc: QcConfig | None = None
    short_gap_hours: int = 6
    max_fill_share: float = 0.20

    def __post_init__(self) -> None:
        if self.short_gap_hours < 0:
            raise ValueError("short_gap_hours must be >= 0")
        if not 0.0 <= self.max_fill_share <= 1.0:
            raise ValueError("max_fill_share must be within 0..1")


@dataclass(frozen=True)
class HistoryWarning:
    """A report warning ``{code, message}`` (codes are listed in ``report.codes``)."""

    code: str
    message: str


@dataclass
class SourceUse:
    """One source that supplied data: what it is, its licence text and which UTC years."""

    name: str
    role: str  # "station" | "reanalysis" | "solar" | "solar-fallback" | "gap-fill"
    kind: str
    licence: str
    attribution: str
    citation: str
    years: list[int] = field(default_factory=list)
    failed_years: list[int] = field(default_factory=list)
    meta: list[dict] = field(default_factory=list)


@dataclass
class HistoryStats:
    """Everything the report needs to know about how the history was made."""

    mode: str
    years: list[int]  # requested LST years
    qc_counts: pd.DataFrame  # variable, year, month, check, count
    fill_counts: (
        pd.DataFrame
    )  # variable, year, month, flag, count (INTERPOLATED, FILLED_REANALYSIS)
    flag_counts: pd.DataFrame  # variable, year, month, flag, count (all flags, after derive)
    excluded_months: list[ExcludedMonth] = field(default_factory=list)
    month_shares: dict[tuple[int, int], float] = field(default_factory=dict)
    bias_models: dict = field(default_factory=dict)
    sources: list[SourceUse] = field(default_factory=list)
    solar_by_year: dict[int, str] = field(default_factory=dict)  # UTC year -> source name
    regularise: dict[str, int] = field(default_factory=dict)
    warnings: list[HistoryWarning] = field(default_factory=list)
    # T32: the licence check of the delivered period (LST hours per variable, once per hour).
    # ``licence_switched``: the station run was changed to reanalysis mode for licensing, and
    # ``licence_restricted`` holds the hours that caused it; ``licence_excluded`` holds the
    # source-357 hours dropped at a station that stayed in station mode.
    licence_non_us: bool = False
    licence_switched: bool = False
    licence_restricted: dict[str, int] = field(default_factory=dict)
    licence_excluded: dict[str, int] = field(default_factory=dict)

    def warning_codes(self) -> list[str]:
        return [w.code for w in self.warnings]


@dataclass
class History:
    """Hourly data on the LST grid plus how it was made."""

    site: Site
    data: HourlyData
    stats: HistoryStats


class _Progress:
    """Monotonic progress over weighted stages."""

    def __init__(self, fn: ProgressFn | None) -> None:
        self._fn = fn
        self._last = 0.0

    def __call__(self, stage: str, fraction: float) -> None:
        fraction = min(1.0, max(self._last, fraction))
        self._last = fraction
        if self._fn is not None:
            self._fn(stage, fraction)

    def span(self, stage: str, lo: float, hi: float, done: float, total: int) -> None:
        self(stage, lo + (hi - lo) * (done / total if total else 1.0))


# progress budget: (low, high) of each step
_P_STATION = (0.00, 0.35)
_P_REGULARISE = (0.35, 0.40)
_P_SOLAR = (0.40, 0.55)
_P_QC = (0.55, 0.65)
_P_ERA5 = (0.65, 0.80)
_P_FILL = (0.80, 0.90)
_P_DERIVE = (0.90, 1.00)


def build_history(
    site: Site,
    years: range,
    mode: Mode,
    registry: SourceRegistry,
    options: ProcessingOptions | None = None,
    progress: ProgressFn | None = None,
    period: tuple[date, date] | None = None,
) -> History:
    """Build the hourly history of ``site`` for the LST ``years`` (see the module docstring).

    ``period`` (LST first and last day, inclusive) is the part of ``years`` that will be
    delivered; the licence check of station mode looks only at it (default: all of ``years``).
    A non-US station with a restricted value in it is switched to reanalysis mode:
    ``History.stats.mode`` then says ``reanalysis``.
    """
    if mode not in ("station", "reanalysis"):
        raise ValueError(f"mode must be 'station' or 'reanalysis', got {mode!r}")
    if len(years) == 0 or years.step != 1:
        raise ValueError("years must be a non-empty range with step 1")
    opts = options or ProcessingOptions()
    prog = _Progress(progress)
    prog("fetch", 0.0)
    run = _Run(site, years, mode, registry, opts, prog, period)
    return run.execute()


class _Run:
    def __init__(
        self,
        site: Site,
        years: range,
        mode: Mode,
        registry: SourceRegistry,
        opts: ProcessingOptions,
        prog: _Progress,
        period: tuple[date, date] | None = None,
    ) -> None:
        self.period = period
        self.site = site
        self.years = years
        self.mode = mode
        self.registry = registry
        self.opts = opts
        self.prog = prog
        self.tz = site.tz_offset_h
        self.grid = timegrid.lst_grid(f"{years[0]}-01-01", f"{years[-1]}-12-31", self.tz)
        self.uses: dict[str, SourceUse] = {}
        self.warnings: list[HistoryWarning] = []
        self._era5: pd.DataFrame | None = None
        self._solar_by_year: dict[int, str] = {}
        self._licence = PeriodCheck(non_us=False)
        self._licence_switched = False

    # ------------------------------------------------------------------ helpers
    def _use(self, adapter: SourceAdapter, role: str) -> SourceUse:
        key = f"{adapter.name}:{role}"
        if key not in self.uses:
            self.uses[key] = SourceUse(
                name=adapter.name,
                role=role,
                kind=str(adapter.kind),
                licence=adapter.licence,
                attribution=adapter.attribution,
                citation=adapter.citation,
            )
        return self.uses[key]

    def _warn(self, code: str, message: str) -> None:
        if not any(w.code == code and w.message == message for w in self.warnings):
            self.warnings.append(HistoryWarning(code, message))

    def _fetch_years(
        self,
        adapter: SourceAdapter,
        role: str,
        wanted: list[int],
        variables: frozenset[str],
        span: tuple[float, float],
        *,
        tolerate: bool = False,
    ) -> tuple[list[SourceData], list[int]]:
        """Fetch ``wanted`` UTC years the adapter covers; returns (data, failed years).

        Years outside ``available_years`` are skipped (and listed as failed). With ``tolerate``
        a ``SourceUnavailable`` marks that year failed; otherwise every error propagates.
        """
        avail = adapter.available_years(self.site)
        use = self._use(adapter, role)
        out: list[SourceData] = []
        failed: list[int] = []
        batch = getattr(adapter, "fetch_years", None)  # ERA5 only: one CDS request per run
        if batch is not None:
            ok = [y for y in wanted if avail is not None and y in avail]
            failed.extend(y for y in wanted if y not in ok)

            def on_batch(done: float, total: int, note: str | None) -> None:
                # coarse: a request in flight counts half its years and names itself in the
                # stage text; the bar moves when the request is sent and when it returns
                stage = f"fetch: {note}" if note else "fetch"
                self.prog.span(stage, span[0], span[1], done, total)

            try:
                got = batch(self.site, ok, variables, on_batch)
            except SourceUnavailable as exc:
                if not tolerate:
                    raise
                log.warning("%s: years %s unavailable: %s", adapter.name, ok, exc)
                failed.extend(ok)
            else:
                for year in ok:
                    out.append(got[year])
                    use.years.append(year)
                    use.meta.append(dict(got[year].meta))
            self.prog.span("fetch", span[0], span[1], 1, 1)
            use.failed_years.extend(failed)
            return out, failed
        for i, year in enumerate(wanted):
            if avail is None or year not in avail:
                failed.append(year)
            else:
                try:
                    data = adapter.fetch_year(self.site, year, variables)
                except SourceUnavailable as exc:
                    if not tolerate:
                        raise
                    log.warning("%s: year %s unavailable: %s", adapter.name, year, exc)
                    failed.append(year)
                else:
                    out.append(data)
                    use.years.append(year)
                    use.meta.append(dict(data.meta))
            self.prog.span("fetch", span[0], span[1], i + 1, len(wanted))
        use.failed_years.extend(failed)
        return out, failed

    def _align_to_hourly(self, datas: list[SourceData], columns: list[str]) -> pd.DataFrame:
        frame = concat_years([d.frame for d in datas])
        return align_gridded(frame, self.grid, columns)

    def _gridded_data(self, aligned: pd.DataFrame, source: str) -> HourlyData:
        data = HourlyData.empty(self.grid, tuple(aligned.columns))
        data.values.loc[:, :] = aligned.to_numpy()
        flags = np.where(aligned.notna().to_numpy(), Flag.SOURCE_GRIDDED, Flag.MISSING)
        data.flags.loc[:, :] = flags.astype(np.uint8)
        data.flags = data.flags.astype(np.uint8)
        for col in aligned.columns:
            if aligned[col].notna().any():
                data.sources[col] = source
        return data

    # ------------------------------------------------------------------ ERA5
    def _era5_variables(self) -> frozenset[str]:
        wanted = set(BIAS_KIND) | {v.GHI}  # not HORIZ_IR: derive computes it (D13)
        return frozenset(self.registry.reanalysis.variables & wanted)

    def _era5_frame(self, role: str) -> pd.DataFrame:
        """All ERA5 columns needed, fetched once (``valid_time`` years, D10a)."""
        if self._era5 is None:
            self.registry.require_reanalysis()
            adapter = self.registry.reanalysis
            wanted = timegrid.utc_years_needed(self.years, self.tz, keyed_by="valid_time")
            datas, _ = self._fetch_years(
                adapter, role, wanted, self._era5_variables(), _P_ERA5, tolerate=False
            )
            self._era5 = concat_years([d.frame for d in datas])
        return self._era5

    # ------------------------------------------------------------------ steps
    def execute(self) -> History:
        site, prog = self.site, self.prog
        reg_stats: dict[str, int] = {}
        if self.mode == "station" and station_mode_blocked(site.station_id):
            # v1: no non-US GHCNh data at all; nothing is fetched from the station source
            self._licence = PeriodCheck(non_us=True, station_mode_blocked=True)
            data = self._switch_to_reanalysis()
        elif self.mode == "station":
            reports = self._station_reports()
            self._licence = check_period(reports, self.grid, self._period_mask(), site.station_id)
            if self._licence.needs_reanalysis:
                data = self._switch_to_reanalysis()
            else:
                data = self._station_base(reports, reg_stats)
        else:
            data = self._reanalysis_base()
        data = self._add_solar(data)

        prog("qc", _P_QC[0])
        data, qc_stats = qc(data, site, self.opts.qc)
        prog("qc", _P_QC[1])

        era5_for_fill: pd.DataFrame | None = None
        unfilled: list[str] = []
        if self.mode == "station":
            core_gap, soft_gaps = self._gap_columns(data)
            if core_gap:
                era5 = self._era5_frame("gap-fill")
            elif soft_gaps:
                try:
                    era5 = self._era5_frame("gap-fill")
                except CredentialsMissing:
                    era5 = None
                    unfilled = soft_gaps
            else:
                era5 = None
            if era5 is not None:
                columns = [c for c in BIAS_KIND if c in era5.columns]
                era5_for_fill = align_gridded(era5, self.grid, columns)
        prog("fill", _P_FILL[0])
        data, fill_stats = fill_gaps(
            data,
            era5_for_fill,
            self.tz,
            short_gap_hours=self.opts.short_gap_hours,
            max_fill_share=self.opts.max_fill_share,
        )
        for col in unfilled:
            n = int((data.flags[col] == Flag.MISSING).sum())
            if n:
                tail = (
                    "were set to the default sky cover" if col == v.TOTAL_SKY else "stayed MISSING"
                )
                self._warn(
                    GAPS_UNFILLED,
                    f"{col}: {n} hour(s) {tail}, because no ERA5 key is configured to fill "
                    "long gaps.",
                )
        if self.mode == "station" and (data.flags == Flag.FILLED_REANALYSIS).any().any():
            era5_name = self.registry.reanalysis.name
            for col in data.flags.columns[(data.flags == Flag.FILLED_REANALYSIS).any()]:
                data.sources.setdefault(col, era5_name)
        for w in fill_stats.warnings:
            self._warn(w.code, w.message)
        prog("fill", _P_FILL[1])

        prog("derive", _P_DERIVE[0])
        data = derive(data, site)
        if self.mode == "reanalysis":
            self._warn(
                REANALYSIS_SMOOTHS,
                "Reanalysis data smooth local extremes; design-day values may be less extreme.",
            )
        stats = HistoryStats(
            mode=self.mode,
            years=list(self.years),
            qc_counts=qc_stats.counts,
            fill_counts=fill_stats.counts,
            flag_counts=data.fill_counts(self.tz),
            excluded_months=list(fill_stats.excluded_months),
            month_shares=dict(fill_stats.month_shares),
            bias_models=dict(fill_stats.bias_models),
            sources=list(self.uses.values()),
            solar_by_year=self._solar_by_year,
            regularise=reg_stats,
            warnings=self.warnings,
            licence_non_us=self._licence.non_us,
            licence_switched=self._licence_switched,
            licence_restricted=dict(self._licence.restricted),
            licence_excluded=dict(self._licence.excluded),
        )
        prog("derive", 1.0)
        return History(site=site, data=data, stats=stats)

    def _period_mask(self) -> np.ndarray | None:
        """Bool per grid hour: the hour belongs to the delivered period (LST days)."""
        if self.period is None:
            return None
        year, month, day, _ = timegrid.epw_fields(self.grid, self.tz)
        ymd = year * 10000 + month * 100 + day
        first, last = (d.year * 10000 + d.month * 100 + d.day for d in self.period)
        return (ymd >= first) & (ymd <= last)

    def _station_reports(self) -> pd.DataFrame:
        """The raw GHCNh reports of the fetched UTC years, with their source-code columns."""
        adapter = self.registry.station
        wanted = timegrid.utc_years_needed(
            self.years, self.tz, keyed_by="valid_time", margin_h=_GHCNH_MARGIN_H
        )
        datas, _ = self._fetch_years(adapter, "station", wanted, adapter.variables, _P_STATION)
        frames = [d.frame for d in datas]
        return (
            pd.concat(frames, ignore_index=True)
            if frames
            else ghcnh_mod.empty_frame(adapter.variables)
        )

    def _station_base(self, reports: pd.DataFrame, reg_stats: dict[str, int]) -> HourlyData:
        adapter = self.registry.station
        self.prog("regularise", _P_REGULARISE[0])
        code_cols = [c for c in reports.columns if c.endswith(ghcnh_mod.SOURCE_CODE_SUFFIX)]
        # T32: nothing restricted in the delivered period. Source 357 (and restricted values
        # outside the period) are removed; the codes are then dropped.
        self._warn_357(self._licence)
        cleaned = remove_restricted(reports, self.site.station_id)
        core_removed = sum(
            int((reports[c].notna() & cleaned[c].isna()).sum())
            for c in CORE_VARIABLES
            if c in reports.columns and c in cleaned.columns
        )
        reports = cleaned.drop(columns=code_cols)
        reg = regularise(reports, self.grid, source=adapter.name)
        reg_stats["duplicates_dropped"] = int(reg.duplicates_dropped)
        reg_stats["multi_report_hours"] = int(reg.multi_report_hours)
        self.prog("regularise", _P_REGULARISE[1])
        data = _ensure_columns(reg.data, (*CORE_VARIABLES, v.WIND_DIR, v.TOTAL_SKY, v.PRECIP))
        # D11: fail now, before any other source is called, if ERA5 will be needed.
        core_gap = self._gap_columns(data)[0]
        if core_gap or self._solar_needs_era5():
            try:
                self.registry.require_reanalysis()
            except CredentialsMissing as exc:
                # the licensing reason only when removal could have caused the ERA5 need
                if not (core_gap and core_removed):
                    raise
                plural = "" if core_removed == 1 else "s"
                raise CredentialsMissing(
                    f"Reason: data licensing removed {core_removed} value{plural} of core "
                    "variables at this station (source 357, or restricted sources outside the "
                    "delivered period), and the gaps left need ERA5. No restricted value was "
                    "used."
                ) from exc
        return data

    def _switch_to_reanalysis(self) -> HourlyData:
        """Licensing: the whole station run becomes a reanalysis run (no partial files, T32)."""
        counts = ", ".join(f"{var} {n}" for var, n in sorted(self._licence.restricted.items()))
        station = self.site.station_id or self.site.name
        reason = (
            f"Station {station} was switched to reanalysis mode (ERA5 and NASA POWER) because of "
            "data licensing: this version uses no GHCNh observations from stations outside the "
            "US. No observation of the station was used."
            if self._licence.station_mode_blocked
            else f"Station {station} was switched to reanalysis mode (ERA5 and NASA POWER) "
            "because of data licensing: in the delivered period it has observation values from "
            f"GHCNh sources whose licence does not allow use here. Hours per variable: {counts}. "
            "No observation of the station was used."
        )
        self.mode = "reanalysis"
        self._licence_switched = True
        # the station's observations were fetched but not used: no GHCNh source entry
        self.uses.pop(f"{self.registry.station.name}:station", None)
        try:
            self.registry.require_reanalysis()
        except CredentialsMissing as exc:
            raise CredentialsMissing(reason) from exc
        self._warn(LICENCE_SWITCHED, reason)
        return self._reanalysis_base()

    def _warn_357(self, check: PeriodCheck) -> None:
        if not check.excluded:
            return
        counts = ", ".join(f"{var} {n}" for var, n in sorted(check.excluded.items()))
        self._warn(
            LICENCE_357,
            "Observation values from GHCNh source 357 (CC BY-NC, not allowed) were not used and "
            f"were handled as gaps under the normal gap rules. Hours per variable: {counts}.",
        )

    def _reanalysis_base(self) -> HourlyData:
        self.registry.require_reanalysis()
        adapter = self.registry.reanalysis
        wanted = timegrid.utc_years_needed(self.years, self.tz, keyed_by="valid_time")
        datas, _ = self._fetch_years(
            adapter, "reanalysis", wanted, self._era5_variables(), _P_STATION
        )
        frame = concat_years([d.frame for d in datas])
        self._era5 = frame
        columns = [c for c in v.ALL_VARIABLES if c in frame and c != v.HORIZ_IR]
        aligned = align_gridded(frame, self.grid, columns)
        return self._gridded_data(aligned, adapter.name)

    # ---------------------------------------------------------------- need checks
    def _gap_columns(self, data: HourlyData) -> tuple[bool, list[str]]:
        """``(core_gap, other_columns)``: where interpolation cannot close a gap (PLAN §3.4, D11).

        ``core_gap`` is a long gap in a core variable (ERA5 mandatory). ``other_columns`` are
        the other reanalysis-provided ``BIAS_KIND`` columns with a long gap (ERA5 wanted).
        """
        limit = self.opts.short_gap_hours
        provided = self.registry.reanalysis.variables
        core_gap = False
        other: list[str] = []
        for col in BIAS_KIND:
            if col not in data.values.columns:
                continue
            nan = data.values[col].isna().to_numpy()
            if not nan.any():
                continue
            if col == v.PRESSURE and nan.all():
                continue  # pressure absent altogether is modelled from elevation by derive
            if not _has_long_gap(nan, limit):
                continue
            if col in CORE_VARIABLES:
                core_gap = True
            elif col in provided:
                other.append(col)
        return core_gap, other

    def _solar_years(self) -> list[int]:
        return timegrid.utc_years_needed(self.years, self.tz, keyed_by="interval_start")

    def _solar_needs_era5(self) -> bool:
        avail = self.registry.solar.available_years(self.site)
        return any(avail is None or y not in avail for y in self._solar_years())

    # ---------------------------------------------------------------- solar
    def _add_solar(self, data: HourlyData) -> HourlyData:
        adapter = self.registry.solar
        wanted = self._solar_years()
        datas, failed = self._fetch_years(
            adapter, "solar", wanted, adapter.variables, _P_SOLAR, tolerate=True
        )
        self._solar_by_year.update({y: adapter.name for y in wanted if y not in failed})
        power = self._align_to_hourly(datas, list(_SOLAR))
        # a grid hour belongs to the POWER file of the year its interval starts in
        start_year = (self.grid - pd.Timedelta(hours=1)).year.to_numpy()
        fallback_hours = np.isin(start_year, failed)
        fb_name = self.registry.solar_fallback.name
        era5_ghi = pd.Series(np.nan, index=self.grid)
        if failed:
            if self.mode == "station":
                era5 = self._era5_frame("solar-fallback")
                era5_ghi = align_gridded(era5, self.grid, [v.GHI]).get(v.GHI, era5_ghi)
            self._solar_by_year.update({y: fb_name for y in failed})
            self._warn(
                SOLAR_FALLBACK,
                f"POWER solar unavailable for UTC year(s) {sorted(failed)}; used {fb_name} "
                "solar radiation instead.",
            )
        values = data.values.copy()
        flags = data.flags.copy()
        qcf = data.qc_failed.copy()
        sources = dict(data.sources)
        for col in _SOLAR:
            from_power = power[col] if col in power else pd.Series(np.nan, index=self.grid)
            if self.mode == "reanalysis":
                other = values[col] if col in values else pd.Series(np.nan, index=self.grid)
            else:
                other = era5_ghi.where(fallback_hours) if col == v.GHI else from_power * np.nan
            series = from_power.where(from_power.notna(), other)
            values[col] = series.to_numpy()
            ok = series.notna().to_numpy()
            flags[col] = np.where(ok, Flag.SOURCE_GRIDDED, Flag.MISSING).astype(np.uint8)
            qcf[col] = False
            names = []
            if from_power.notna().any():
                names.append(adapter.name)
            if (ok & ~from_power.notna().to_numpy()).any():
                names.append(fb_name)
            if names:
                sources[col] = "+".join(names)
        n_missing = int(values[v.GHI].isna().sum())
        if n_missing:
            self._warn(
                GAPS_UNFILLED,
                f"{v.GHI}: {n_missing} hour(s) have no solar value and were not filled.",
            )
        return HourlyData(
            values=values, flags=flags.astype(np.uint8), sources=sources, qc_failed=qcf
        )


def _has_long_gap(nan: np.ndarray, limit: int) -> bool:
    """True when a NaN run is longer than ``limit`` hours or touches either end of the series."""
    if not nan.any():
        return False
    padded = np.concatenate(([False], nan, [False])).astype(np.int8)
    edges = np.diff(padded)
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    lengths = ends - starts
    touches = (starts == 0) | (ends == len(nan))
    return bool(((lengths > limit) | touches).any())


def _ensure_columns(data: HourlyData, columns: tuple[str, ...]) -> HourlyData:
    """Add the missing ``columns`` as all-NaN, MISSING, QC-clean."""
    absent = [c for c in columns if c not in data.values.columns]
    if not absent:
        return data
    values = data.values.copy()
    flags = data.flags.copy()
    qcf = data.qc_failed.copy()
    for col in absent:
        values[col] = np.nan
        flags[col] = np.uint8(Flag.MISSING)
        qcf[col] = False
    return HourlyData(
        values=values, flags=flags.astype(np.uint8), sources=dict(data.sources), qc_failed=qcf
    )
