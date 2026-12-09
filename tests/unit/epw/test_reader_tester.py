"""Tester cases for T6: real third-party TMYx quirks found by a manual read check.

Inputs are derived in memory from the hand-built fixture; no third-party file is stored.
"""

from pathlib import Path

from meteoman.epw.reader import read_epw

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "epw" / "real_year_small.epw"


def _lines() -> list[str]:
    return FIX.read_text().splitlines()


def test_ground_layer_with_blank_soil_properties_is_accepted():
    # Real TMYx files write ".5,,,,10.80,..." (blank conductivity/density/specific heat).
    lines = _lines()
    assert lines[3].startswith("GROUND TEMPERATURES,1,0.5,1.4,1800.0,1200.0,")
    lines[3] = lines[3].replace("0.5,1.4,1800.0,1200.0", ".5,,,", 1)
    read_epw("\n".join(lines) + "\n")


def test_zenith_luminance_above_9999_is_accepted():
    # Real TMYx files contain zenith luminance values such as 10175 or 12884 cd/m2.
    lines = _lines()
    row = lines[8].split(",")
    assert row[19] == "9999"
    row[19] = "10175"
    lines[8] = ",".join(row)
    read_epw("\n".join(lines) + "\n")
