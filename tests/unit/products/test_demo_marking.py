"""Demo data marking (Cleanup 7, T30 design note 1): synthetic output says it is synthetic.

``Settings.fake_sources`` (``METEOMAN_FAKE_SOURCES=1``) marks every product file; a real-source
configuration (``fake_sources`` false) has no marker and keeps the real attribution.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from support.synth import CHICAGO, make_registry

from meteoman.core.config import Settings
from meteoman.products import run_amy
from meteoman.products.ddy import run_ddy
from meteoman.products.tmy import run_tmy
from meteoman.report.codes import CODES, SYNTHETIC_CODE, SYNTHETIC_MARKER

LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": CHICAGO.name,
}
REAL_PROVIDERS = ("NOAA", "NASA", "Copernicus", "ECMWF")
# an EPW header line is comma separated, so the writer turns the marker comma into a semicolon
EPW_MARKER = SYNTHETIC_MARKER.replace(",", ";")


def marker_in(name: str, text: str) -> bool:
    return (EPW_MARKER if name.endswith(".epw") else SYNTHETIC_MARKER) in text


def _settings(tmp_path: Path, *, fake: bool) -> Settings:
    return Settings(
        data_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        jobs_dir=tmp_path / "jobs",
        fake_sources=fake,
    )


def _run(product: str, tmp_path: Path, *, fake: bool):
    (tmp_path / "jobs").mkdir()
    settings = _settings(tmp_path, fake=fake)
    out = tmp_path / "jobs"
    if product == "amy":
        req = {
            "product": "amy",
            "location": dict(LOCATION),
            "period": {"start": "2022-02-01", "end": "2022-02-14"},
        }
        return run_amy(req, make_registry(), settings, out_dir=out)
    if product == "tmy":
        req = {
            "product": "tmy",
            "location": dict(LOCATION),
            "period": {"start_year": 2019, "end_year": 2024},
        }
        return run_tmy(req, make_registry(), settings, out_dir=out)
    req = {
        "product": "ddy",
        "location": dict(LOCATION),
        "period": {"start_year": 2019, "end_year": 2024},
    }
    return run_ddy(req, make_registry(), settings, out_dir=out)


def _texts(res) -> dict[str, str]:
    paths = [*res.files, res.report_json, res.report_md]
    return {p.name: p.read_text(encoding="utf-8") for p in paths if p.suffix != ".csv"}


@pytest.mark.parametrize("product", ["amy", "tmy", "ddy"])
def test_demo_files_carry_the_marker_and_no_real_provider(tmp_path, product):
    res = _run(product, tmp_path, fake=True)
    texts = _texts(res)
    assert texts
    for name, text in texts.items():
        assert marker_in(name, text), name
        for provider in REAL_PROVIDERS:
            assert provider not in text, (name, provider)
    assert res.report.warnings[0].code == SYNTHETIC_CODE
    assert all(s.attribution.startswith(SYNTHETIC_MARKER) for s in res.report.sources)


def test_epw_marker_is_in_comments_1(tmp_path):
    res = _run("amy", tmp_path, fake=True)
    epw = next(p for p in res.files if p.suffix == ".epw").read_text(encoding="utf-8")
    (line,) = [x for x in epw.splitlines() if x.startswith("COMMENTS 1,")]
    assert line.startswith(f"COMMENTS 1,{EPW_MARKER}")


def test_ddy_marker_is_a_header_comment(tmp_path):
    res = _run("ddy", tmp_path, fake=True)
    ddy = next(p for p in res.files if p.suffix == ".ddy").read_text(encoding="utf-8")
    assert ddy.splitlines()[0] == f"! {SYNTHETIC_MARKER}"


def test_report_md_starts_with_the_marker(tmp_path):
    res = _run("tmy", tmp_path, fake=True)
    md = res.report_md.read_text(encoding="utf-8")
    assert SYNTHETIC_MARKER in md.split("## Site")[0]
    assert SYNTHETIC_CODE in CODES


@pytest.mark.parametrize("product", ["amy", "tmy", "ddy"])
def test_real_source_configuration_has_no_marker(tmp_path, product):
    res = _run(product, tmp_path, fake=False)
    for name, text in _texts(res).items():
        assert "SYNTHETIC" not in text.upper(), name
    assert SYNTHETIC_CODE not in {w.code for w in res.report.warnings}
    assert not any(s.attribution.startswith(SYNTHETIC_MARKER) for s in res.report.sources)
