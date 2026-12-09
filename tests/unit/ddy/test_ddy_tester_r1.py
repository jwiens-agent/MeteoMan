"""Tester round 1 for T7: owner enthalpy decision, the four defect fixes, golden checks."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from meteoman.core.model import Site
from meteoman.ddy.model import DdyFile
from meteoman.ddy.writer import ddy_text, design_day_text, design_day_values

from .canned import COOLING_DB, COOLING_ENTHALPY, GOLDEN_FILE, HEATING_DB, SITE

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "ddy" / "golden_four_days.ddy"
TYPE, WB, DP, HR, ENTH = 8, 9, 10, 11, 12


def _w(t: float, h: float) -> float:
    return (h - 1006.0 * t) / (2.501e6 + 1860.0 * t)  # ASHRAE eq. 30, independent of psychro.py


def _day(h: float, t: float):
    return dataclasses.replace(COOLING_ENTHALPY, enthalpy_j_kg=h, max_db_c=t)


@pytest.mark.parametrize(("h", "t", "text"), [(0.0, 0.0, "0.0"), (130000.0, 30.0, "130000.0")])
def test_in_range_boundaries_stay_enthalpy(h, t, text):
    d = _day(h, t)
    v = design_day_values(d)
    assert v[TYPE] == "Enthalpy" and v[ENTH] == text and v[HR] == ""
    assert not design_day_text(d).startswith("!")


@pytest.mark.parametrize(("h", "t"), [(-0.1, -10.0), (130000.1, 60.0), (-9650.0, -13.7)])
def test_out_of_range_becomes_humidity_ratio(h, t):
    d = _day(h, t)
    v = design_day_values(d)
    assert v[TYPE] == "HumidityRatio"
    assert v[ENTH] == "" and v[WB] == "" and v[DP] == ""
    assert float(v[HR]) == pytest.approx(_w(t, h), abs=1e-6)
    assert 0.0 <= float(v[HR]) <= 0.03
    text = design_day_text(d)
    head, _, rest = text.partition("SizingPeriod:DesignDay,")
    assert head.count("\n") >= 2 and all(ln.startswith("!") for ln in head.strip().split("\n"))
    assert "130000" in head and "HumidityRatio" in head and f"{h:.1f}" in head
    assert v[0] == d.name and "Enthalpy" in v[0]  # name unchanged


@pytest.mark.parametrize(("h", "t"), [(-0.1, 0.0), (-20000.0, 0.0), (200000.0, 30.0)])
def test_ratio_out_of_range_raises_not_clamped(h, t):
    with pytest.raises(ValueError, match="humidity ratio"):
        _day(h, t)


def test_golden_cold_day_encoding_and_warm_day():
    text = GOLDEN.read_text(encoding="utf-8")
    first = text.index("    HumidityRatio,")
    start = text.rindex("SizingPeriod:DesignDay,", 0, first)
    assert "0.001669" in text[first : first + 600]
    above = text[:start].rstrip("\n").split("\n")[-2:]
    assert all(ln.startswith("!") for ln in above)
    i = text.index("78500.0")
    warm = text[i - 500 : i]
    assert "    Enthalpy," in warm and "HumidityRatio" not in warm


def test_regenerating_golden_matches_fixture():
    assert ddy_text(GOLDEN_FILE) == GOLDEN.read_text(encoding="utf-8")


def test_heating_clearness_rejected():
    with pytest.raises(ValueError, match="sky_clearness"):
        dataclasses.replace(HEATING_DB, sky_clearness=0.9)
    assert design_day_values(dataclasses.replace(HEATING_DB, sky_clearness=0.0))[25] == "0.0"
    assert design_day_values(dataclasses.replace(COOLING_DB, sky_clearness=0.9))[25] == "0.9"


@pytest.mark.parametrize("name", ["", "   ", ",;!"])
def test_blank_site_name_rejected(name):
    with pytest.raises(ValueError, match="site name"):
        DdyFile(dataclasses.replace(SITE, name=name), (COOLING_DB,))


def _site(elev: float) -> Site:
    return dataclasses.replace(SITE, elevation_m=elev)


@pytest.mark.parametrize("e", [8900.0, 8900.5, float("inf"), float("nan"), -300.1])
def test_bad_elevation_rejected(e):
    with pytest.raises(ValueError, match="elevation"):
        DdyFile(_site(e), (COOLING_DB,))


@pytest.mark.parametrize(
    ("e", "text"),
    [(8899.99, "8899.99"), (8899.999, "8899.99"), (-300.0, "-300.0"), (201.8, "201.8")],
)
def test_elevation_serialised(e, text):
    out = ddy_text(DdyFile(_site(e), (COOLING_DB,)))
    line = next(ln for ln in out.split("\n") if "!- Elevation" in ln)
    assert line.split(";")[0].strip() == text
