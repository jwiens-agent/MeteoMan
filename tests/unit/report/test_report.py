"""T19: report model, renderers, codes and attribution."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from meteoman.report import Report, render_json, render_markdown, source_info
from meteoman.report.attribution import SOURCES
from meteoman.report.codes import CODES, human_message
from meteoman.report.model import (
    DesignDayEntry,
    DesignDaySection,
    ExcludedMonth,
    FillStat,
    JobInfo,
    OutputFile,
    QcStat,
    ReportWarning,
    SiteInfo,
    SoftwareVersions,
    SolarSection,
    SolarYear,
    TmyMonth,
    TmySection,
)

ROOT = Path(__file__).resolve().parents[3]
FIX = ROOT / "tests" / "fixtures" / "report"
SCHEMA = ROOT / "schemas" / "report.schema.json"
UPDATE = bool(os.environ.get("UPDATE_GOLDEN"))


def example_report() -> Report:
    """A fully populated report: every optional section present, all five sources."""
    return Report(
        job=JobInfo(
            job_id="job-0001",
            product="tmy",
            created_utc="2026-12-08T12:00:00Z",
            request={
                "product": "tmy",
                "location": {"station_id": "USW00094728"},
                "mode": "station",
                "period": {"start_year": 2008, "end_year": 2022},
                "options": {"cooling_percentiles": [0.4, 1.0, 2.0]},
            },
        ),
        site=SiteInfo(
            name="New York Central Park",
            lat=40.7789,
            lon=-73.9692,
            elevation_m=39.6,
            tz_offset_h=-5,
            country="US",
            station_id="USW00094728",
            wmo_id="72506",
        ),
        mode="station",
        sources=[
            source_info(
                "ghcnh",
                years=list(range(2008, 2023)),
                retrieved_utc="2026-12-08",
                subset="Station USW00094728, 2008-2022",
            ),
            source_info("era5", years=list(range(2008, 2023)), retrieved_utc="2026-12-08"),
            source_info(
                "power", years=list(range(2008, 2023)), retrieved_utc="2026-12-08", version="2.5.0"
            ),
            source_info("timezonefinder"),
            source_info("osm"),
        ],
        software=SoftwareVersions(
            meteoman="0.1.0",
            python="3.12.8",
            numpy="2.1.0",
            pandas="2.2.3",
            pvlib="0.11.2",
            energyplus_target="24.2",
        ),
        qc=[QcStat(variable="dry_bulb", n_values=131472, n_failed=12)],
        fill=[
            FillStat(variable="dry_bulb", year=2015, month=3, interpolated=5, filled_reanalysis=0),
            FillStat(variable="pressure", year=2015, month=3, interpolated=2, filled_reanalysis=30),
        ],
        excluded_months=[ExcludedMonth(year=2012, month=10, filled_share=0.253)],
        solar=SolarSection(
            years=[SolarYear(year=2008, source="era5"), SolarYear(year=2009, source="power")],
            decomposition_model="Erbs",
        ),
        tmy=TmySection(
            year_range=(2008, 2022),
            months=[TmyMonth(month=m, source_year=2008 + m) for m in range(1, 13)],
            method="Sandia-style weighted ranking",
            smoothing="12-hour blend at month boundaries",
        ),
        design_days=DesignDaySection(
            year_range=(2008, 2022),
            days=[
                DesignDayEntry(
                    name="Heating 99.6%",
                    kind="heating",
                    percentile=99.6,
                    month=1,
                    values={"dry_bulb_c": -13.2, "wind_speed_ms": 4.5},
                )
            ],
        ),
        outputs=[OutputFile(name="MeteoMan_TMY_nyc.epw", sha256="a" * 64, size_bytes=1234567)],
        warnings=[
            ReportWarning(
                code="MONTH_EXCLUDED", message="2012-10: 25.3% of core hours not observed"
            ),
            ReportWarning(code="FEW_YEARS", message="15 years requested"),
        ],
    )


def test_example_json_golden():
    path = FIX / "example_report.json"
    text = render_json(example_report())
    if UPDATE:
        path.write_text(text)
    assert path.read_text() == text


def test_markdown_golden():
    path = FIX / "example_report.md"
    text = render_markdown(Report.model_validate_json((FIX / "example_report.json").read_text()))
    if UPDATE:
        path.write_text(text)
    assert path.read_text() == text


def test_json_round_trip():
    rep = example_report()
    again = Report.model_validate_json(render_json(rep))
    assert again == rep
    assert json.loads(render_json(rep))["schema_version"] == 1


def test_schema_snapshot():
    schema = json.dumps(Report.model_json_schema(), indent=2, sort_keys=True) + "\n"
    if UPDATE:
        SCHEMA.write_text(schema)
    assert SCHEMA.read_text() == schema, "schema changed: rerun with UPDATE_GOLDEN=1 and review"


def test_schema_version_is_fixed():
    base = json.loads(render_json(example_report()))
    base["schema_version"] = 2
    with pytest.raises(ValueError):
        Report.model_validate(base)


def test_unknown_field_rejected():
    base = json.loads(render_json(example_report()))
    base["surprise"] = 1
    with pytest.raises(ValueError):
        Report.model_validate(base)


def test_minimal_report_renders():
    rep = example_report().model_copy(
        update={
            "tmy": None,
            "design_days": None,
            "fill": [],
            "qc": [],
            "warnings": [],
            "excluded_months": [],
            "outputs": [],
            "solar": SolarSection(),
            "sources": [],
        }
    )
    md = render_markdown(rep)
    assert "## Warnings\n\nNone." in md
    assert "## Typical meteorological year" not in md
    assert "## Design days" not in md


def test_every_code_has_message():
    assert CODES
    for code, entry in CODES.items():
        assert entry.code == code
        assert entry.message.strip(), code
        assert human_message(code) == entry.message
    assert "Unrecognised" in human_message("NOPE")


def test_codes_emitted_in_src_are_known():
    """Every literal code passed to a ``*Warning("CODE", ...)`` anywhere under src/ is listed."""
    pat = re.compile(r"Warning\(\s*\"([A-Z][A-Z0-9_]+)\"")
    found: dict[str, set[str]] = {}
    for py in (ROOT / "src" / "meteoman").rglob("*.py"):
        for code in pat.findall(py.read_text()):
            found.setdefault(code, set()).add(py.relative_to(ROOT / "src").as_posix())
    assert {"FILL_UNCORRECTED_REANALYSIS", "MONTH_EXCLUDED"} <= set(found)
    for code, files in found.items():
        assert code in CODES, f"{code} emitted in {sorted(files)} has no entry in report/codes.py"
        for f in files:
            mod = f.removesuffix(".py").replace("/", ".")
            assert mod in CODES[code].emitted_by, (code, mod)


@pytest.mark.parametrize("key", sorted(SOURCES))
def test_attribution_in_both_renderings(key):
    rep = example_report()
    used = next(s for s in rep.sources if s.key == key)
    assert used.attribution
    assert used.attribution in render_json(rep).replace("\\u2013", "\u2013") or (
        json.loads(render_json(rep))["sources"][[s.key for s in rep.sources].index(key)][
            "attribution"
        ]
        == used.attribution
    )
    md = render_markdown(rep)
    assert used.attribution in md
    if used.citation:
        assert used.citation in md


def test_licensing_texts_verbatim():
    rep = example_report()
    md = render_markdown(rep)
    assert "Contains modified Copernicus Climate Change Service information 2008\u20132022" in md
    assert "10.24381/1cf1ad76" in md
    assert (
        "The data was obtained from National Aeronautics and Space Administration (NASA) "
        "Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project "
        "funded through the NASA Earth Science Division." in md
    )
    assert (
        "The data was obtained from the POWER Project's Hourly 2.5.0 version on 2026/12/08." in md
    )
    assert "Open Database License (ODbL)" in md
    assert "\u00a9 OpenStreetMap contributors" in md
    assert "doi:10.25921/jp3d-3v19" in md


def test_source_info_placeholders_stay_visible():
    s = source_info("era5")
    assert s.attribution == "Contains modified Copernicus Climate Change Service information [Year]"
    assert "YYYY/MM/DD" in source_info("power").citation
    assert "[indicate subset used]" in source_info("ghcnh").citation


def test_single_year_attribution():
    assert source_info("era5", years=[2020]).attribution.endswith("information 2020")


def test_open_licence_points_are_marked():
    for key in ("ghcnh", "timezonefinder"):
        assert "DATA_LICENSING" in SOURCES[key].todo


def _dump() -> dict:
    return json.loads(render_json(example_report()))


def test_nan_rejected_in_design_day_values():
    with pytest.raises(ValidationError):
        DesignDayEntry(name="x", kind="heating", values={"dry_bulb_c": float("nan")})


def test_inf_rejected_in_filled_share():
    with pytest.raises(ValidationError):
        ExcludedMonth(year=2012, month=10, filled_share=float("inf"))


def test_nested_request_round_trips():
    d = _dump()
    d["job"]["request"] = {"a": {"b": [1, 2.5, None, {"c": "é"}]}, "flag": True}
    rep = Report.model_validate(d)
    assert Report.model_validate_json(render_json(rep)) == rep
    assert rep.job.request["a"] == {"b": [1, 2.5, None, {"c": "é"}]}


def test_markdown_request_one_line_per_key():
    md = render_markdown(example_report())
    assert '- location: {"station_id": "USW00094728"}' in md
    assert "- mode: station" in md
    assert '- options: {"cooling_percentiles": [0.4, 1.0, 2.0]}' in md


def test_mode_rules():
    d = _dump()
    d["job"]["product"], d["mode"] = "ddy_upload", None
    d["sources"] = []
    rep = Report.model_validate(d)
    assert "Mode: not applicable (uploaded EPW)" in render_markdown(rep)
    with pytest.raises(ValidationError):
        Report.model_validate({**d, "mode": "station"})
    d["job"]["product"] = "tmy"
    with pytest.raises(ValidationError):
        Report.model_validate(d)


def test_licence_labels_have_no_internal_references():
    for s in SOURCES.values():
        assert "DATA_LICENSING" not in s.licence and "§" not in s.licence


def test_fill_is_single_pass():
    from meteoman.report.attribution import _fill

    assert _fill("{a} {b}", {"a": "{b}", "b": "x"}) == "{b} x"


def test_table_cells_escape_pipe_and_newline():
    from meteoman.report.markdown import _cell

    assert _cell("a|b\nc") == "a\\|b c"
