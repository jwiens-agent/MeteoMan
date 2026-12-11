"""Attribution and citation texts, one entry per source (PLAN T19; docs/DATA_LICENSING.md).

The texts are data: change an entry here and both renderings follow. Quoted from
docs/DATA_LICENSING.md: the ERA5, NASA POWER and OpenStreetMap attribution texts and the GHCNh
citation. Composed here: the GHCNh and timezonefinder notices and all licence labels. The
licence labels carry no internal document references; those stay in comments and ``todo``.
Placeholders in braces are filled by
:func:`attribution_text`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Attribution:
    key: str
    name: str
    licence: str
    notice: str  # attribution / acknowledgement text; may hold {placeholders}
    citation: str  # citation text; may hold {placeholders}
    url: str
    todo: str = (
        ""  # open licensing point (docs/DATA_LICENSING.md §8), not rendered as a licence term
    )


SOURCES: dict[str, Attribution] = {
    "ghcnh": Attribution(
        key="ghcnh",
        name="NOAA NCEI Global Historical Climatology Network hourly (GHCNh)",
        licence="CC0-1.0 (NOAA waiver)",
        notice="Data from NOAA National Centers for Environmental Information (NCEI), GHCNh.",
        citation=(
            "Menne, M. J., et al., 2023. Global Historical Climatology Network-Hourly (GHCNh). "
            "{subset}. NOAA National Centers for Environmental Information. "
            "doi:10.25921/jp3d-3v19. {accessed}. https://doi.org/10.25921/jp3d-3v19"
        ),
        url="https://doi.org/10.25921/jp3d-3v19",
        # TODO(DATA_LICENSING §8 #1, #2, #3, #7): non-US / WMO Res. 40 stations, source 357 and
        # the written NCEI reply are undecided; per-provider CC BY attribution is T32.
        todo="Non-US / Res. 40 station data: open owner decision, DATA_LICENSING §8 #1.",
    ),
    "era5": Attribution(
        key="era5",
        name="ERA5 hourly time-series data on single levels (Copernicus Climate Change Service)",
        licence="CC-BY (CDS catalogue); Licence to use Copernicus Products",
        notice="Contains modified Copernicus Climate Change Service information {year}",
        citation=(
            "Hersbach et al., 2023. ERA5 hourly time-series data on single levels from 1940 to "
            "present. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). "
            "doi:10.24381/1cf1ad76"
        ),
        url="https://doi.org/10.24381/1cf1ad76",
        # TODO(DATA_LICENSING §3 item 4): the dataset's own "how to cite" text is unverified.
        todo="Citation text to confirm on the CDS Citation tab (DATA_LICENSING §3 item 4).",
    ),
    "power": Attribution(
        key="power",
        name="NASA POWER (Prediction Of Worldwide Energy Resources), hourly",
        licence="No use restriction; citation requested",
        notice=(
            "The data was obtained from National Aeronautics and Space Administration (NASA) "
            "Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project "
            "funded through the NASA Earth Science Division."
        ),
        citation=(
            "The data was obtained from the POWER Project's Hourly {version} version on {date}."
        ),
        url="https://power.larc.nasa.gov/docs/referencing/",
    ),
    "timezonefinder": Attribution(
        key="timezonefinder",
        name="timezonefinder (library MIT; boundary data ODbL)",
        licence="Open Database License (ODbL) v1.0 (data)",
        notice=(
            "Time zones from timezonefinder; boundary data licensed under the Open Database "
            "License (ODbL) v1.0, derived from OpenStreetMap contributors."
        ),
        citation="",
        url="https://github.com/jannikmi/timezonefinder",
        # TODO(DATA_LICENSING §8 #6): ODbL data in a public image needs review.
        todo="Shipping the ODbL data in a public image needs review (DATA_LICENSING §8 #6).",
    ),
    "osm": Attribution(
        key="osm",
        name="OpenStreetMap (map picker)",
        licence="Open Database License (ODbL) v1.0",
        notice="© OpenStreetMap contributors",
        citation="",
        url="https://www.openstreetmap.org/copyright",
        todo="Tile traffic limits and a commercial tile provider: DATA_LICENSING §8 #6.",
    ),
}


def attribution_text(key: str, **values: str) -> str:
    """Notice text for source ``key`` with placeholders filled from ``values``.

    Unfilled placeholders are left visible, never invented.
    """
    return _fill(SOURCES[key].notice, values)


CC_BY_LICENCE = "CC BY 4.0"
CC_BY_URI = "https://creativecommons.org/licenses/by/4.0/"
CC_BY_MODIFIED = (
    "the data were modified: converted to hourly values on a local-standard-time grid, "
    "quality-controlled, gap-filled and written to EPW"
)


def cc_by_provider_notice(code: int, name: str) -> str:
    """One CC BY notice: provider, licence name and URI, and that the data were modified.

    CC BY 4.0 section 3(a) asks for the creator, a licence notice with its URI, and an
    indication that the material was modified.
    """
    return (
        f"{name} (GHCNh source code {code}): licensed {CC_BY_LICENCE} ({CC_BY_URI}); "
        f"{CC_BY_MODIFIED}."
    )


def cc_by_notice(providers: Sequence[tuple[int, str]]) -> str:
    """Attribution text for the CC BY providers of GHCNh source codes (DATA_LICENSING §6).

    Used for stations outside the US that stay in station mode. Each provider gets its own
    notice (:func:`cc_by_provider_notice`).
    """
    if not providers:
        return ""
    return "Observations from CC BY providers: " + " ".join(
        cc_by_provider_notice(code, name) for code, name in providers
    )


def citation_text(key: str, **values: str) -> str:
    """Citation text for source ``key`` (empty for sources without one)."""
    return _fill(SOURCES[key].citation, values)


def _fill(template: str, values: dict[str, str]) -> str:
    # One pass, so a substituted value is never scanned for further placeholders.
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), template)
