"""T22 fix round 1: usable years, hold note, and fill totals on the same rows."""

from __future__ import annotations

import re

import pytest
from support.synth import make_registry
from test_tmy import _request, _run, _station_request

from meteoman.epw.reader import read_epw_file
from meteoman.products.tmy import HOLD_NOTE, RequestRejected


def _fill_total(report, attr: str) -> int:
    return sum(getattr(s, attr) for s in report.fill)


def test_usable_years_is_the_fewest_candidate_years_over_the_12_months(tmp_path):
    # 3 years, Jan-Nov 2021 filled: every month still has a candidate except that those 11
    # months have only 2 (2020, 2022). The old "any month has an eligible day" count said 3.
    registry = make_registry(gaps=[("2021-01-01", "2021-12-01")])
    with pytest.raises(RequestRejected, match=r"Only 2 usable year"):
        _run(tmp_path, _station_request(2020, 2022), registry)


def test_few_years_warning_and_usable_count_use_the_thinnest_month(tmp_path):
    # 5 years in range, 2021 unusable for 11 months: 4 usable years, not 5
    registry = make_registry(gaps=[("2021-01-01", "2021-12-01")])
    res = _run(tmp_path, _station_request(2019, 2023), registry)
    c2 = read_epw_file(res.files[0]).header.comments_2
    assert "Usable years: 4 of 5." in c2
    few = [w for w in res.report.warnings if w.code == "FEW_YEARS"]
    assert len(few) == 1 and "Only 4 usable year" in few[0].message
    assert "FEW_YEARS" in c2


def test_fill_totals_in_comments_and_report_agree_with_fills_and_a_leap_year(tmp_path):
    gaps = []
    for y in range(2019, 2025):
        gaps.append((f"{y}-02-27", f"{y}-03-02"))  # includes Feb 29 of 2020 and 2024
        gaps.append((f"{y}-06-10", f"{y}-06-12"))
    res = _run(tmp_path, _station_request(2019, 2024), make_registry(gaps=gaps))
    c2 = read_epw_file(res.files[0]).header.comments_2
    interp = int(re.search(r"Short gaps interpolated: (\d+) values", c2).group(1))
    filled = int(re.search(r"Gaps filled from ERA5: (\d+) values", c2).group(1))
    assert filled > 0
    assert interp == _fill_total(res.report, "interpolated")
    assert filled == _fill_total(res.report, "filled_reanalysis")


def test_hold_note_appears_exactly_when_jan_or_dec_comes_from_the_range_edge(tmp_path):
    res = _run(tmp_path, _request(2019, 2024))
    chosen = {t.month: t.source_year for t in res.report.tmy.months}
    at_edge = chosen[1] == 2019 or chosen[12] == 2024
    c2 = read_epw_file(res.files[0]).header.comments_2
    assert (HOLD_NOTE in c2) == at_edge
    assert (HOLD_NOTE in res.report.tmy.smoothing) == at_edge


def test_feb_29_of_a_leap_source_year_is_not_counted_in_the_fill_totals(tmp_path):
    """T22 m4: pins the Feb 29 removal in ``_select_slice`` (the report counts delivered rows)."""
    leap = (2016, 2020, 2024)
    gaps = [(f"{y}-02-29 07:00", f"{y}-03-01 04:00") for y in leap]  # LST day, UTC-6
    # Feb of the other years is unusable, so Feb must come from one of the leap years
    gaps += [(f"{y}-02-01", f"{y}-02-28") for y in range(2016, 2025) if y not in leap]
    res = _run(tmp_path, _station_request(2016, 2024), make_registry(gaps=gaps))
    chosen = {t.month: t.source_year for t in res.report.tmy.months}
    assert chosen[2] in leap
    feb = [s for s in res.report.fill if s.month == 2]
    assert sum(s.interpolated + s.filled_reanalysis for s in feb) == 0
