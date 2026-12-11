"""Markdown rendering of a :class:`Report` (PLAN T19, D18); same report gives the same text."""

from __future__ import annotations

import json
from collections import defaultdict

from meteoman.report.attribution import cc_by_provider_notice
from meteoman.report.codes import SYNTHETIC_CODE, SYNTHETIC_MARKER, human_message
from meteoman.report.model import Report

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_PRODUCTS = {
    "amy": "Actual meteorological year (AMY)",
    "tmy": "Typical meteorological year (TMY)",
    "ddy": "Design days (DDY)",
    "ddy_upload": "Design days from an uploaded EPW (DDY)",
}


def _scalar(v: object) -> str:
    """Scalars as plain text, lists and objects as compact JSON."""
    if isinstance(v, (list, dict)):
        return json.dumps(v, sort_keys=True, ensure_ascii=False)
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _cell(text: str) -> str:
    """Make text safe for one table cell: escape pipes, collapse newlines."""
    return " ".join(text.split()).replace("|", "\\|")


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    rows = [[_cell(c) for c in row] for row in rows]
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def render_markdown(report: Report) -> str:
    r = report
    out: list[str] = [f"# MeteoMan report: {r.site.name}", ""]
    if any(w.code == SYNTHETIC_CODE for w in r.warnings):
        out += [f"> **{SYNTHETIC_MARKER}.** See the warning {SYNTHETIC_CODE} below.", ""]
    out += [
        f"- Product: {_PRODUCTS[r.job.product]}",
        f"- Job: `{r.job.job_id}` (created {r.job.created_utc})",
        f"- Mode: {r.mode or 'not applicable (uploaded EPW)'}",
        f"- Report schema version: {r.schema_version}",
        "",
        "## Site",
        "",
        f"- Location: {r.site.lat:.4f}, {r.site.lon:.4f}; elevation {r.site.elevation_m:g} m",
        f"- Standard time zone: UTC{r.site.tz_offset_h:+g} h (no daylight saving)",
    ]
    for label, val in (
        ("Country", r.site.country),
        ("Station ID", r.site.station_id),
        ("WMO ID", r.site.wmo_id),
    ):
        if val:
            out.append(f"- {label}: {val}")
    if r.job.request:
        out += ["", "## Request", ""]
        out += [f"- {k}: {_scalar(v)}" for k, v in sorted(r.job.request.items())]

    out += ["", "## Warnings", ""]
    if r.warnings:
        for w in r.warnings:
            out.append(f"- **{w.code}**: {w.message}")
            out.append(f"  - {human_message(w.code)}")
    else:
        out.append("None.")

    out += ["", "## Data sources and attribution", ""]
    for s in r.sources:
        out += [f"### {s.name}", "", f"- Licence: {s.licence}", f"- Attribution: {s.attribution}"]
        if s.citation:
            out.append(f"- Citation: {s.citation}")
        if s.url:
            out.append(f"- Link: <{s.url}>")
        if s.retrieved_utc:
            out.append(f"- Retrieved: {s.retrieved_utc}")
        if s.years:
            out.append(f"- Years used: {', '.join(str(y) for y in s.years)}")
        out.append("")
    if r.sources:
        out.pop()

    out += ["", "## Quality control", ""]
    if r.qc:
        out += _table(
            ["Variable", "Values", "Failed QC"],
            [[q.variable, str(q.n_values), str(q.n_failed)] for q in r.qc],
        )
    else:
        out.append("No QC statistics recorded.")

    out += ["", "## Gap filling", ""]
    if r.fill:
        tot: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for f in r.fill:
            tot[f.variable][0] += f.interpolated
            tot[f.variable][1] += f.filled_reanalysis
        out += _table(
            ["Variable", "Interpolated hours", "Filled from ERA5 hours"],
            [[v, str(a), str(b)] for v, (a, b) in sorted(tot.items())],
        )
        out += ["", "By variable, year and month:", ""]
        rows = [
            [f.variable, f"{f.year}-{f.month:02d}", str(f.interpolated), str(f.filled_reanalysis)]
            for f in sorted(r.fill, key=lambda f: (f.variable, f.year, f.month))
        ]
        out += _table(["Variable", "Month", "Interpolated", "Filled from ERA5"], rows)
    else:
        out.append("No values were filled.")

    out += ["", "## Excluded months", ""]
    if r.excluded_months:
        out += _table(
            ["Month", "Non-observed share"],
            [
                [f"{m.year}-{m.month:02d}", f"{m.filled_share:.1%}"]
                for m in sorted(r.excluded_months, key=lambda m: (m.year, m.month))
            ],
        )
    else:
        out.append("None.")

    out += ["", "## Solar radiation", ""]
    if r.solar.years:
        out += _table(
            ["Year", "Source"],
            [[str(y.year), y.source.upper()] for y in sorted(r.solar.years, key=lambda y: y.year)],
        )
    else:
        out.append("No solar source recorded.")
    if r.solar.decomposition_model:
        out += ["", f"Decomposition model: {r.solar.decomposition_model}"]

    if r.tmy:
        out += ["", "## Typical meteorological year", ""]
        out += [
            f"- Years considered: {r.tmy.year_range[0]}\u2013{r.tmy.year_range[1]}",
            f"- Method: {r.tmy.method}",
        ]
        if r.tmy.smoothing:
            out.append(f"- Smoothing: {r.tmy.smoothing}")
        out.append("")
        months = sorted(r.tmy.months, key=lambda m: m.month)
        out += _table(
            ["Month", "Source year"], [[_MONTHS[m.month - 1], str(m.source_year)] for m in months]
        )

    if r.design_days:
        yr = r.design_days.year_range
        out += ["", "## Design days", "", f"- Years considered: {yr[0]}\u2013{yr[1]}", ""]
        for d in r.design_days.days:
            extra = f", {d.percentile:g} %" if d.percentile is not None else ""
            mon = f", {_MONTHS[d.month - 1]}" if d.month else ""
            out.append(f"- **{d.name}** ({d.kind}{extra}{mon})")
            out += [f"  - {k}: {v:g}" for k, v in sorted(d.values.items())]

    if r.licensing:
        lic = r.licensing
        out += ["", "## Data licensing", ""]
        if lic.switched_to_reanalysis and not lic.restricted:
            out.append(
                "This station is outside the US. This version of MeteoMan uses no GHCNh "
                "observations from stations outside the US (data licensing, owner decision "
                "2026-12-10). The whole run was therefore made in reanalysis mode (ERA5 and "
                "NASA POWER), as if reanalysis had been chosen at the station's coordinates. "
                "No station observation was used, so the file mixes no sources."
            )
        elif lic.switched_to_reanalysis:
            out.append(
                "This station is outside the US. In the delivered period its GHCNh observations "
                "include values from sources whose licence does not allow use here (not "
                "open-access or CC BY). The whole run was therefore switched to reanalysis mode "
                "(ERA5 and NASA POWER), as if reanalysis had been chosen at the station's "
                "coordinates. No station observation was used, so the file mixes no sources."
            )
            out += ["", "Hours of the delivered period with such values, per variable:", ""]
            out += _table(
                ["Variable", "Hours"], [[x.variable, str(x.hours)] for x in lic.restricted]
            )
        elif lic.non_us_rule:
            out.append(
                "This station is outside the US. Every observation value in the delivered "
                "period comes from an open-access or CC BY GHCNh source, so station mode was "
                "kept."
            )
        if lic.excluded_357:
            out += ["", "Values from source 357 (CC BY-NC, not allowed) were not used:", ""]
            out += _table(
                ["Variable", "Hours"], [[x.variable, str(x.hours)] for x in lic.excluded_357]
            )
        if lic.cc_by_providers:
            out += ["", "CC BY providers (attribution required):", ""]
            out += [f"- {cc_by_provider_notice(p.code, p.name)}" for p in lic.cc_by_providers]

    out += ["", "## Output files", ""]
    if r.outputs:
        out += _table(
            ["File", "Size (bytes)", "SHA-256"],
            [[f"`{o.name}`", str(o.size_bytes), f"`{o.sha256}`"] for o in r.outputs],
        )
    else:
        out.append("None.")

    s = r.software
    out += [
        "",
        "## Software",
        "",
        f"- MeteoMan {s.meteoman}; Python {s.python}; numpy {s.numpy}; pandas {s.pandas}; "
        f"pvlib {s.pvlib}",
        f"- EnergyPlus version targeted: {s.energyplus_target}",
        "",
    ]
    return "\n".join(out)
