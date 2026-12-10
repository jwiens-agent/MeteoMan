"""Warning codes and their human messages (PLAN T19, D18).

Every code that a module puts into a report warning ``{code, message}`` must have an entry
here. ``emitted_by`` lists the modules that emit the code today; an empty tuple means the plan
names the code but no module on main emits it yet.
"""

from __future__ import annotations

from dataclasses import dataclass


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
        "LICENCE_VALUES_REPLACED",
        "Some station observations may not be used because of their data licence (non-US values "
        "that are not open-access or CC BY, and source 357 everywhere), so they were replaced by "
        "ERA5 values through the normal gap filling. The message gives the number of replaced "
        "observation values per variable; the Data licensing section of the report has the "
        "split by reason.",
        ("meteoman.pipeline.history",),
    ),
    WarningCode(
        "FEW_YEARS",
        "The typical year was built from fewer than 10 years of data, so it is less "
        "representative of the long-term climate.",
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
