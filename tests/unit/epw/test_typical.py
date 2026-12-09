"""Typical-year detection tests (T6)."""

from pathlib import Path

import pytest

from meteoman.epw import fields as f
from meteoman.epw.reader import read_epw, read_epw_file
from meteoman.epw.typical import REASON_MONTH_YEARS, REASON_NAME, detect_typical

FIXTURES = Path(__file__).parents[2] / "fixtures" / "epw"
REAL_DAY = (FIXTURES / "real_year_small.epw").read_text()


def verdict_for_comment(comment: str):
    return detect_typical(read_epw(REAL_DAY.replace("Hand-built 1-day example", comment)))


def test_tmyx_layout_fixture_is_typical_with_both_reasons():
    v = detect_typical(read_epw_file(FIXTURES / "tmyx_small.epw"))
    assert v.is_typical
    assert v.codes == (REASON_NAME, REASON_MONTH_YEARS)
    assert len(v.reasons) == 2
    assert "COMMENTS 1" in v.reasons[0] and "TMYx" in v.reasons[0]
    assert "different years" in v.reasons[1] and "1/2004" in v.reasons[1]


def test_real_single_period_file_is_not_typical():
    v = detect_typical(read_epw(REAL_DAY))
    assert not v.is_typical and v.reasons == () and v.codes == ()


@pytest.mark.parametrize(
    "comment",
    [
        "NREL TMY3 station 725300",
        "Source TMYx.2004-2018",
        "USA_IL_Chicago_TMY3",
        "IWEC2 weather file",
        "CWEC2020 Toronto",
        "CWEC",
        "TMY",
        "TRY for Germany",
        "Test Reference Year? TRY",
        "a Typical Meteorological Year",
        "typical year",
        "TYPICAL",
    ],
)
def test_name_match(comment):
    v = verdict_for_comment(comment)
    assert v.is_typical and v.codes == (REASON_NAME,)


@pytest.mark.parametrize(
    "comment",
    ["Hand built observation", "country entry", "The try-out of a retry", "Tmy", "TRYING"],
)
def test_name_non_match(comment):
    assert not verdict_for_comment(comment).is_typical


def test_comments_2_and_data_period_name_are_checked():
    c2 = REAL_DAY.replace("Synthetic test data", "Built from TMY3 data")
    v = detect_typical(read_epw(c2))
    assert v.is_typical and "COMMENTS 2" in v.reasons[0]
    named = REAL_DAY.replace("DATA PERIODS,1,1,Data,", "DATA PERIODS,1,1,TMYx,")
    v = detect_typical(read_epw(named))
    assert v.is_typical and "data period name" in v.reasons[0]


def test_only_month_years_reason_when_comments_are_clean():
    text = (FIXTURES / "tmyx_small.epw").read_text(encoding="utf-8-sig")
    text = text.replace("Typical Meteorological Year TMYx 2004-2018", "Hand built")
    text = text.replace("Typical,Sunday", "Data,Sunday")
    v = detect_typical(read_epw(text))
    assert v.is_typical and v.codes == (REASON_MONTH_YEARS,)


def test_consecutive_real_years_are_not_flagged():
    # July 2022 .. June 2023: the year changes, but at December -> January
    epw = read_epw(REAL_DAY)
    n = len(epw.data)
    data = epw.data.copy()
    data[f.MONTH] = [7] * 12 + [8] * (n - 12)
    data[f.YEAR] = [2022] * n
    epw.data = data
    assert not detect_typical(epw).is_typical
    data = data.copy()
    data[f.MONTH] = [12] * 12 + [1] * (n - 12)
    data[f.YEAR] = [2022] * 12 + [2023] * (n - 12)
    epw.data = data
    assert not detect_typical(epw).is_typical


def test_backwards_year_or_skipped_year_is_flagged():
    epw = read_epw(REAL_DAY)
    n = len(epw.data)
    for months, years in (
        ([3] * 12 + [4] * (n - 12), [2020] * 12 + [2019] * (n - 12)),  # backwards
        ([12] * 12 + [1] * (n - 12), [2020] * 12 + [2022] * (n - 12)),  # skips 2021
        ([5] * 12 + [6] * (n - 12), [2020] * 12 + [2021] * (n - 12)),  # new year mid-year
    ):
        data = epw.data.copy()
        data[f.MONTH], data[f.YEAR] = months, years
        epw.data = data
        assert detect_typical(epw).codes == (REASON_MONTH_YEARS,)


def test_gap_within_one_year_is_not_flagged():
    epw = read_epw(REAL_DAY)
    n = len(epw.data)
    data = epw.data.copy()
    data[f.MONTH] = [1] * 12 + [7] * (n - 12)
    epw.data = data
    assert not detect_typical(epw).is_typical
