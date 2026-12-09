"""Real-third-party quirks, derived in memory from the hand-built fixtures."""

from pathlib import Path

from meteoman.epw.reader import read_epw
from meteoman.epw.typical import detect_typical

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "epw" / "real_year_small.epw"


def test_blank_soil_properties_read_as_none():
    lines = FIX.read_text().splitlines()
    lines[3] = lines[3].replace("0.5,1.4,1800.0,1200.0", ".5,,,", 1)
    layer = read_epw("\n".join(lines) + "\n").header.ground_temperatures[0]
    assert (layer.depth_m, layer.conductivity, layer.density, layer.specific_heat) == (
        0.5,
        None,
        None,
        None,
    )


def test_location_source_naming_tmyx_counts_as_name_reason():
    lines = FIX.read_text().splitlines()
    parts = lines[0].split(",")
    parts[4] = "SRC-TMYx"
    lines[0] = ",".join(parts)
    verdict = detect_typical(read_epw("\n".join(lines) + "\n"))
    assert verdict.is_typical and "name" in verdict.codes
