"""Tester checks for Cleanup 4 (PR #36), with inputs different from the developer's tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
from support.synth import make_registry

from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.epw.reader import read_epw_file
from meteoman.products import RequestError, common, run_amy
from meteoman.products.ddy import run_ddy, run_ddy_upload
from meteoman.products.tmy import run_tmy
from meteoman.sources.fake import FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry

ROOT = Path(__file__).resolve().parents[2]


def _settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=tmp_path / "jobs")


def _req(start: str, end: str) -> dict:
    return {
        "product": "amy",
        "location": {"station_id": "USW00094846", "tz_offset_h": -6.0},
        "mode": "station",
        "period": {"start": start, "end": end},
    }


class _Holey(FakeSolarAdapter):
    """Solar with NaN holes at fixed (year, month, day, hour) instants (my own, not the dev's)."""

    HOLES = {
        (2023, 3, 10, 17),
        (2023, 3, 10, 18),
        (2023, 12, 20, 17),
        (2023, 12, 20, 18),
        (2023, 12, 20, 19),
    }

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        idx = data.frame.index
        rows = [i for i, t in enumerate(idx) if (t.year, t.month, t.day, t.hour) in self.HOLES]
        assert rows or year != 2023
        data.frame.iloc[rows, data.frame.columns.get_loc(v.GHI)] = np.nan
        return data


def _run(tmp_path, start, end):
    (tmp_path / "jobs").mkdir(exist_ok=True)
    registry = SourceRegistry.fakes(station=FakeStationAdapter(), solar=_Holey())
    return run_amy(_req(start, end), registry, _settings(tmp_path), out_dir=tmp_path / "jobs")


def _gap_msgs(res):
    return [w.message for w in res.report.warnings if w.code == "GAPS_UNFILLED"]


# --- T20 m1: warnings follow the delivered rows ------------------------------------------------


def test_hole_in_another_month_gives_no_gap_warning(tmp_path):
    res = _run(tmp_path, "2023-07-01", "2023-07-31")
    assert _gap_msgs(res) == []
    assert "GAPS_UNFILLED" not in read_epw_file(res.files[0]).header.comments_2
    assert "GAPS_UNFILLED" not in res.report_md.read_text(encoding="utf-8")


def test_hole_in_delivered_month_is_counted_for_those_rows_only(tmp_path):
    res = _run(tmp_path, "2023-03-01", "2023-03-31")
    (msg,) = _gap_msgs(res)
    assert msg.startswith("ghi_wh_m2: 2 hour(s)")  # March's 2 holes, not December's 3 as well
    assert "GAPS_UNFILLED" in read_epw_file(res.files[0]).header.comments_2


def test_two_months_with_both_holes_count_five(tmp_path):
    res = _run(tmp_path, "2023-03-01", "2023-12-31")
    (msg,) = _gap_msgs(res)
    assert msg.startswith("ghi_wh_m2: 5 hour(s)")


def test_warning_follows_each_delivered_file(tmp_path):
    # Dec 2023 (hole) + Jan 2024 (no hole): the 2023 file warns, the 2024 file does not
    res = _run(tmp_path, "2023-12-01", "2024-01-31")
    assert len(res.files) == 2
    assert "GAPS_UNFILLED" in read_epw_file(res.files[0]).header.comments_2
    assert "GAPS_UNFILLED" not in read_epw_file(res.files[1]).header.comments_2


# --- T20 m3 / m4: attributions, fill counts ----------------------------------------------------


def test_ghcnh_and_timezonefinder_attributions_in_comments(tmp_path):
    (tmp_path / "jobs").mkdir()
    req = _req("2023-09-01", "2023-09-15")
    del req["location"]["tz_offset_h"]
    res = run_amy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")
    by_key = {s.key: s for s in res.report.sources}
    assert {"ghcnh", "timezonefinder"} <= set(by_key)
    c1 = read_epw_file(res.files[0]).header.comments_1
    for key in ("ghcnh", "timezonefinder"):
        assert by_key[key].name in c1
        assert by_key[key].attribution.replace(",", ";") in c1


def test_fill_counts_and_qc_cover_only_the_delivered_month(tmp_path):
    # my own input: an outage in March, a request for September
    (tmp_path / "jobs").mkdir()
    registry = make_registry(gaps=[("2023-03-05", "2023-03-09")])
    res = run_amy(
        _req("2023-09-01", "2023-09-30"),
        registry,
        _settings(tmp_path),
        out_dir=tmp_path / "jobs",
    )
    assert all((s.year, s.month) == (2023, 9) for s in res.report.fill)
    assert res.report.qc and max(q.n_values for q in res.report.qc) == 30 * 24


# --- T20 m5: bad option/period types in each runner --------------------------------------------

_LOC = {"station_id": "USW00094846", "tz_offset_h": -6.0}


@pytest.mark.parametrize(
    ("runner", "period"),
    [
        (run_amy, {"start": "2023-01-01", "end": "2023-01-31"}),
        (run_tmy, {"start_year": 2000, "end_year": 2020}),
        (run_ddy, {"start_year": 2000, "end_year": 2020}),
    ],
    ids=["amy", "tmy", "ddy"],
)
@pytest.mark.parametrize(
    "options",
    [
        {"short_gap_hours": 1.5},
        {"short_gap_hours": "2"},
        {"short_gap_hours": [2]},
        {"max_fill_share": "0.2"},
        {"max_fill_share": False},
        ["short_gap_hours"],
        7,
    ],
)
def test_runner_bad_option_types_are_request_errors(runner, period, options):
    req = {"product": "x", "location": _LOC, "period": period, "options": options}
    with pytest.raises(RequestError):
        runner(req, None, None, out_dir=None)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", ["2023/01/01", "01-01-2023", "2023-1-01", "2023-13-01", 1.5, ""])
@pytest.mark.parametrize("key", ["start", "end"])
def test_amy_malformed_periods_are_request_errors(key, bad):
    period = {"start": "2023-01-01", "end": "2023-01-31", key: bad}
    req = {"product": "amy", "location": _LOC, "mode": "station", "period": period}
    with pytest.raises(RequestError):
        run_amy(req, None, None, out_dir=None)  # type: ignore[arg-type]


@pytest.mark.parametrize("runner", [run_tmy, run_ddy], ids=["tmy", "ddy"])
@pytest.mark.parametrize("bad", [1999.25, "2000", False, [2000]])
@pytest.mark.parametrize("key", ["start_year", "end_year"])
def test_year_runners_reject_bad_year_types(runner, key, bad):
    period = {"start_year": 2000, "end_year": 2020, key: bad}
    req = {"product": "x", "location": _LOC, "period": period}
    with pytest.raises(RequestError):
        runner(req, None, None, out_dir=None)  # type: ignore[arg-type]


def test_integral_floats_are_accepted_by_the_helpers():
    assert common.whole_number(4.0, "x") == 4
    assert common.processing_options({"options": {"short_gap_hours": 2.0}}).short_gap_hours == 2


def test_upload_runner_rejects_a_garbage_file_as_request_error(tmp_path):
    bad = tmp_path / "not_an_epw.epw"
    bad.write_text("garbage\n", encoding="utf-8")
    with pytest.raises(RequestError):
        run_ddy_upload({"product": "ddy_upload"}, bad, _settings(tmp_path), out_dir=tmp_path)


# --- housekeeping ------------------------------------------------------------------------------


def test_gitignore_ignores_pytest_of_dirs():
    r = subprocess.run(["git", "check-ignore", "-q", "pytest-of-someone/x"], cwd=ROOT, check=False)
    assert r.returncode == 0
