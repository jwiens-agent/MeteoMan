"""Additive helpers of ``products.common`` added for T24: ``product_name``, ``select_rows``,
``month_keys`` and ``build_report`` without a history (``ddy_upload``)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from support.synth import CHICAGO

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.products import common
from meteoman.report.model import DesignDayEntry, DesignDaySection, ReportWarning


def _hourly(n: int = 48) -> HourlyData:
    idx = pd.date_range("2023-01-01 07:00", periods=n, freq="h", tz="UTC")
    h = HourlyData.empty(idx)
    h.values[v.DRY_BULB] = np.arange(n, dtype=float)
    h.flags[v.DRY_BULB] = np.full(n, Flag.OBSERVED, dtype=np.uint8)
    return h


def test_product_name_pattern_and_epw_name_unchanged():
    sid = common.site_id(CHICAGO)
    assert common.epw_name(CHICAGO, 2023) == f"MeteoMan_AMY_{sid}_2023.epw"
    assert common.epw_name(CHICAGO, "2010-2024", "TMY") == f"MeteoMan_TMY_{sid}_2010-2024.epw"
    assert common.product_name(CHICAGO, "DDY", "2010-2024", "ddy") == (
        f"MeteoMan_DDY_{sid}_2010-2024.ddy"
    )
    assert common.product_name(CHICAGO, "DDY", 2023, "csv", "_design_stats") == (
        f"MeteoMan_DDY_{sid}_2023_design_stats.csv"
    )


def test_select_rows_keeps_columns_and_sources():
    h = _hourly()
    mask = np.zeros(len(h.values), dtype=bool)
    mask[10:20] = True
    sub = common.select_rows(h, mask)
    assert len(sub.values) == 10 and list(sub.values.columns) == list(h.values.columns)
    assert sub.values[v.DRY_BULB].iloc[0] == 10.0
    assert len(sub.flags) == len(sub.qc_failed) == 10
    assert sub.sources == h.sources and sub.sources is not h.sources


def test_month_keys_are_lst_year_and_month():
    h = _hourly(3)  # 07:00 UTC = 01:00 LST at -6 h, interval end of the first hour
    year, month = common.month_keys(h, -6.0)
    assert year.tolist() == [2023] * 3 and month.tolist() == [1] * 3


def test_build_report_without_history_needs_a_site_and_has_no_mode():
    h = _hourly()
    request = {"product": "ddy_upload", "upload_id": "u"}
    rep = common.build_report(
        job_id="u",
        product="ddy_upload",
        request=request,
        site=CHICAGO,
        hourly=h,
        sources=[],
        warnings=[ReportWarning(code="TYPICAL_YEAR_INPUT", message="typical")],
        extra_sections={
            "design_days": DesignDaySection(
                year_range=(2023, 2023), days=[DesignDayEntry(name="x", kind="cooling")]
            )
        },
    )
    assert rep.mode is None and rep.job.product == "ddy_upload" and rep.job.request == request
    assert (rep.qc, rep.fill, rep.excluded_months, rep.solar.years) == ([], [], [], [])
    assert [w.code for w in rep.warnings] == ["TYPICAL_YEAR_INPUT"]
    assert rep.design_days is not None and rep.site.name == CHICAGO.name


def test_build_report_requires_history_or_site():
    with pytest.raises(ValueError, match="history or a site"):
        common.build_report(
            job_id="u", product="ddy_upload", request={}, hourly=_hourly(), sources=[]
        )


@pytest.mark.parametrize("product", ["amy", "tmy", "ddy"])
def test_build_report_mode_is_required_except_for_uploads(product):
    with pytest.raises(ValueError, match="mode is required"):
        common.build_report(
            job_id="x", product=product, request={}, site=CHICAGO, hourly=_hourly(), sources=[]
        )
