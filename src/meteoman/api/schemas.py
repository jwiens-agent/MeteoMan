"""Request and response models of the HTTP API (PLAN T26).

``JobRequest`` is validated here (pydantic) and stored verbatim as ``JobRequest.model_dump(
mode="json")`` (report contract item 1). Checks that need the clock or the station catalog
(data latency, unknown station, unknown upload) live in the routes.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from meteoman.tmy.method import InvalidTmyConfig, TmyConfig

__all__ = [
    "AMY_MAX_YEARS",
    "DDY_MAX_YEARS",
    "TMY_MAX_YEARS",
    "TMY_MIN_YEARS",
    "DDY_MIN_YEARS",
    "ConfigOut",
    "DatePeriod",
    "FileOut",
    "JobCreated",
    "JobOptions",
    "JobRequest",
    "JobStatus",
    "NearbyOut",
    "PointLocation",
    "StationDetailOut",
    "StationLocation",
    "StationOut",
    "UploadOut",
    "WarningOut",
    "YearPeriod",
]

AMY_MAX_YEARS = 30
TMY_MAX_YEARS = 40
DDY_MAX_YEARS = 40
TMY_MIN_YEARS = 3
DDY_MIN_YEARS = 3  # same rule as the TMY (the UI uses limits.tmy_min_years for both)
MIN_YEAR = 1900
MAX_YEAR = 2100

Product = Literal["amy", "tmy", "ddy", "ddy_upload"]
JobStateName = Literal["queued", "running", "succeeded", "failed", "expired"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- request ---------------------------------------------------------------------------------


class StationLocation(_Strict):
    """A GHCNh station (station mode, or reanalysis at the station's coordinates)."""

    station_id: Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9]+$")]


class PointLocation(_Strict):
    """A free point (reanalysis mode)."""

    lat: Annotated[float, Field(ge=-90, le=90)]
    lon: Annotated[float, Field(ge=-180, le=180)]
    elevation_m: Annotated[float, Field(ge=-500, le=9000)] | None = None
    tz_offset_h: Annotated[float, Field(ge=-12, le=14)] | None = None
    name: Annotated[str, Field(max_length=100)] | None = None


class DatePeriod(_Strict):
    """AMY: first and last day (local standard time), inclusive."""

    start: date
    end: date


class YearPeriod(_Strict):
    """TMY and DDY: first and last calendar year of the source data, inclusive."""

    start_year: Annotated[int, Field(ge=MIN_YEAR, le=MAX_YEAR)]
    end_year: Annotated[int, Field(ge=MIN_YEAR, le=MAX_YEAR)]


def _percentiles(values: list[float] | None) -> list[float] | None:
    if values is None:
        return None
    if not all(math.isfinite(p) and 0 < p < 100 for p in values):
        raise ValueError("percentiles must be numbers between 0 and 100 (exclusive)")
    if len(set(values)) != len(values):
        raise ValueError("percentiles must not repeat")
    return values


class JobOptions(_Strict):
    """Optional processing options; a missing value means the documented default."""

    short_gap_hours: Annotated[int, Field(ge=0, le=168)] | None = None
    max_fill_share: Annotated[float, Field(ge=0, le=1)] | None = None
    tmy_weights: dict[str, float] | None = None
    cooling_percentiles: Annotated[list[float], Field(min_length=1, max_length=12)] | None = None
    heating_percentiles: Annotated[list[float], Field(min_length=1, max_length=12)] | None = None
    clearness: Annotated[float, Field(ge=0, le=1.2)] | None = None

    @field_validator("cooling_percentiles", "heating_percentiles")
    @classmethod
    def _check_percentiles(cls, v: list[float] | None) -> list[float] | None:
        return _percentiles(v)

    @field_validator("tmy_weights")
    @classmethod
    def _check_weights(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        if v is None:
            return None
        try:
            TmyConfig(weights=v)
        except (InvalidTmyConfig, TypeError, ValueError) as exc:
            raise ValueError(str(exc)) from None
        return v


class JobRequest(_Strict):
    """What ``POST /api/jobs`` accepts (PLAN T26)."""

    product: Product
    location: StationLocation | PointLocation | None = None
    mode: Literal["station", "reanalysis"] | None = None
    period: DatePeriod | YearPeriod | None = None
    upload_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None = None
    options: JobOptions | None = None

    @model_validator(mode="after")
    def _check(self) -> JobRequest:
        if self.product == "ddy_upload":
            if self.upload_id is None:
                raise ValueError("upload_id is required for product 'ddy_upload'")
            if self.location is not None or self.period is not None or self.mode is not None:
                raise ValueError("ddy_upload takes only upload_id and options")
            return self
        if self.upload_id is not None:
            raise ValueError("upload_id applies only to product 'ddy_upload'")
        if self.location is None:
            raise ValueError("location is required")
        if self.period is None:
            raise ValueError("period is required")
        if self.mode == "station" and not isinstance(self.location, StationLocation):
            raise ValueError("station mode needs location.station_id")
        if self.product == "amy":
            if not isinstance(self.period, DatePeriod):
                raise ValueError("an AMY period is {start, end} (dates)")
            if self.period.end < self.period.start:
                end, start = self.period.end, self.period.start
                raise ValueError(f"period end {end} is before start {start}")
            n = self.period.end.year - self.period.start.year + 1
            if n > AMY_MAX_YEARS:
                raise ValueError(f"an AMY request covers at most {AMY_MAX_YEARS} calendar years")
            if self.period.start.year < MIN_YEAR:
                raise ValueError(f"period starts before {MIN_YEAR}")
            return self
        if not isinstance(self.period, YearPeriod):
            raise ValueError(f"a {self.product.upper()} period is {{start_year, end_year}}")
        first, last = self.period.start_year, self.period.end_year
        if last < first:
            raise ValueError(f"period end_year {last} is before start_year {first}")
        n = last - first + 1
        limit = TMY_MAX_YEARS if self.product == "tmy" else DDY_MAX_YEARS
        if n > limit:
            raise ValueError(f"a {self.product.upper()} request covers at most {limit} years")
        if self.product == "tmy" and n < TMY_MIN_YEARS:
            raise ValueError(
                f"A typical year needs at least {TMY_MIN_YEARS} years of data; the range "
                f"{first}-{last} has {n}. Choose a longer range."
            )
        if self.product == "ddy" and n < DDY_MIN_YEARS:
            raise ValueError(
                f"A DDY needs at least {DDY_MIN_YEARS} years of data; the range "
                f"{first}-{last} has {n}. Choose a longer range."
            )
        return self

    def effective_mode(self) -> Literal["station", "reanalysis"] | None:
        """The mode after defaulting (``None`` for ``ddy_upload``)."""
        if self.product == "ddy_upload":
            return None
        if self.mode is not None:
            return self.mode
        return "station" if isinstance(self.location, StationLocation) else "reanalysis"

    def last_day(self) -> date | None:
        """The last day the request needs data for."""
        if isinstance(self.period, DatePeriod):
            return self.period.end
        if isinstance(self.period, YearPeriod):
            return date(self.period.end_year, 12, 31)
        return None


# --- responses -------------------------------------------------------------------------------


class JobCreated(BaseModel):
    job_id: str


class WarningOut(BaseModel):
    code: str
    message: str


class FileOut(BaseModel):
    name: str
    size_bytes: int


class JobStatus(BaseModel):
    job_id: str
    product: str
    state: JobStateName
    stage: str | None = None
    progress: float
    error: str | None = None
    warnings: list[WarningOut] = []
    created: datetime | None = None
    started: datetime | None = None
    finished: datetime | None = None
    expires: datetime | None = None
    files: list[FileOut] = []


class StationOut(BaseModel):
    id: str
    name: str
    lat: float
    lon: float
    elevation_m: float | None = None
    state: str | None = None
    country: str
    iso_code: str | None = None
    wmo_id: str | None = None
    icao: str | None = None
    por_start: int | None = None
    por_end: int | None = None
    mean_completeness: float | None = None
    # T32 UI hint: "may_use_reanalysis" for a station outside the US (the run may be switched
    # to reanalysis mode because of data licensing); the decision is made per run, by source code.
    # v1: "reanalysis_only" for a non-US station (it always runs on reanalysis, for licensing).
    licence_hint: Literal["observed", "may_use_reanalysis", "reanalysis_only"] | None = None


class StationDetailOut(StationOut):
    completeness_by_year: dict[str, float]


class NearbyOut(BaseModel):
    station: StationOut
    distance_km: float


class UploadSite(BaseModel):
    name: str
    country: str
    lat: float
    lon: float
    elevation_m: float
    tz_offset_h: float
    wmo: str


class TypicalOut(BaseModel):
    is_typical: bool
    reasons: list[str]


class UploadOut(BaseModel):
    upload_id: str
    site: UploadSite
    years: list[int]
    typical: TypicalOut


class SourceOut(BaseModel):
    role: Literal["station", "reanalysis", "solar"]
    name: str
    configured: bool


class DefaultsOut(BaseModel):
    short_gap_hours: int
    max_fill_share: float
    tmy_weights: dict[str, float]
    cooling_percentiles: list[float]
    heating_percentiles: list[float]
    clearness: float


class LimitsOut(BaseModel):
    amy_max_years: int
    tmy_min_years: int
    tmy_max_years: int
    ddy_max_years: int
    upload_max_bytes: int


class CcByProviderOut(BaseModel):
    code: int
    name: str


class ConfigOut(BaseModel):
    tile_url: str
    tile_attribution: str
    fake_sources: bool
    cds_configured: bool
    sources: list[SourceOut]
    defaults: DefaultsOut
    limits: LimitsOut
    # T32: the GHCNh providers whose CC BY data a non-US station run may use (attribution).
    cc_by_providers: list[CcByProviderOut] = []
