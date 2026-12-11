"""Tester checks for Cleanup 8 round 1: v1 reason in the report, DDY 9 years, check_period."""

from __future__ import annotations

import re

import pandas as pd
from support.synth import make_registry

from meteoman.core.config import Settings
from meteoman.products import run_amy
from meteoman.products.ddy import FEW_YEARS_DDY, run_ddy
from meteoman.report.model import Report
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations import restrictions
from meteoman.stations.restrictions import check_period, load_restrictions

AMY = {
    "product": "amy",
    "location": {"station_id": "ASN00023034", "tz_offset_h": 9.5},
    "mode": "station",
    "period": {"start": "2022-02-01", "end": "2022-02-14"},
}
V1 = "uses no GHCNh observations from stations outside the US"
T32 = "does not allow use here"


class _RestrictedStation(FakeStationAdapter):
    """Every dry-bulb report carries source code 220 (restricted at non-US stations)."""

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame["dry_bulb_c" + ghcnh_mod.SOURCE_CODE_SUFFIX] = ["220"] * len(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _settings(tmp_path):
    (tmp_path / "jobs").mkdir(exist_ok=True)
    return Settings(
        data_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        jobs_dir=tmp_path / "jobs",
        fake_sources=False,
    )


def _run(tmp_path, registry=None):
    out = tmp_path / "jobs"
    out.mkdir(exist_ok=True)
    res = run_amy(AMY, registry or make_registry(), _settings(tmp_path), out_dir=out)
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    text = res.report_md.read_text(encoding="utf-8")
    section = text.split("## Data licensing", 1)[1].split("\n## ", 1)[0]
    return report, section


def test_default_non_us_run_has_v1_reason_and_no_restricted_hours(tmp_path):
    report, section = _run(tmp_path)
    lic = report.licensing
    assert lic is not None and lic.switched_to_reanalysis and lic.restricted == []
    assert V1 in section
    assert T32 not in section
    assert "Variable" not in section  # no (empty) restricted-hours table


def test_flipped_toml_restricted_run_keeps_t32_text_and_list(tmp_path, monkeypatch):
    text = restrictions.DEFAULT_PATH.read_text(encoding="utf-8")
    flipped, n = re.subn(
        r"(?m)^non_us_station_mode\s*=\s*false", "non_us_station_mode = true", text
    )
    assert n == 1
    p = tmp_path / "flipped.toml"
    p.write_text(flipped, encoding="utf-8")
    monkeypatch.setattr(restrictions, "DEFAULT_PATH", p)
    reg = SourceRegistry.fakes(
        station=_RestrictedStation(),
        reanalysis=FakeReanalysisAdapter(has_key=True),
        solar=FakeSolarAdapter(),
    )
    report, section = _run(tmp_path, reg)
    lic = report.licensing
    assert lic is not None and lic.switched_to_reanalysis and lic.restricted
    assert T32 in section
    assert V1 not in section
    assert "Variable" in section and lic.restricted[0].variable in section


def test_check_period_does_not_set_station_mode_blocked_for_a_blocked_station():
    rules = load_restrictions()
    assert restrictions.station_mode_blocked("ASN00023034", rules)  # v1 rule is on
    check = check_period(pd.DataFrame(), pd.DatetimeIndex([]), None, "ASN00023034", rules)
    assert check.non_us is True
    assert check.station_mode_blocked is False


def _ddy(first, last):
    return {
        "product": "ddy",
        "location": {
            "lat": 41.9,
            "lon": -87.6,
            "elevation_m": 200.0,
            "tz_offset_h": -6.0,
            "name": "X",
        },
        "mode": "reanalysis",
        "period": {"start_year": first, "end_year": last},
    }


def test_ddy_nine_years_warns_few_years(tmp_path):
    res = run_ddy(_ddy(2015, 2023), make_registry(), _settings(tmp_path))
    codes = [w.code for w in res.report.warnings]
    assert codes.count(FEW_YEARS_DDY) == 1
    assert "9 usable" in res.report_md.read_text(encoding="utf-8")


def test_ddy_ten_years_does_not_warn(tmp_path):
    res = run_ddy(_ddy(2014, 2023), make_registry(), _settings(tmp_path))
    assert FEW_YEARS_DDY not in [w.code for w in res.report.warnings]
