"""EnergyPlus acceptance check (T8, SPEC AC4/D6).

A synthetic year of hourly data goes through the T5 EPW writer, a set of design days through the
T7 DDY writer, and ``scripts/eplus_check.py`` runs EnergyPlus on both (sizing run with the DDY,
annual run with the EPW). The tests marked ``eplus`` need an EnergyPlus 26.2 install in
``ENERGYPLUS_DIR`` and skip, with a message naming the variable, when it is not set. CI runs
them with ``uv run pytest -m eplus``. The ``parse_err`` tests need no EnergyPlus.
"""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.ddy import DdyFile, DesignDay, ddy_text
from meteoman.epw import from_hourly, write_epw

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("eplus_check", ROOT / "scripts" / "eplus_check.py")
chk = importlib.util.module_from_spec(_spec)
sys.modules["eplus_check"] = chk
_spec.loader.exec_module(chk)

SITE = Site(
    lat=41.98,
    lon=-87.92,
    elevation_m=201.8,
    tz_offset_h=-6.0,
    name="Chicago Ohare Intl Ap",
    country="USA",
    station_id="725300",
    wmo_id="725300",
)

needs_eplus = pytest.mark.eplus


@pytest.fixture(scope="module")
def eplus_dir() -> str:
    path = os.environ.get(chk.ENV_VAR)
    if not path:
        pytest.skip(f"{chk.ENV_VAR} is not set: point it at an EnergyPlus 26.2 install to run this")
    if not (Path(path) / "energyplus").is_file():
        pytest.skip(f"{chk.ENV_VAR}={path} has no energyplus executable")
    return path


# ---- synthetic inputs --------------------------------------------------------------------


def synthetic_hourly(year: int = 2023) -> HourlyData:
    """A smooth, physically plausible Chicago-like year on the site's LST grid (8760 rows)."""
    n = 8760
    # Interval ends: LST hour 1 of Jan 1 is 07:00 UTC for UTC-6.
    idx = pd.date_range(f"{year}-01-01 07:00", periods=n, freq="h", tz="UTC")
    h = HourlyData.empty(idx)
    lst = idx.tz_convert("Etc/GMT+6")
    doy = np.asarray(lst.day_of_year, dtype=float)
    hour_mid = np.asarray(lst.hour, dtype=float) - 0.5  # local hour at the interval midpoint
    hour_mid = np.where(hour_mid < 0, hour_mid + 24, hour_mid)

    seasonal = -np.cos(2 * np.pi * (doy - 15) / 365)  # coldest mid-January
    diurnal = -np.cos(2 * np.pi * (hour_mid - 3) / 24)  # coolest 03:00, warmest 15:00
    temp = 10.0 + 17.0 * seasonal + 5.0 * diurnal
    dew = temp - 5.0 - 2.0 * (1 - seasonal) / 2
    pressure = 98900.0 + 300.0 * np.sin(2 * np.pi * doy / 17)
    wind_speed = 4.0 + 1.5 * np.sin(2 * np.pi * doy / 7) + 0.5 * diurnal
    wind_dir = (180.0 + 90.0 * np.sin(2 * np.pi * doy / 11)) % 360
    rh = 100 * np.exp(17.625 * dew / (243.04 + dew) - 17.625 * temp / (243.04 + temp))

    decl = np.radians(23.45) * np.sin(2 * np.pi * (284 + doy) / 365)
    lat = np.radians(SITE.lat)
    hour_angle = np.radians(15.0 * (hour_mid - 12.0))
    sin_elev = np.sin(lat) * np.sin(decl) + np.cos(lat) * np.cos(decl) * np.cos(hour_angle)
    sin_elev = np.clip(sin_elev, 0.0, None)
    dni = np.where(sin_elev > 0.05, 700.0 * sin_elev**0.3, 0.0)
    dhi = 110.0 * sin_elev
    ghi = dni * sin_elev + dhi
    cover = np.round(5 + 4 * np.sin(2 * np.pi * doy / 5)).clip(0, 10)

    cols = {
        v.DRY_BULB: temp,
        v.DEW_POINT: dew,
        v.REL_HUMIDITY: rh.clip(5, 100),
        v.PRESSURE: pressure,
        v.WIND_SPEED: wind_speed.clip(0, None),
        v.WIND_DIR: wind_dir,
        v.TOTAL_SKY: cover,
        v.OPAQUE_SKY: cover,
        v.PRECIP: np.zeros(n),
        v.GHI: ghi,
        v.DNI: dni,
        v.DHI: dhi,
    }
    for name, values in cols.items():
        h.values[name] = values
        h.flags[name] = np.full(n, Flag.OBSERVED, dtype=np.uint8)
    return h


def synthetic_design_days() -> list[DesignDay]:
    """Design days covering every writer path (PLAN §3.7, owner decision on enthalpy).

    * cooling DB day (WetBulb) and heating DB day (WetBulb);
    * cooling enthalpy day, 78 500 J/kg, in range: written as ``Enthalpy``;
    * heating enthalpy day, -9 650 J/kg, negative: re-encoded as ``HumidityRatio``;
    * a second in-range enthalpy day (winter, 8 000 J/kg).
    """
    common = {"pressure_pa": 98900.0, "wind_dir_deg": 230.0}
    return [
        DesignDay(
            month=7,
            kind="Cooling",
            metric="DB",
            percentile=0.4,
            max_db_c=33.3,
            daily_range_k=10.2,
            wind_speed_ms=4.6,
            wet_bulb_c=23.8,
            **common,
        ),
        DesignDay(
            month=7,
            kind="Cooling",
            metric="Enthalpy",
            percentile=0.4,
            max_db_c=30.5,
            daily_range_k=9.1,
            wind_speed_ms=3.9,
            enthalpy_j_kg=78500.0,
            **common,
        ),
        DesignDay(
            month=1,
            kind="Heating",
            metric="DB",
            percentile=99.6,
            max_db_c=-12.2,
            daily_range_k=8.4,
            wind_speed_ms=4.1,
            wet_bulb_c=-13.5,
            **common,
        ),
        DesignDay(
            month=1,
            kind="Heating",
            metric="Enthalpy",
            percentile=99.6,
            max_db_c=-13.7,
            daily_range_k=8.4,
            wind_speed_ms=4.3,
            enthalpy_j_kg=-9650.0,
            **common,
        ),
        DesignDay(
            month=2,
            kind="Heating",
            metric="Enthalpy",
            percentile=99.0,
            max_db_c=0.5,
            daily_range_k=7.0,
            wind_speed_ms=4.0,
            enthalpy_j_kg=8000.0,
            **common,
        ),
    ]


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> tuple[Path, Path]:
    """The synthetic year as an EPW (T5) and the design days as a DDY (T7)."""
    out = tmp_path_factory.mktemp("generated")
    epw = from_hourly(SITE, synthetic_hourly(), comments=("MeteoMan eplus check", "synthetic"))
    epw_path = out / "synthetic.epw"
    write_epw(epw, epw_path)
    ddy_path = out / "synthetic.ddy"
    ddy_path.write_text(ddy_text(DdyFile(SITE, synthetic_design_days())), encoding="utf-8")
    return epw_path, ddy_path


# ---- tests that do not need EnergyPlus ---------------------------------------------------


def test_ddy_covers_both_enthalpy_encodings(generated):
    """The DDY under test holds an in-range Enthalpy day and a negative-h re-encoded day."""
    text = generated[1].read_text(encoding="utf-8")
    assert len(re.findall(r"^\s*\S.*!- Humidity Condition Type\s*$", text, re.M)) == 5
    assert re.search(r"^\s*Enthalpy,\s*!- Humidity Condition Type", text, re.M)
    assert re.search(r"^\s*HumidityRatio,\s*!- Humidity Condition Type", text, re.M)
    assert "re-encoded" in text.lower() or "humidity ratio" in text.lower()


def test_parse_err_classifies_messages():
    err = (
        "Program Version,EnergyPlus, Version 26.2.0\n"
        "   ** Warning ** Something minor\n"
        "   **   ~~~   ** more detail\n"
        "   ** Severe  ** Bad field\n"
        "   **   ~~~   ** in object X\n"
        "   ** Fatal  ** Program terminates\n"
        "   *************** EnergyPlus Terminated--Fatal Error Detected.\n"
    )
    severe, fatal, warnings, completed = chk.parse_err(err)
    assert severe == ["Bad field | in object X"]
    assert fatal == ["Program terminates"]
    assert warnings == ["Something minor | more detail"]
    assert not completed


def test_parse_err_clean_run():
    err = (
        "   ** Warning ** x\n"
        "   *************** EnergyPlus Completed Successfully-- 1 Warning; 0 Severe Errors\n"
    )
    severe, fatal, warnings, completed = chk.parse_err(err)
    assert (severe, fatal, completed) == ([], [], True)
    assert warnings == ["x"]


def test_missing_env_var_message(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv(chk.ENV_VAR, raising=False)
    f = tmp_path / "x"
    f.write_text("")
    assert chk.main([str(f), str(f)]) == 2
    assert chk.ENV_VAR in capsys.readouterr().err


# ---- tests that run EnergyPlus -----------------------------------------------------------


@needs_eplus
def test_generated_files_run_without_severe_errors(generated, eplus_dir, tmp_path):
    """AC4: sizing run with the DDY and annual run with the EPW, no severe or fatal errors."""
    epw, ddy = generated
    results = chk.run_check(epw, ddy, eplus_dir, tmp_path)
    report = chk.summary(results)
    assert [r.name for r in results] == ["sizing run (DDY)", "annual run (EPW)"]
    for r in results:
        assert r.severe == [] and r.fatal == [], report
        assert r.completed and r.returncode == 0, report
    # The annual run really simulated the weather file: it reports 8760 more hourly rows of the
    # outdoor dry bulb (report id 7) than the design-day-only run.
    assert _hourly_rows(tmp_path / "annual") - _hourly_rows(tmp_path / "sizing") == 8760


def _hourly_rows(run_dir: Path) -> int:
    """Number of data rows of the first Output:Variable (report id 7) in ``eplusout.eso``."""
    eso = (run_dir / "eplusout.eso").read_text(encoding="utf-8", errors="replace")
    return sum(1 for line in eso.splitlines() if line.startswith("7,") and "!" not in line)


@needs_eplus
def test_script_exits_zero_on_generated_files(generated, eplus_dir, monkeypatch, capsys):
    monkeypatch.setenv(chk.ENV_VAR, eplus_dir)
    assert chk.main([str(generated[0]), str(generated[1])]) == 0
    assert "FAILED" not in capsys.readouterr().out


@needs_eplus
def test_script_exits_nonzero_on_broken_ddy(generated, eplus_dir, monkeypatch, capsys, tmp_path):
    """A DDY with a severe error (wind speed far outside the IDD range) fails the check."""
    epw, ddy = generated
    text = ddy.read_text(encoding="utf-8")
    broken = re.sub(
        r"^(\s*)[\d.]+(,\s*!- Wind Speed \{m/s\})", r"\g<1>999\2", text, count=1, flags=re.M
    )
    assert broken != text, "could not break the DDY: Wind Speed field not found"
    broken_path = tmp_path / "broken.ddy"
    broken_path.write_text(broken, encoding="utf-8")
    monkeypatch.setenv(chk.ENV_VAR, eplus_dir)
    assert chk.main([str(epw), str(broken_path)]) == 1
    out = capsys.readouterr().out
    assert "SEVERE" in out and "FAILED" in out
