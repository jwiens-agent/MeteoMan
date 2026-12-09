"""Report model (PLAN T19, D18): a pydantic ``Report``, ``schema_version: 1``.

Rendered to JSON (:func:`render_json`) and to Markdown (:mod:`meteoman.report.markdown`).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JobInfo(_Model):
    job_id: str
    product: Literal["amy", "tmy", "ddy", "ddy_upload"]
    created_utc: str  # ISO 8601, UTC
    request: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class SiteInfo(_Model):
    name: str
    lat: float
    lon: float
    elevation_m: float
    tz_offset_h: float
    country: str | None = None
    station_id: str | None = None
    wmo_id: str | None = None


class SourceInfo(_Model):
    """One data source used, with the licence, attribution and citation texts shown to users."""

    key: Literal["ghcnh", "era5", "power", "timezonefinder", "osm"]
    name: str
    licence: str
    attribution: str
    citation: str = ""
    url: str = ""
    retrieved_utc: str | None = None  # ISO 8601 date or time of retrieval
    years: list[int] = Field(default_factory=list)


class SoftwareVersions(_Model):
    meteoman: str
    python: str
    numpy: str
    pandas: str
    pvlib: str
    energyplus_target: str


class QcStat(_Model):
    variable: str
    n_values: int
    n_failed: int


class FillStat(_Model):
    variable: str
    year: int
    month: int = Field(ge=1, le=12)
    interpolated: int = 0
    filled_reanalysis: int = 0


class ExcludedMonth(_Model):
    year: int
    month: int = Field(ge=1, le=12)
    filled_share: float = Field(ge=0, le=1)


class SolarYear(_Model):
    year: int
    source: Literal["power", "era5"]


class SolarSection(_Model):
    years: list[SolarYear] = Field(default_factory=list)
    decomposition_model: str | None = None  # name of the GHI split model, None if not used


class TmyMonth(_Model):
    month: int = Field(ge=1, le=12)
    source_year: int


class TmySection(_Model):
    year_range: tuple[int, int]
    months: list[TmyMonth]
    method: str
    smoothing: str | None = None


class DesignDayEntry(_Model):
    name: str
    kind: str  # e.g. "heating", "cooling"
    percentile: float | None = None
    month: int | None = Field(default=None, ge=1, le=12)
    values: dict[str, float] = Field(default_factory=dict)


class DesignDaySection(_Model):
    year_range: tuple[int, int]
    days: list[DesignDayEntry]


class OutputFile(_Model):
    name: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)


class ReportWarning(_Model):
    code: str
    message: str


class Report(_Model):
    schema_version: Literal[1] = 1
    job: JobInfo
    site: SiteInfo
    mode: Literal["station", "reanalysis"]
    sources: list[SourceInfo]
    software: SoftwareVersions
    qc: list[QcStat] = Field(default_factory=list)
    fill: list[FillStat] = Field(default_factory=list)
    excluded_months: list[ExcludedMonth] = Field(default_factory=list)
    solar: SolarSection = Field(default_factory=SolarSection)
    tmy: TmySection | None = None
    design_days: DesignDaySection | None = None
    outputs: list[OutputFile] = Field(default_factory=list)
    warnings: list[ReportWarning] = Field(default_factory=list)


def render_json(report: Report) -> str:
    """The JSON rendering: indented, key order as declared, trailing newline."""
    return report.model_dump_json(indent=2) + "\n"
