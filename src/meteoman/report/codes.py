"""Warning codes and their human messages (PLAN T19, D18).

Every code that a module puts into a report warning ``{code, message}`` must have an entry
here. ``emitted_by`` lists the modules that emit the code today; an empty tuple means the plan
names the code but no module on main emits it yet.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Demo mode (``METEOMAN_FAKE_SOURCES=1``): the marker in every file made from synthetic data.
SYNTHETIC_MARKER = "SYNTHETIC DEMO DATA, not real weather"
SYNTHETIC_CODE = "SYNTHETIC_DEMO_DATA"


@dataclass(frozen=True)
class WarningCode:
    code: str
    message: str  # human explanation of what the code means, shown in the Markdown report
    emitted_by: tuple[str, ...] = ()


_ENTRIES = (
    WarningCode(
        "FILL_UNCORRECTED_REANALYSIS",
        "Gaps in a station series were filled with ERA5 values that could not be bias-corrected "
        "against the station, because too few hours overlapped. Treat the filled values with "
        "extra care.",
        ("meteoman.preprocess.fill",),
    ),
    WarningCode(
        "MONTH_EXCLUDED",
        "A calendar month had too large a share of non-observed hours over the core variables "
        "(dry-bulb, dew point, wind speed, pressure). It is excluded from TMY candidates and "
        "from design-day statistics.",
        ("meteoman.preprocess.fill",),
    ),
    # Named in docs/PLAN.md but not emitted by any module on main yet.
    WarningCode(
        "REANALYSIS_SMOOTHS_EXTREMES",
        "The data come from a reanalysis (ERA5), which smooths local extremes. Design-day "
        "values may be less extreme than at a real station.",
    ),
    WarningCode(
        "SOLAR_FALLBACK_ERA5",
        "NASA POWER solar data were not available for some years, so ERA5 solar radiation was "
        "used instead.",
    ),
    WarningCode(
        "GAPS_UNFILLED",
        "Some hours stayed missing: either a long gap in wind direction, sky cover or "
        "precipitation could not be filled because no ERA5 key is configured (sky cover then "
        "takes its default), or single hours of solar radiation are missing from the NASA POWER "
        "data. The message gives the variable and the number of hours.",
        ("meteoman.pipeline.history",),
    ),
    WarningCode(
        "LICENCE_SWITCHED_TO_REANALYSIS",
        "The station is outside the US and, in the delivered period, has observation values from "
        "GHCNh sources whose licence does not allow use here (not open-access or CC BY). The "
        "whole run was therefore switched to reanalysis mode (ERA5 and NASA POWER), the same as "
        "choosing reanalysis at the station's coordinates; no station value was used and no "
        "file mixes the two. The message gives the number of affected hours per variable.",
        ("meteoman.pipeline.history",),
    ),
    WarningCode(
        "LICENCE_SOURCE_357_DROPPED",
        "Observation values from GHCNh source 357 (CC BY-NC, not allowed) were not used. They "
        "were handled as gaps under the normal gap rules (interpolated, filled from ERA5, or set "
        "to 0 for precipitation). "
        "The message gives the number of hours per variable.",
        ("meteoman.pipeline.history",),
    ),
    WarningCode(
        "FEW_YEARS",
        "The typical year was built from fewer than 10 years of data, so it is less "
        "representative of the long-term climate.",
    ),
    WarningCode(
        "FEW_YEARS_DDY",
        "The design days were built from fewer than 10 usable years of data, so they are less "
        "representative of the long-term climate.",
        ("meteoman.products.ddy",),
    ),
    WarningCode(
        SYNTHETIC_CODE,
        f"{SYNTHETIC_MARKER}. The data come from MeteoMan's built-in demo generator "
        "(METEOMAN_FAKE_SOURCES=1), not from any weather service or reanalysis. Do not use "
        "the files for design, simulation or reporting.",
        ("meteoman.products.common",),
    ),
    WarningCode(
        "TYPICAL_YEAR_INPUT",
        "The uploaded EPW is a typical year, not a measured one. Design-day values derived "
        "from it do not reflect year-to-year extremes.",
    ),
)

CODES: dict[str, WarningCode] = {e.code: e for e in _ENTRIES}


def human_message(code: str) -> str:
    """Human explanation for ``code``; a generic text for a code this module does not know."""
    entry = CODES.get(code)
    return entry.message if entry else f"Unrecognised warning code {code}."
