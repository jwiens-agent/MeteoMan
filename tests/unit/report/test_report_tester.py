"""Tester's independent checks for T19 (report model, attribution, codes)."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from meteoman.report import Report, render_json, render_markdown
from meteoman.report.attribution import SOURCES, attribution_text, citation_text
from meteoman.report.codes import CODES

ROOT = Path(__file__).resolve().parents[3]
FIX = ROOT / "tests" / "fixtures" / "report"
SRC = ROOT / "src" / "meteoman"
LIC = (ROOT / "docs" / "DATA_LICENSING.md").read_text(encoding="utf-8")
CODE_RE = re.compile(r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$")


def _example() -> Report:
    return Report.model_validate_json((FIX / "example_report.json").read_text(encoding="utf-8"))


def _emitted_codes() -> dict[str, set[str]]:
    """Codes passed as first positional arg / code= keyword to any *Warning(...) call in src."""
    found: dict[str, set[str]] = {}
    for py in SRC.rglob("*.py"):
        if "report" in py.relative_to(SRC).parts:
            continue
        for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
            if not name.endswith("Warning"):
                continue
            args = list(node.args[:1]) + [k.value for k in node.keywords if k.arg == "code"]
            for a in args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    found.setdefault(a.value, set()).add(py.stem)
    return found


def test_scan_finds_known_emitters():
    found = _emitted_codes()
    assert {"FILL_UNCORRECTED_REANALYSIS", "MONTH_EXCLUDED"} <= set(found)


def test_every_emitted_code_has_message():
    for code in _emitted_codes():
        assert CODE_RE.match(code)
        assert code in CODES and CODES[code].message.strip(), code


def test_every_catalogued_code_has_message():
    for code, entry in CODES.items():
        assert entry.code == code
        assert len(entry.message.split()) >= 5


def test_licensing_texts_verbatim():
    assert "Contains modified Copernicus Climate Change Service information [Year]" in LIC
    assert attribution_text("era5", year="2020") == (
        "Contains modified Copernicus Climate Change Service information 2020"
    )
    assert "10.24381/1cf1ad76" in citation_text("era5")
    power1 = (
        "The data was obtained from National Aeronautics and Space Administration (NASA) "
        "Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project "
        "funded through the NASA Earth Science Division."
    )
    assert power1 in LIC and attribution_text("power") == power1
    assert (
        "The data was obtained from the POWER Project's Hourly 2.x.x version on YYYY/MM/DD." in LIC
    )
    assert (
        citation_text("power", version="2.x.x", date="YYYY/MM/DD")
        == "The data was obtained from the POWER Project's Hourly 2.x.x version on YYYY/MM/DD."
    )
    assert "Open Database License (ODbL) v1.0" in LIC
    assert "Open Database License (ODbL) v1.0" in SOURCES["timezonefinder"].notice
    assert "© OpenStreetMap contributors" in LIC
    assert attribution_text("osm") == "© OpenStreetMap contributors"


def test_json_round_trip_and_idempotent():
    r = _example()
    js = render_json(r)
    r2 = Report.model_validate_json(js)
    assert r2 == r
    assert json.loads(render_json(r2)) == json.loads(js)
    assert r.schema_version == 1


def test_rejects_bad_schema_version_and_extra_field():
    d = json.loads((FIX / "example_report.json").read_text(encoding="utf-8"))
    with pytest.raises(ValidationError):
        Report.model_validate({**d, "schema_version": 2})
    with pytest.raises(ValidationError):
        Report.model_validate({**d, "surprise": 1})


def test_every_source_text_in_both_renderings():
    r = _example()
    js = json.loads(render_json(r))
    md = render_markdown(r)
    blob = json.dumps(js, ensure_ascii=False)
    assert js["sources"], "example must have sources"
    for s in js["sources"]:
        att = s["attribution"]
        assert att in md, att
        assert att in json.dumps(s, ensure_ascii=False) and att in blob
