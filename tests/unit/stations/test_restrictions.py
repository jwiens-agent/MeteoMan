"""Licence enforcement on GHCNh values (PLAN T32; DATA_LICENSING section 8)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from support.synth import ADELAIDE, CHICAGO

from meteoman.api.app import create_app
from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.core.model import Flag
from meteoman.pipeline import build_history
from meteoman.products import run_amy
from meteoman.report.model import Report
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import (
    apply_restrictions,
    is_us_station,
    licence_hint,
    load_restrictions,
)

CODE = ghcnh_mod.SOURCE_CODE_SUFFIX
OPEN, CCBY, RES40, NC = "343", "88", "220", "357"
SMALL_RANGE = range(2022, 2023)


def _reports(dry: list[str], wind: list[str] | None = None) -> pd.DataFrame:
    n = len(dry)
    wind = wind or [OPEN] * n
    return pd.DataFrame(
        {
            ghcnh_mod.OBS_TIME: pd.date_range("2022-01-01 00:51", periods=n, freq="h", tz="UTC"),
            v.DRY_BULB: np.arange(n, dtype=float),
            v.DRY_BULB + CODE: dry,
            v.WIND_SPEED: np.full(n, 3.0),
            v.WIND_SPEED + CODE: wind,
            "precip_mm": np.ones(n),
            "precip_mm" + CODE: [OPEN] * n,
            ghcnh_mod.PRECIP_PERIOD: np.ones(n),
        }
    )


# --- the rules file ---------------------------------------------------------------------------


def test_default_rules_follow_the_owner_decision():
    r = load_restrictions()
    assert r.non_us_filter and r.always_excluded == {357}
    assert r.cc_by == {88, 158, 253, 272, 297, 331, 332}
    assert [p.code for p in r.cc_by_providers] == sorted(r.cc_by)
    assert 357 not in r.allowed_non_us and not (r.allowed_non_us & r.restricted)


def test_us_and_other_station_ids():
    assert is_us_station("USW00094846") and not is_us_station("ASN00023034")
    assert not is_us_station(None)
    assert licence_hint("USW00094846") == "observed"
    assert licence_hint("ASN00023034") == "may_use_reanalysis"


def test_toml_edit_changes_behaviour_without_code(tmp_path):
    text = (load_restrictions.__globals__["DEFAULT_PATH"].read_text(encoding="utf-8")).replace(
        "  336, 337,", "  336, 337, 220,"
    )
    path = tmp_path / "r.toml"
    path.write_text(text, encoding="utf-8")
    rules = load_restrictions(path)
    res = apply_restrictions(_reports([RES40, OPEN]), "ASN00023034", rules)
    assert res.replaced == {}  # 220 now open access
    default = apply_restrictions(_reports([RES40, OPEN]), "ASN00023034")
    assert default.replaced[v.DRY_BULB].restricted == 1


def test_option_a_allows_everything_except_357(tmp_path):
    text = load_restrictions.__globals__["DEFAULT_PATH"].read_text(encoding="utf-8")
    path = tmp_path / "a.toml"
    path.write_text(text.replace("non_us_filter = true", "non_us_filter = false"), encoding="utf-8")
    rules = load_restrictions(path)
    res = apply_restrictions(_reports([RES40, NC]), "ASN00023034", rules)
    assert not res.non_us
    assert res.replaced[v.DRY_BULB].excluded == 1 and res.replaced[v.DRY_BULB].restricted == 0
    assert licence_hint("ASN00023034", rules) == "observed"


def test_bad_rules_are_rejected(tmp_path):
    text = load_restrictions.__globals__["DEFAULT_PATH"].read_text(encoding="utf-8")
    path = tmp_path / "bad.toml"
    path.write_text(text.replace("cc_by = [88, ", "cc_by = ["), encoding="utf-8")
    with pytest.raises(ValueError, match="cc_by_provider"):
        load_restrictions(path)


# --- apply_restrictions -----------------------------------------------------------------------


def test_us_station_is_unchanged():
    reports = _reports([RES40, OPEN, CCBY, "999", ""])
    res = apply_restrictions(reports, "USW00094846")
    assert not res.non_us and res.replaced == {}
    pd.testing.assert_frame_equal(res.reports, reports)


def test_non_us_mixed_codes_only_restricted_values_replaced():
    dry = [OPEN, CCBY, RES40, "249", "999", "", OPEN]
    res = apply_restrictions(_reports(dry), "ASN00023034")
    assert res.non_us
    got = res.reports[v.DRY_BULB]
    assert got.notna().tolist() == [True, True, False, False, False, False, True]
    assert res.replaced[v.DRY_BULB].restricted == 4 and res.replaced[v.DRY_BULB].excluded == 0
    assert v.WIND_SPEED not in res.replaced and res.reports[v.WIND_SPEED].notna().all()


def test_source_357_excluded_on_a_us_station():
    res = apply_restrictions(_reports([OPEN, NC, OPEN]), "USW00094846")
    assert res.reports[v.DRY_BULB].isna().tolist() == [False, True, False]
    assert res.replaced[v.DRY_BULB].excluded == 1 and res.replaced[v.DRY_BULB].restricted == 0


def test_precip_period_follows_precip():
    reports = _reports([OPEN] * 3)
    reports["precip_mm" + CODE] = [OPEN, RES40, OPEN]
    res = apply_restrictions(reports, "ASN00023034")
    assert res.reports["precip_mm"].isna().tolist() == [False, True, False]
    assert res.reports[ghcnh_mod.PRECIP_PERIOD].isna().tolist() == [False, True, False]


def test_a_value_without_a_code_is_not_counted():
    reports = _reports([OPEN, ""])
    reports.loc[1, v.DRY_BULB] = np.nan
    assert apply_restrictions(reports, "ASN00023034").replaced == {}


# --- history, report, API ---------------------------------------------------------------------


class _CodedStation(FakeStationAdapter):
    """The synthetic station with the dry-bulb code of chosen hours rewritten."""

    def __init__(self, code_of_hour, **kw):
        super().__init__(**kw)
        self._code_of_hour = code_of_hour

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        hours = frame[ghcnh_mod.OBS_TIME].dt.hour + 24 * (frame[ghcnh_mod.OBS_TIME].dt.day_of_year)
        frame[v.DRY_BULB + CODE] = [self._code_of_hour(h) for h in hours]
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _registry(code_of_hour, has_key=True):
    return SourceRegistry.fakes(
        station=_CodedStation(code_of_hour),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def _mixed(h):  # every fifth report is restricted, every seventh open, the rest CC BY
    return RES40 if h % 5 == 0 else CCBY


def test_history_us_station_unchanged():
    base = build_history(CHICAGO, SMALL_RANGE, "station", _registry(lambda h: OPEN))
    odd = build_history(CHICAGO, SMALL_RANGE, "station", _registry(_mixed))
    assert base.stats.licence_replaced == {} and not base.stats.licence_non_us
    assert "LICENCE_VALUES_REPLACED" not in base.stats.warning_codes()
    pd.testing.assert_frame_equal(base.data.values, odd.data.values)  # US: any code is kept


def test_history_non_us_replaces_exactly_the_restricted_values():
    allowed = build_history(ADELAIDE, SMALL_RANGE, "station", _registry(lambda h: CCBY))
    mixed = build_history(ADELAIDE, SMALL_RANGE, "station", _registry(_mixed))
    assert allowed.stats.licence_non_us and allowed.stats.licence_replaced == {}
    n = mixed.stats.licence_replaced[v.DRY_BULB].restricted
    assert n > 1500  # about one report in five, over the fetched years
    assert list(mixed.stats.licence_replaced) == [v.DRY_BULB]
    assert "LICENCE_VALUES_REPLACED" in mixed.stats.warning_codes()
    obs_all = int((allowed.data.flags[v.DRY_BULB] == Flag.OBSERVED).sum())
    obs_mixed = int((mixed.data.flags[v.DRY_BULB] == Flag.OBSERVED).sum())
    assert obs_all - obs_mixed > 0.1 * obs_all  # the replaced hours came from reanalysis
    assert (mixed.data.flags[v.WIND_SPEED] == Flag.OBSERVED).sum() == (
        allowed.data.flags[v.WIND_SPEED] == Flag.OBSERVED
    ).sum()


def test_history_non_us_without_key_follows_the_t18_rules():
    from meteoman.sources.era5 import CredentialsMissing

    with pytest.raises(CredentialsMissing):
        build_history(ADELAIDE, SMALL_RANGE, "station", _registry(lambda h: RES40, has_key=False))
    # nothing restricted: no key needed
    build_history(ADELAIDE, SMALL_RANGE, "station", _registry(lambda h: CCBY, has_key=False))


def test_history_357_on_us_station_is_replaced():
    hist = build_history(
        CHICAGO, SMALL_RANGE, "station", _registry(lambda h: NC if h % 4 == 0 else OPEN)
    )
    rep = hist.stats.licence_replaced[v.DRY_BULB]
    assert rep.excluded > 1000 and rep.restricted == 0 and not hist.stats.licence_non_us


def _station_request(station_id: str) -> dict:
    return {
        "product": "amy",
        "location": {"station_id": station_id, "tz_offset_h": -6.0},
        "mode": "station",
        "period": {"start": "2022-02-01", "end": "2022-02-28"},
    }


def _run(tmp_path, code_of_hour, station_id):
    reg = _registry(code_of_hour)
    settings = Settings(data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j")
    res = run_amy(_station_request(station_id), reg, settings, out_dir=tmp_path / "jobs")
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    return res, report, res.report_md.read_text(encoding="utf-8")


def test_report_and_epw_comments_for_non_us_station(tmp_path):
    res, report, md = _run(tmp_path, _mixed, "ASN00023034")
    lic = report.licensing
    assert lic is not None and lic.non_us_rule
    assert lic.replaced[0].variable == v.DRY_BULB and lic.replaced[0].restricted > 0
    assert [p.code for p in lic.cc_by_providers] == [88, 158, 253, 272, 297, 331, 332]
    assert "LICENCE_VALUES_REPLACED" in {w.code for w in report.warnings}
    ghcnh = next(s for s in report.sources if s.key == "ghcnh")
    epw = next(f for f in res.files if f.suffix == ".epw").read_text(encoding="utf-8")
    for p in lic.cc_by_providers:
        assert p.name in ghcnh.attribution and p.name in epw
        assert p.name in md
    assert "## Data licensing" in md


def test_report_for_unrestricted_us_station_has_no_licensing_section(tmp_path):
    res, report, md = _run(tmp_path, lambda h: OPEN, "USW00094846")
    assert report.licensing is None and "Data licensing" not in md
    assert "LICENCE_VALUES_REPLACED" not in {w.code for w in report.warnings}
    ghcnh = next(s for s in report.sources if s.key == "ghcnh")
    assert "CC BY" not in ghcnh.attribution


def test_report_357_on_us_station(tmp_path):
    _, report, _ = _run(tmp_path, lambda h: NC if h % 3 == 0 else OPEN, "USW00094846")
    lic = report.licensing
    assert lic is not None and not lic.non_us_rule and lic.cc_by_providers == []
    assert lic.replaced[0].excluded > 0 and lic.replaced[0].restricted == 0


def test_api_station_licence_hint(tmp_path):
    from fastapi.testclient import TestClient

    settings = Settings(
        data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j", fake_sources=True
    )
    client = TestClient(
        create_app(settings, static_dir=tmp_path / "none"), base_url="http://localhost"
    )
    us = client.get("/api/stations/USW00094846").json()
    es = client.get("/api/stations/SP000003195").json()
    au = client.get("/api/stations", params={"q": "adelaide"}).json()
    assert us["licence_hint"] == "observed"
    assert es["licence_hint"] == "may_use_reanalysis"
    assert all(s["licence_hint"] == "may_use_reanalysis" for s in au)
