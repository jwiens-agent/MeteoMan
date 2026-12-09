"""Helper that fills a :class:`SourceInfo` from the attribution table."""

from __future__ import annotations

from meteoman.report.attribution import SOURCES, attribution_text, citation_text
from meteoman.report.model import SourceInfo


def _year_text(years: list[int]) -> str:
    if not years:
        return "[Year]"
    if len(years) == 1:
        return str(years[0])
    return f"{years[0]}\u2013{years[-1]}"


def source_info(
    key: str,
    *,
    years: list[int] | None = None,
    retrieved_utc: str | None = None,
    subset: str | None = None,
    version: str | None = None,
) -> SourceInfo:
    """Build the :class:`SourceInfo` for ``key`` using the texts in ``attribution.SOURCES``.

    ``years``, ``subset`` (GHCNh), ``version`` (POWER) and ``retrieved_utc`` fill the
    placeholders of the texts; values not given stay as visible placeholders.
    """
    entry = SOURCES[key]
    years = sorted(set(years or []))
    values = {
        "year": _year_text(years),
        "subset": subset or "[indicate subset used]",
        "accessed": retrieved_utc[:10] if retrieved_utc else "[access date]",
        "version": version or "2.x.x",
        "date": retrieved_utc[:10].replace("-", "/") if retrieved_utc else "YYYY/MM/DD",
    }
    return SourceInfo(
        key=key,  # type: ignore[arg-type]
        name=entry.name,
        licence=entry.licence,
        attribution=attribution_text(key, **values),
        citation=citation_text(key, **values),
        url=entry.url,
        retrieved_utc=retrieved_utc,
        years=years,
    )
