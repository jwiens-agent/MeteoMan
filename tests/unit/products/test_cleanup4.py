"""Cleanup 4: request validation inside the product runners, shared helpers."""

from __future__ import annotations

import pytest

from meteoman.design import days
from meteoman.products import common
from meteoman.products.common import RequestError


@pytest.mark.parametrize("val", [3, 3.0, 2023, -1])
def test_whole_number_accepts_integers(val):
    assert common.whole_number(val, "x") == int(val)


@pytest.mark.parametrize("val", ["3", 2.9, True, None, float("nan"), float("inf"), [1]])
def test_whole_number_rejects_other_values(val):
    with pytest.raises(RequestError, match="x must be a whole number"):
        common.whole_number(val, "x")


@pytest.mark.parametrize("val", ["2023-6-1", "20230601", 20230601, None, "2023-06-01T00:00"])
def test_iso_date_rejects_malformed(val):
    with pytest.raises(RequestError, match="YYYY-MM-DD"):
        common.iso_date(val, "d")


def test_iso_date_rejects_impossible_dates_and_accepts_good_ones():
    with pytest.raises(RequestError, match="not a valid date"):
        common.iso_date("2023-02-30", "d")
    assert common.iso_date("2024-02-29", "d").day == 29


@pytest.mark.parametrize(
    "options",
    [
        {"short_gap_hours": "3"},
        {"short_gap_hours": 2.5},
        {"short_gap_hours": True},
        {"max_fill_share": "0.1"},
        {"max_fill_share": True},
        "nope",
    ],
)
def test_processing_options_rejects_wrong_types(options):
    with pytest.raises(RequestError):
        common.processing_options({"options": options})


def test_processing_options_accepts_integral_float():
    assert common.processing_options({"options": {"short_gap_hours": 3.0}}).short_gap_hours == 3


def test_amy_rejects_bad_period_types():
    from meteoman.products.amy import run_amy

    req = {"location": {"station_id": "X"}, "period": {"start": 20230101, "end": "2023-01-31"}}
    with pytest.raises(RequestError, match="period.start"):
        run_amy(req, None, None, out_dir=None)  # type: ignore[arg-type]


def test_tmy_rejects_non_integral_years():
    from meteoman.products.tmy import run_tmy

    req = {"location": {"station_id": "X"}, "period": {"start_year": 2010.5, "end_year": 2020}}
    with pytest.raises(RequestError, match="period.start_year"):
        run_tmy(req, None, None, out_dir=None)  # type: ignore[arg-type]


def test_cooling_db_wet_bulb_cap_is_documented():
    # T24 m1: the cap on the coincident wet bulb is the one cooling cap, and it is documented.
    assert "capped at T_p" in (days.__doc__ or "")
