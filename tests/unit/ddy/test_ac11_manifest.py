"""Offline checks of the AC11 harness (T36): manifest hashes, case files, SQL reader, model copy.

None of this needs EnergyPlus. The EnergyPlus side is ``tests/eplus/test_ddy_profiles_eplus.py``.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "ddy_profile_check", ROOT / "scripts" / "ddy_profile_check.py"
)
dpc = importlib.util.module_from_spec(_spec)
sys.modules["ddy_profile_check"] = dpc
_spec.loader.exec_module(dpc)

MANIFEST = dpc.REFERENCE_DIR / dpc.MANIFEST_NAME


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_manifest_sha256_matches_the_case_files():
    inputs = _manifest()["inputs"]
    assert sorted(inputs) == sorted(dpc.CASE_FILES)
    for name, digest in inputs.items():
        actual = hashlib.sha256((dpc.CASE_DIR / name).read_bytes()).hexdigest()
        assert actual == digest, f"{name} changed: re-capture the EnergyPlus references"


def test_manifest_lists_one_reference_per_case_file_and_timestep():
    expected = sorted(
        dpc.reference_name(dpc.CASE_DIR / n, ts) for n in dpc.CASE_FILES for ts in dpc.TIMESTEPS
    )
    assert _manifest()["references"] == expected
    assert _manifest()["energyplus_version"]


def test_every_ac11_ddy_in_the_case_dir_is_a_listed_case_file():
    assert sorted(p.name for p in dpc.CASE_DIR.glob("*.ddy")) == sorted(dpc.CASE_FILES)


def test_case_matrix_day_counts_and_names():
    north = dpc.design_day_names((dpc.CASE_DIR / "north.ddy").read_text(encoding="utf-8"))
    south = dpc.design_day_names((dpc.CASE_DIR / "south.ddy").read_text(encoding="utf-8"))
    assert [n.split()[2] for n in north] == [f"N{i}" for i in range(1, 8)]
    assert [n.split()[2] for n in south] == [f"S{i}" for i in range(1, 5)]
    assert len({n.lower() for n in north + south}) == 11


def test_case_files_have_the_documented_sites_and_humidity_types():
    north = (dpc.CASE_DIR / "north.ddy").read_text(encoding="utf-8")
    south = (dpc.CASE_DIR / "south.ddy").read_text(encoding="utf-8")
    assert "-7.0," in north and "1650.0;" in north and "39.8," in north
    assert "9.5," in south and "-34.9," in south
    for kind in ("WetBulb", "DewPoint", "Enthalpy", "HumidityRatio"):
        assert f"    {kind}," in north
    for kind in ("ASHRAETau,", "ASHRAETau2017,", "ASHRAEClearSky,"):
        assert kind in north and kind in south


def test_build_model_sets_timestep_and_requests_every_variable_once():
    text = dpc.build_model(1)
    assert "Timestep, 1;" in text and "Timestep, 4;" not in text
    assert "Output:SQLite, Simple;" in text
    for name, _unit in dpc.VARIABLES.values():
        n = sum(
            1
            for ln in text.splitlines()
            if ln.lower().startswith("output:variable, environment,") and f", {name}," in ln
        )
        assert n == 1, name
    assert "Timestep, 4;" in dpc.build_model(None)


def test_minimal_model_is_unchanged_on_disk():
    assert "Timestep, 4;" in dpc.chk.MODEL.read_text(encoding="utf-8")
    assert "SQLite" not in dpc.chk.MODEL.read_text(encoding="utf-8")


def _fake_sql(path: Path, hours: int = 24) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE ReportDataDictionary (ReportDataDictionaryIndex INTEGER, KeyValue TEXT,
            Name TEXT, ReportingFrequency TEXT);
        CREATE TABLE ReportData (TimeIndex INTEGER, ReportDataDictionaryIndex INTEGER,
            Value REAL);
        CREATE TABLE Time (TimeIndex INTEGER, EnvironmentPeriodIndex INTEGER, WarmupFlag INTEGER);
        CREATE TABLE EnvironmentPeriods (EnvironmentPeriodIndex INTEGER, EnvironmentName TEXT);
        INSERT INTO EnvironmentPeriods VALUES (1, 'AC11 NORTH N1 JUL');
        INSERT INTO ReportDataDictionary VALUES (1, 'Environment',
            'Site Outdoor Air Drybulb Temperature', 'Hourly');
        INSERT INTO ReportDataDictionary VALUES (2, 'Environment',
            'Site Outdoor Air Drybulb Temperature', 'Daily');
        INSERT INTO ReportDataDictionary VALUES (3, 'Zone 1', 'Zone Air Temperature', 'Hourly');
        """
    )
    for h in range(hours):
        con.execute("INSERT INTO Time VALUES (?, 1, 0)", (h + 1,))
        con.execute("INSERT INTO ReportData VALUES (?, 1, ?)", (h + 1, 10.0 + h / 3))
        con.execute("INSERT INTO ReportData VALUES (?, 3, 99.0)", (h + 1,))
    con.execute("INSERT INTO Time VALUES (100, 1, 1)")  # a warm-up row is ignored
    con.execute("INSERT INTO ReportData VALUES (100, 1, -1.0)")
    con.commit()
    con.close()


def test_read_sql_returns_hourly_values_per_environment(tmp_path):
    sql = tmp_path / "eplusout.sql"
    _fake_sql(sql)
    days, names = dpc.read_sql(sql)
    assert list(days) == ["ac11 north n1 jul"]
    assert names["ac11 north n1 jul"] == "AC11 NORTH N1 JUL"
    assert list(days["ac11 north n1 jul"]) == ["dry_bulb"]
    values = days["ac11 north n1 jul"]["dry_bulb"]
    assert len(values) == 24 and values[0] == 10.0 and values[23] == pytest.approx(10 + 23 / 3)


def test_missing_variables_and_rdd_parsing(tmp_path):
    rdd = tmp_path / "eplusout.rdd"
    lines = [
        "Program Version,EnergyPlus, Version 26.2, YMD=2026.01.01",
        "Var Type (reported time step),Var Report Type,Variable Name [Units]",
    ]
    lines += [f"Zone,Average,{n} [x]" for n, _ in dpc.VARIABLES.values()]
    rdd.write_text("\n".join(lines) + "\n", encoding="utf-8")
    names = dpc.read_rdd_variables(rdd)
    assert dpc.missing_variables(names) == []
    assert dpc.missing_variables(names[:-1]) == [dpc.VARIABLES["altitude"][0]]


def test_reference_csv_round_trip_keeps_full_precision(tmp_path):
    class Cap:
        ddy = dpc.CASE_DIR / "south.ddy"
        timestep = 1
        days = {}

    names = dpc.design_day_names(Cap.ddy.read_text(encoding="utf-8"))
    Cap.days = {
        n.lower(): {
            k: [0.1 * (h + 1) + i / 7 for h in range(24)] for i, k in enumerate(dpc.VARIABLES)
        }
        for n in names
    }
    path = tmp_path / "ref.csv"
    dpc.write_reference_csv(Cap, path)
    back = dpc.read_reference_csv(path)
    assert sorted(back) == sorted(n.lower() for n in names)
    for n in names:
        assert back[n.lower()] == Cap.days[n.lower()]


def test_script_exits_2_without_an_install(monkeypatch, capsys):
    monkeypatch.delenv(dpc.chk.ENV_VAR, raising=False)
    assert dpc.main(["--capture-refs", "x"]) == 2
    assert dpc.chk.ENV_VAR in capsys.readouterr().err


def test_committed_references_exist_with_24_hours_per_case_day():
    for name in _manifest()["references"]:
        path = dpc.REFERENCE_DIR / name
        assert path.is_file(), name
        committed = dpc.read_reference_csv(path)
        case = dpc.CASE_DIR / (name.split("_ts")[0] + ".ddy")
        days = dpc.design_day_names(case.read_text(encoding="utf-8"))
        assert sorted(committed) == sorted(d.lower() for d in days)
        for day in committed.values():
            assert all(len(v) == 24 for v in day.values())


def test_committed_references_are_physically_plausible():
    for name in _manifest()["references"]:
        for day in dpc.read_reference_csv(dpc.REFERENCE_DIR / name).values():
            assert all(-30.0 < t < 45.0 for t in day["dry_bulb"])
            assert all(0.0 <= w < 0.04 for w in day["humidity_ratio"])
            assert all(60000.0 < p < 105000.0 for p in day["pressure"])
            assert all(0.0 <= x < 1400.0 for x in day["dni"] + day["dhi"])
            assert all(-90.0 <= a <= 90.0 for a in day["altitude"])
