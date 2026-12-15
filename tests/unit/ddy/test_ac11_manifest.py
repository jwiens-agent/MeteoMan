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


# ---- round 1: hour labels, absolute integrity gate ---------------------------------------------


def _write_ref(tmp_path, mutate=None):
    """Copy north_ts1.csv rows, optionally mutated by ``mutate(rows)``."""
    import csv

    src = dpc.REFERENCE_DIR / "north_ts1.csv"
    with src.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if mutate:
        mutate(rows)
    out = tmp_path / "north_ts1.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)
    return out


def test_reader_accepts_the_committed_references():
    for name in [f"{s}_ts{t}.csv" for s in ("north", "south") for t in (1, 4)]:
        days = dpc.read_reference_csv(dpc.REFERENCE_DIR / name)
        assert all(len(v) == 24 for d in days.values() for v in d.values())


def test_reader_rejects_swapped_hour_labels(tmp_path):
    def swap(rows):  # rows[0] header; rows[1], rows[2] are hours 1 and 2 of the first day
        rows[1][1], rows[2][1] = rows[2][1], rows[1][1]

    with pytest.raises(ValueError, match=r"north_ts1\.csv.*row 2.*hour label '2'"):
        dpc.read_reference_csv(_write_ref(tmp_path, swap))


def test_reader_rejects_rows_reordered_with_their_labels(tmp_path):
    def reorder(rows):
        rows[1], rows[2] = rows[2], rows[1]

    with pytest.raises(ValueError, match="row 2"):
        dpc.read_reference_csv(_write_ref(tmp_path, reorder))


def test_reader_rejects_a_duplicated_hour(tmp_path):
    def dup(rows):
        rows[3][1] = "2"

    with pytest.raises(ValueError, match=r"row 4.*expected 3"):
        dpc.read_reference_csv(_write_ref(tmp_path, dup))


def test_reader_rejects_a_missing_hour(tmp_path):
    def drop(rows):
        del rows[5]  # hour 5 of the first day

    with pytest.raises(ValueError, match=r"north_ts1\.csv.*hour label '6', expected 5"):
        dpc.read_reference_csv(_write_ref(tmp_path, drop))


def test_reader_rejects_a_short_final_day(tmp_path):
    def cut(rows):
        del rows[-1]

    with pytest.raises(ValueError, match="23 rows, expected 24"):
        dpc.read_reference_csv(_write_ref(tmp_path, cut))


def test_reader_rejects_a_split_environment_block(tmp_path):
    def split(rows):
        # move hours 13..24 of the first day to the end of the file
        moved = rows[13:25]
        del rows[13:25]
        rows.extend(moved)

    with pytest.raises(ValueError, match=r"north_ts1\.csv.*row 158.*not contiguous"):
        dpc.read_reference_csv(_write_ref(tmp_path, split))


def test_reader_names_the_environment_in_the_error(tmp_path):
    def swap(rows):
        rows[1][1], rows[2][1] = rows[2][1], rows[1][1]

    first_env = dpc.design_day_names((dpc.CASE_DIR / "north.ddy").read_text(encoding="utf-8"))[0]
    with pytest.raises(ValueError) as exc:
        dpc.read_reference_csv(_write_ref(tmp_path, swap))
    assert repr(first_env) in str(exc.value)


def _days():
    return dpc.read_reference_csv(dpc.REFERENCE_DIR / "north_ts1.csv")


def test_gate_passes_identical_data():
    assert dpc.compare_days(_days(), _days(), "x") == []


def test_gate_is_absolute_1e9_and_fails_a_5e5_pressure_edit():
    committed, fresh = _days(), _days()
    env = next(iter(fresh))
    assert 80000 < fresh[env]["pressure"][0] < 90000 or fresh[env]["pressure"][0] > 1000
    fresh[env]["pressure"][0] += 5e-5
    problems = dpc.compare_days(committed, fresh, "north_ts1.csv")
    assert len(problems) == 1 and "pressure hour 1" in problems[0]


def test_gate_accepts_a_change_within_1e9_and_rejects_one_above():
    committed, fresh = _days(), _days()
    env = next(iter(fresh))
    fresh[env]["dry_bulb"][3] += 5e-10
    assert dpc.compare_days(committed, fresh, "x") == []
    fresh[env]["dry_bulb"][3] += 2e-9
    assert len(dpc.compare_days(committed, fresh, "x")) == 1


def test_gate_reports_missing_days_and_nan():
    committed, fresh = _days(), _days()
    env = next(iter(fresh))
    fresh[env]["dni"][0] = float("nan")
    assert any("dni hour 1" in p for p in dpc.compare_days(committed, fresh, "x"))
    del fresh[env]
    assert any("days differ" in p for p in dpc.compare_days(committed, fresh, "x"))
