"""The IDD field tables equal the vendored EnergyPlus 26.2 IDD extract (T35, V4)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from meteoman.ddy import DESIGN_DAY_FIELDS, SITE_LOCATION_FIELDS, FieldSpec

IDD = Path(__file__).parents[2] / "fixtures" / "ddy" / "designday_idd_26_2.txt"


@dataclass
class IddField:
    code: str
    name: str
    props: dict[str, list[str]] = field(default_factory=dict)


def parse_idd() -> dict[str, list[IddField]]:
    """object type -> fields in IDD order, with every ``\\property`` value kept."""
    objects: dict[str, list[IddField]] = {}
    current: list[IddField] | None = None
    for raw in IDD.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("!"):
            continue
        if re.fullmatch(r"[A-Za-z][\w:]*,", line):
            current = objects.setdefault(line[:-1], [])
            continue
        m = re.match(r"([AN]\d+)\s*[,;]\s*\\field (.+)$", line)
        if m and current is not None:
            current.append(IddField(m.group(1), m.group(2).strip()))
            continue
        m = re.match(r"\\([\w<-]+)\s*(.*)$", line)
        if m and current:
            current[-1].props.setdefault(m.group(1), []).append(m.group(2).strip())
    return objects


IDD_OBJECTS = parse_idd()


def _num(text: str) -> float:
    return float(text.lstrip("+"))


def expected_spec(f: IddField) -> dict[str, object]:
    """What the IDD says about one field, in FieldSpec terms."""
    p = f.props
    kind = p["type"][0] if "type" in p else ("alpha" if f.code.startswith("A") else "real")
    units = p["units"][0] if "units" in p else None
    default: str | float | None = None
    if "default" in p:
        raw = p["default"][0]
        default = raw if kind in ("choice", "alpha") else _num(raw)
    minimum = _num(p["minimum"][0]) if "minimum" in p else None
    maximum = None
    exclusive = False
    for k in ("maximum", "maximum<"):
        if k in p:
            maximum, exclusive = _num(p[k][0]), k.endswith("<")
    return {
        "idd_name": f.name,
        "units": units,
        "kind": kind,
        "default": default,
        "minimum": minimum,
        "maximum": maximum,
        "maximum_exclusive": exclusive,
        "choices": tuple(p.get("key", ())),
        "required": "required-field" in p,
    }


def actual_spec(s: FieldSpec) -> dict[str, object]:
    return {
        "idd_name": s.idd_name,
        "units": s.units,
        "kind": s.kind,
        "default": s.default,
        "minimum": None if s.minimum is None else float(s.minimum),
        "maximum": None if s.maximum is None else float(s.maximum),
        "maximum_exclusive": s.maximum_exclusive,
        "choices": s.choices,
        "required": s.required,
    }


def test_extract_parses_both_objects():
    assert len(IDD_OBJECTS["Site:Location"]) == 6
    assert len(IDD_OBJECTS["SizingPeriod:DesignDay"]) == 28


def test_table_sizes():
    assert len(SITE_LOCATION_FIELDS) == 6
    assert len(DESIGN_DAY_FIELDS) == 28


@pytest.mark.parametrize(
    ("table", "obj"),
    [(SITE_LOCATION_FIELDS, "Site:Location"), (DESIGN_DAY_FIELDS, "SizingPeriod:DesignDay")],
)
def test_field_names_and_order_equal_idd(table, obj):
    assert [s.idd_name for s in table] == [f.name for f in IDD_OBJECTS[obj]]


@pytest.mark.parametrize(
    ("table", "obj"),
    [(SITE_LOCATION_FIELDS, "Site:Location"), (DESIGN_DAY_FIELDS, "SizingPeriod:DesignDay")],
)
def test_field_properties_equal_idd(table, obj):
    for spec, idd in zip(table, IDD_OBJECTS[obj], strict=True):
        assert actual_spec(spec) == expected_spec(idd), spec.key


def test_elevation_maximum_is_exclusive():
    elev = next(s for s in SITE_LOCATION_FIELDS if s.key == "elevation")
    assert (elev.minimum, elev.maximum, elev.maximum_exclusive) == (-300.0, 8900.0, True)
    others = [s for s in (*SITE_LOCATION_FIELDS, *DESIGN_DAY_FIELDS) if s is not elev]
    assert not any(s.maximum_exclusive for s in others)


def test_required_flags():
    required = [s.key for s in DESIGN_DAY_FIELDS if s.required]
    assert required == ["name", "month", "day_of_month", "day_type", "wind_speed", "wind_direction"]
    assert [s.key for s in SITE_LOCATION_FIELDS if s.required] == ["name"]


@pytest.mark.parametrize("table", [SITE_LOCATION_FIELDS, DESIGN_DAY_FIELDS])
def test_keys_are_unique_snake_case(table):
    keys = [s.key for s in table]
    assert len(set(keys)) == len(keys)
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", k) for k in keys)


def test_writer_field_names_are_the_same_idd_names():
    from meteoman.ddy import writer

    assert [(s.idd_name, s.units or "") for s in DESIGN_DAY_FIELDS] == list(
        writer.DESIGN_DAY_FIELDS
    )
