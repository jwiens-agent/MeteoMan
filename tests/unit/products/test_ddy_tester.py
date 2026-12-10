"""Tester checks for T24 (DDY products): behaviour only, on the tester's own synthetic sites.

Cold site: the fake reanalysis is biased -18 K (heating enthalpy below 0 J/kg).
Hot-humid site: biased +7 K (humid, enthalpy up to ~125000 J/kg).
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

import pytest
from support.synth import CHICAGO, make_registry

from meteoman import psychro
from meteoman.core.config import Settings
from meteoman.products import RequestError, run_amy
from meteoman.products.ddy import UPLOAD_ELIGIBILITY_TEXT, run_ddy, run_ddy_upload

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "epw"
TMYX = FIXTURES / "tmyx_small.epw"
LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": "Tester site",
}
# EnergyPlus DefaultMultipliers (hour 1..24): the day's minimum is at multiplier 1.00.
EPLUS_DEFAULT_MULTIPLIERS = (
    0.88, 0.92, 0.95, 0.98, 1.00, 0.98, 0.91, 0.74, 0.55, 0.38, 0.23, 0.13,
    0.05, 0.00, 0.00, 0.06, 0.14, 0.24, 0.39, 0.50, 0.59, 0.68, 0.75, 0.82,
)  # fmt: skip


def _settings(tmp: Path) -> Settings:
    return Settings(data_dir=tmp, cache_dir=tmp / "cache", jobs_dir=tmp / "jobs")


def _request() -> dict:
    return {
        "product": "ddy",
        "location": dict(LOCATION),
        "period": {"start_year": 2022, "end_year": 2023},
    }


def _days(text: str) -> list[dict]:
    """Every design day: field name -> value, plus the comment lines right above the object."""
    out = []
    chunks = text.split("SizingPeriod:DesignDay,")
    for before, block in zip(chunks[:-1], chunks[1:], strict=False):
        fields = {}
        for line in block.split("\n"):
            m = re.match(r"\s*(.*?)\s*[,;]\s*!-\s*(.+?)\s*$", line)
            if m:
                fields[re.sub(r"\s*\{.*", "", m.group(2))] = m.group(1)
            if line.rstrip().endswith(";") and "!-" in line:
                break
        comments = [ln for ln in before.split("\n")[-4:] if ln.startswith("!")]
        fields["_comment"] = "\n".join(comments)
        out.append(fields)
    return out


def _csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text())))


def _run(tmp_path: Path, bias_k: float):
    (tmp_path / "jobs").mkdir()
    return run_ddy(
        _request(), make_registry(bias_k=bias_k), _settings(tmp_path), out_dir=tmp_path / "jobs"
    )


MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _enthalpy_pairs(res) -> list[tuple[dict, dict]]:
    """(design day, CSV row) of every enthalpy day, paired by the day's name."""
    days = {d["Name"]: d for d in _days(res.files[0].read_text())}
    out = []
    for r in _csv(res.files[1]):
        if r["metric"] != "Enthalpy":
            continue
        kind = r["type"].capitalize()
        name = f"MeteoMan {MONTHS[int(r['month']) - 1]} {kind} Enthalpy {float(r['percentile']):g}%"
        match = [d for n, d in days.items() if n.startswith(name + " ")]
        assert len(match) == 1, name
        out.append((match[0], r))
    return out


@pytest.fixture(scope="module")
def cold(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("cold"), -18.0)


@pytest.fixture(scope="module")
def very_cold(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("vcold"), -35.0)


@pytest.fixture(scope="module")
def hot(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("hot"), 7.0)


def _kind(day: dict) -> tuple[str, str]:
    m = re.search(r" (Cooling|Heating) (DB|WB|Enthalpy) ", day["Name"])
    assert m, day["Name"]
    return m.group(1), m.group(2)


@pytest.mark.parametrize("site", ["cold", "hot"])
def test_120_days_with_the_right_split(site, request):
    res = request.getfixturevalue(site)
    days = _days(res.files[0].read_text())
    assert len(days) == 120
    assert len({d["Name"] for d in days}) == 120
    counts = {}
    for d in days:
        counts[_kind(d)] = counts.get(_kind(d), 0) + 1
    assert counts == {
        ("Cooling", "DB"): 36,
        ("Cooling", "Enthalpy"): 36,
        ("Heating", "DB"): 24,
        ("Heating", "Enthalpy"): 24,
    }
    assert len(_csv(res.files[1])) == 120


def _check_heating_db_days(res) -> None:
    days = _days(res.files[0].read_text())
    rows = [r for r in _csv(res.files[1]) if r["type"] == "heating" and r["metric"] == "DB"]
    dds = [d for d in days if _kind(d) == ("Heating", "DB")]
    assert len(rows) == len(dds) == 24
    for d, r in zip(dds, rows, strict=True):
        assert int(d["Month"]) == int(r["month"])
        tmax = float(d["Maximum Dry-Bulb Temperature"])
        rng = float(d["Daily Dry-Bulb Temperature Range"])
        t_min = min(tmax - rng * m for m in EPLUS_DEFAULT_MULTIPLIERS)
        assert t_min == pytest.approx(float(r["value"]), abs=0.05)
        p = float(d["Barometric Pressure"])
        assert d["Humidity Condition Type"] == "WetBulb"
        wb = float(d["Wetbulb or DewPoint at Maximum Dry-Bulb"])
        w_day = float(psychro.w_from_wet_bulb(tmax, wb, p))
        w_exp = float(psychro.w_from_wet_bulb(float(r["value"]), float(r["coincident_wb_c"]), p))
        assert abs(w_day - w_exp) < 1e-5, (r["month"], r["percentile"], w_day, w_exp)


@pytest.mark.parametrize("site", ["cold", "hot"])
def test_heating_db_days_hit_t_p_and_w(site, request):
    _check_heating_db_days(request.getfixturevalue(site))


def test_very_cold_site_heating_db_humidity_ratio(tmp_path):
    _check_heating_db_days(_run(tmp_path, -27.0))  # January T_p about -33 C


def test_cooling_enthalpy_peak_hour_matches_h_p(hot, cold):
    for res in (hot, cold):
        pairs = [(d, r) for d, r in _enthalpy_pairs(res) if r["type"] == "cooling"]
        assert len(pairs) == 36
        for d, r in pairs:
            h_p = float(r["value"])
            if d["Humidity Condition Type"] == "Enthalpy":
                h_day = float(d["Enthalpy at Maximum Dry-Bulb"])
            else:  # option A: HumidityRatio replaces an out-of-range enthalpy
                tmax = float(d["Maximum Dry-Bulb Temperature"])
                w = float(d["Humidity Ratio at Maximum Dry-Bulb"])
                h_day = float(psychro.enthalpy(tmax, w))
            assert h_day == pytest.approx(h_p, abs=100.0), d["Name"]


def test_cold_site_negative_enthalpy_days_are_written_as_humidity_ratio(very_cold):
    pairs = _enthalpy_pairs(very_cold)
    assert len(pairs) == 60
    written_as_hr = [(d, r) for d, r in pairs if d["Humidity Condition Type"] == "HumidityRatio"]
    assert any(r["type"] == "heating" and float(r["value"]) < 0 for _, r in written_as_hr)
    for d, _ in written_as_hr:
        assert "Original enthalpy" in d["_comment"], d["Name"]
        assert float(d["Humidity Ratio at Maximum Dry-Bulb"]) >= 0.0
        assert d["Enthalpy at Maximum Dry-Bulb"] == ""
        assert " Enthalpy " in d["Name"]  # the name is kept
    for d, _ in pairs:
        if d["Humidity Condition Type"] == "Enthalpy":
            assert 0.0 <= float(d["Enthalpy at Maximum Dry-Bulb"]) <= 130000.0
            assert "Original enthalpy" not in d["_comment"]


def test_humid_site_enthalpy_days_in_range_stay_enthalpy_type(hot):
    pairs = _enthalpy_pairs(hot)
    assert max(float(r["value"]) for _, r in pairs) > 100000.0
    for d, r in pairs:
        assert 0 <= float(r["value"]) <= 130000.0
        assert d["Humidity Condition Type"] == "Enthalpy"
        assert "Original enthalpy" not in d["_comment"]


def test_very_humid_site_raises_request_error_naming_h_p_and_limit_and_writes_no_ddy(tmp_path):
    # fake reanalysis +9 K: peak enthalpy ~ 135000 J/kg needs W ~ 0.036 at the coincident DB
    with pytest.raises(RequestError) as e:
        _run(tmp_path, 9.0)
    msg = str(e.value)
    assert "h_p" in msg and "0.03" in msg and "Max DB" in msg and "humidity ratio" in msg
    assert list((tmp_path / "jobs").glob("*.ddy")) == []


def test_report_carries_enthalpy_of_every_enthalpy_day(cold):
    rep = json.loads(cold.report_json.read_text())
    assert rep["mode"] == "reanalysis"
    assert len(rep["design_days"]["days"]) == 120
    enth = [d for d in rep["design_days"]["days"] if "Enthalpy" in d["name"]]
    assert len(enth) == 60
    assert all("enthalpy_h_p_j_kg" in d["values"] for d in enth)
    assert min(d["values"]["enthalpy_h_p_j_kg"] for d in enth) < 0


# --- uploads ---------------------------------------------------------------------------------


def _upload(tmp_path: Path, epw: Path):
    (tmp_path / "jobs").mkdir()
    return run_ddy_upload(
        {"product": "ddy_upload", "upload_id": "u"},
        epw,
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )


def _flagged_epw(tmp_path: Path, flags: str) -> Path:
    """The TMYx fixture with every source-flag field replaced by ``flags`` (``?9`` or ``A7``)."""
    out = []
    for line in TMYX.read_text().splitlines(keepends=True):
        parts = line.split(",")
        if re.fullmatch(r"\d{4}", parts[0]) and len(parts) > 6:
            parts[5] = flags * (len(parts[5]) // 2)
            line = ",".join(parts)
        out.append(line)
    path = tmp_path / f"flags_{flags.replace('?', 'q')}.epw"
    path.write_text("".join(out))
    return path


def test_typical_year_upload_warns_and_has_no_mode(tmp_path):
    res = _upload(tmp_path, TMYX)
    assert [w.code for w in res.report.warnings] == ["TYPICAL_YEAR_INPUT"]
    assert len(_days(res.files[0].read_text())) == 120
    assert json.loads(res.report_json.read_text())["mode"] is None
    assert UPLOAD_ELIGIBILITY_TEXT in res.report_md.read_text(encoding="utf-8")


def test_amy_upload_has_no_warning(tmp_path):
    (tmp_path / "amy").mkdir()
    amy = run_amy(
        {
            "product": "amy",
            "location": dict(LOCATION),
            "period": {"start": "2023-01-01", "end": "2023-12-31"},
        },
        make_registry(),
        _settings(tmp_path),
        out_dir=tmp_path / "amy",
    )
    epw = next(p for p in amy.files if p.suffix == ".epw")
    sub = tmp_path / "up"
    sub.mkdir()
    res = _upload(sub, epw)
    assert res.report.warnings == []
    assert len(_days(res.files[0].read_text())) == 120


def test_q9_upload_equals_a7_upload_and_is_not_relabelled(tmp_path):
    """``?9`` flags give the same design days as ``A7`` flags and the report never says observed."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    q9 = _upload(a, _flagged_epw(a, "?9"))
    a7 = _upload(b, _flagged_epw(b, "A7"))
    q9_days, a7_days = _days(q9.files[0].read_text()), _days(a7.files[0].read_text())
    assert len(q9_days) == 120
    assert [d["Name"] for d in q9_days] == [d["Name"] for d in a7_days]
    assert [d["Maximum Dry-Bulb Temperature"] for d in q9_days] == [
        d["Maximum Dry-Bulb Temperature"] for d in a7_days
    ]
    md = q9.report_md.read_text(encoding="utf-8")
    assert UPLOAD_ELIGIBILITY_TEXT in md


def test_unreadable_upload_is_a_request_error_and_leaves_no_files(tmp_path):
    bad = tmp_path / "bad.epw"
    bad.write_text("not an epw\n")
    (tmp_path / "jobs").mkdir()
    with pytest.raises(RequestError):
        run_ddy_upload(
            {"product": "ddy_upload", "upload_id": "u"},
            bad,
            _settings(tmp_path),
            out_dir=tmp_path / "jobs",
        )
    assert list((tmp_path / "jobs").iterdir()) == []


def _sparse_month_epw(tmp_path: Path, month: int) -> Path:
    """The TMYx fixture with one month reduced to a single dry-bulb hour a day (others 99.9)."""
    out = []
    for line in TMYX.read_text().splitlines(keepends=True):
        parts = line.split(",")
        keep = re.fullmatch(r"\d{4}", parts[0]) and len(parts) > 6
        if keep and int(parts[1]) == month and parts[3] != "12":
            parts[6] = "99.9"
            line = ",".join(parts)
        out.append(line)
    path = tmp_path / "sparse.epw"
    path.write_text("".join(out))
    return path


def test_upload_with_a_sparse_month_is_a_request_error_and_writes_no_ddy(tmp_path):
    epw = _sparse_month_epw(tmp_path, 7)
    with pytest.raises(RequestError, match="month 7"):
        _upload(tmp_path, epw)
    assert list((tmp_path / "jobs").glob("*.ddy")) == []
