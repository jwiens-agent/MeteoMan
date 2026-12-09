"""Tester's round-1 checks for T19: the architect's three-case probe and items 1-4."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from meteoman.report import Report, render_json, render_markdown
from meteoman.report.attribution import SOURCES
from meteoman.report.model import DesignDayEntry, ExcludedMonth

ROOT = Path(__file__).resolve().parents[3]
FIX = ROOT / "tests" / "fixtures" / "report"


def _data() -> dict:
    return json.loads((FIX / "example_report.json").read_text(encoding="utf-8"))


def _ddy_upload(mode=None) -> dict:
    d = _data()
    d["job"]["product"] = "ddy_upload"
    d["mode"] = mode
    return d


def _find(obj, key):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from _find(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _find(v, key)


def test_probe_nan_rejected_at_build_time():
    with pytest.raises(ValidationError):
        DesignDayEntry(name="x", kind="heating", values={"a": float("nan")})


def test_inf_rejected_in_excluded_month_filled_share():
    fields = ExcludedMonth.model_fields
    assert "filled_share" in fields
    ok = next(_find(_data(), "filled_share"), None)
    assert ok is not None
    d = _data()
    for em in _find(d, "excluded_months"):
        for m in em:
            m["filled_share"] = float("inf")
    with pytest.raises(ValidationError):
        Report.model_validate(d)


def test_probe_nested_request_accepted_and_round_trips():
    d = _data()
    d["job"]["request"] = {
        "product": "tmy",
        "location": {"station_id": "USW00094728", "pts": [[1, 2], {"a": None}]},
        "options": {"cooling_percentiles": [0.4, 1.0], "flags": {"x": True}},
        "note": "é|\nline",
    }
    r = Report.model_validate(d)
    assert Report.model_validate_json(render_json(r)) == r
    md = render_markdown(r)
    assert '- options: {"cooling_percentiles": [0.4, 1.0], "flags": {"x": true}}' in md
    assert "- product: tmy" in md


def test_probe_ddy_upload_without_mode_accepted_and_prints_na():
    r = Report.model_validate(_ddy_upload())
    assert r.mode is None
    assert "Mode: not applicable (uploaded EPW)" in render_markdown(r)
    assert Report.model_validate_json(render_json(r)) == r


def test_mode_rules_both_directions():
    with pytest.raises(ValidationError):
        Report.model_validate(_ddy_upload(mode="station"))
    d = _data()
    d["mode"] = None
    with pytest.raises(ValidationError):
        Report.model_validate(d)  # tmy without mode
    d["job"]["product"] = "amy"
    with pytest.raises(ValidationError):
        Report.model_validate(d)
    d["mode"] = "bogus"
    with pytest.raises(ValidationError):
        Report.model_validate(d)


def test_no_internal_references_in_user_facing_licence_strings():
    for s in SOURCES.values():
        for field in ("attribution", "licence", "license", "notice", "citation"):
            v = getattr(s, field, None)
            if isinstance(v, str):
                assert "DATA_LICENSING" not in v and "§" not in v, (s, field)
    d = _data()
    for key in ("licence", "license", "attribution", "citation"):
        for v in _find(d, key):
            assert "DATA_LICENSING" not in str(v) and "§" not in str(v)
    md = render_markdown(Report.model_validate(d))
    assert "DATA_LICENSING" not in md and "§" not in md
    assert "DATA_LICENSING" not in render_json(Report.model_validate(d))


def test_golden_and_schema_match_code():
    r = Report.model_validate_json((FIX / "example_report.json").read_text(encoding="utf-8"))
    assert render_markdown(r) == (FIX / "example_report.md").read_text(encoding="utf-8")
    assert render_json(r) == (FIX / "example_report.json").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "schemas" / "report.schema.json").read_text(encoding="utf-8"))
    assert schema == Report.model_json_schema()
    assert re.search(r"JsonValue|additionalProperties", json.dumps(schema))
