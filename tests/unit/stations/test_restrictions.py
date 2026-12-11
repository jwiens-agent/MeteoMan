"""Licence enforcement on GHCNh values (PLAN T32; DATA_LICENSING sections 6.2 and 8).

Owner decision 2026-12-10: a non-US station runs in station mode only when every value of the
delivered period has an open-access or CC BY source code; otherwise the whole run is switched
to reanalysis mode. Counts are LST hours of the delivered period, once per hour and variable.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest
from support.synth import ADELAIDE, CHICAGO

from meteoman import timegrid
from meteoman.api.app import create_app
from meteoman.core import variables as v
from meteoman.core.config import Settings
from meteoman.core.model import Flag
from meteoman.pipeline import build_history
from meteoman.products import run_amy
from meteoman.products.tmy import run_tmy
from meteoman.report.attribution import (
    CC_BY_LICENCE,
    CC_BY_URI,
    cc_by_notice,
    cc_by_provider_notice,
)
from meteoman.report.model import Report
from meteoman.sources import ghcnh as ghcnh_mod
from meteoman.sources.era5 import CredentialsMissing
from meteoman.sources.fake import FakeReanalysisAdapter, FakeSolarAdapter, FakeStationAdapter
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.restrictions import (
    check_period,
    is_us_station,
    licence_hint,
    load_restrictions,
    remove_restricted,
)

# These tests are about the T32 per-value rules (non-US stations may run in station mode).
pytestmark = pytest.mark.usefixtures("t32_rules")

CODE = ghcnh_mod.SOURCE_CODE_SUFFIX
OBS = ghcnh_mod.OBS_TIME
OPEN, CCBY, RES40, NC = "343", "88", "220", "357"
YEAR = range(2022, 2023)
NON_US, US = "ASN00023034", "USW00094846"
PROVIDERS = [88, 158, 253, 272, 297, 331, 332]


def _grid(tz: float = -6.0, year: int = 2022) -> pd.DatetimeIndex:
    return timegrid.lst_grid(f"{year}-01-01", f"{year}-12-31", tz)


def _reports(times: list[str], dry: list[str]) -> pd.DataFrame:
    n = len(times)
    return pd.DataFrame(
        {
            OBS: pd.to_datetime(times, utc=True),
            "report_type": ["FM15"] * n,
            v.DRY_BULB: np.arange(n, dtype=float),
            v.DRY_BULB + CODE: dry,
            v.WIND_SPEED: np.full(n, 3.0),
            v.WIND_SPEED + CODE: [OPEN] * n,
            "precip_mm": np.ones(n),
            "precip_mm" + CODE: [OPEN] * n,
            ghcnh_mod.PRECIP_PERIOD: np.ones(n),
        }
    )


def _hourly(n: int, dry: list[str]) -> pd.DataFrame:
    """``n`` reports, one per hour from 2022-06-01 00:51Z (grid hours 01:00Z onwards)."""
    times = list(pd.date_range("2022-06-01 00:51", periods=n, freq="h", tz="UTC").astype(str))
    return _reports(times, dry)


# --- the rules file ---------------------------------------------------------------------------


def test_default_rules_follow_the_owner_decision():
    r = load_restrictions()
    assert r.non_us_filter and r.always_excluded == {357}
    assert r.cc_by == {88, 158, 253, 272, 297, 331, 332}
    assert [p.code for p in r.cc_by_providers] == sorted(r.cc_by)
    assert 357 not in r.allowed_non_us and not (r.allowed_non_us & r.restricted)


def test_us_territories_stay_non_us():
    for sid in ("RQ000000001", "GQ000000001", "VQ000000001", NON_US):
        assert not is_us_station(sid)
        assert licence_hint(sid) == "may_use_reanalysis"
    assert is_us_station(US) and licence_hint(US) == "observed"
    assert not is_us_station(None)


def _edited_rules(tmp_path, old: str, new: str):
    text = load_restrictions.__globals__["DEFAULT_PATH"].read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "r.toml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return load_restrictions(path)


def test_toml_edit_changes_behaviour_without_code(tmp_path):
    rules = _edited_rules(tmp_path, "  336, 337,", "  336, 337, 220,")
    f = _hourly(2, [RES40, OPEN])
    assert check_period(f, _grid(), None, NON_US, rules).restricted == {}  # 220 now open
    assert check_period(f, _grid(), None, NON_US).restricted == {v.DRY_BULB: 1}


def test_option_a_allows_everything_except_357(tmp_path):
    rules = _edited_rules(tmp_path, "non_us_filter = true", "non_us_filter = false")
    res = check_period(_hourly(2, [RES40, NC]), _grid(), None, NON_US, rules)
    assert not res.non_us and res.restricted == {} and res.excluded == {v.DRY_BULB: 1}
    assert licence_hint(NON_US, rules) == "observed"


def test_bad_rules_are_rejected(tmp_path):
    text = load_restrictions.__globals__["DEFAULT_PATH"].read_text(encoding="utf-8")
    path = tmp_path / "bad.toml"
    path.write_text(text.replace("cc_by = [88, ", "cc_by = ["), encoding="utf-8")
    with pytest.raises(ValueError, match="cc_by_provider"):
        load_restrictions(path)


# --- check_period -----------------------------------------------------------------------------


def test_us_station_has_nothing_to_report():
    res = check_period(_hourly(5, [RES40, OPEN, CCBY, "999", ""]), _grid(), None, US)
    assert not res.non_us and res.restricted == {} and res.excluded == {}
    assert not res.needs_reanalysis


def test_non_us_all_open_or_cc_by_has_nothing_to_report():
    dry = [OPEN, CCBY, "158", "253", "272", "297", "331", "332"]
    res = check_period(_hourly(len(dry), dry), _grid(), None, NON_US)
    assert res.non_us and res.restricted == {} and not res.needs_reanalysis


def test_non_us_counts_exactly_the_restricted_hours():
    dry = [OPEN, CCBY, RES40, "249", "999", "", OPEN]  # 4 unusable: res.40, mixed, unknown, none
    res = check_period(_hourly(7, dry), _grid(), None, NON_US)
    assert res.restricted == {v.DRY_BULB: 4} and res.excluded == {}
    assert res.needs_reanalysis


def test_one_hour_counts_once_however_many_reports_it_has():
    times = ["2022-06-01 00:51", "2022-06-01 00:55", "2022-06-01 01:20"]  # all grid hour 01:00Z
    f = _reports(times, [RES40, RES40, RES40])
    assert check_period(f, _grid(), None, NON_US).restricted == {v.DRY_BULB: 1}


def test_a_value_without_a_code_is_unknown_and_a_missing_value_is_not_counted():
    f = _hourly(2, [OPEN, ""])
    assert check_period(f, _grid(), None, NON_US).restricted == {v.DRY_BULB: 1}
    f.loc[1, v.DRY_BULB] = np.nan
    assert check_period(f, _grid(), None, NON_US).restricted == {}


def test_a_variable_without_a_code_column_is_restricted():
    f = _hourly(3, [OPEN] * 3).drop(columns=[v.DRY_BULB + CODE])
    res = check_period(f, _grid(), None, NON_US)
    assert res.restricted == {v.DRY_BULB: 3} and res.needs_reanalysis
    assert check_period(f, _grid(), None, US).restricted == {}


def test_a_missing_code_column_follows_unknown_code_policy(tmp_path):
    rules = _edited_rules(tmp_path, 'unknown_code = "restricted"', 'unknown_code = "allowed"')
    f = _hourly(3, [OPEN] * 3).drop(columns=[v.DRY_BULB + CODE])
    assert check_period(f, _grid(), None, NON_US, rules).restricted == {}


def test_reports_outside_the_delivered_period_are_not_counted():
    grid = _grid()
    # the last grid hour is 2023-01-01 06:00Z; reports after 06:30Z belong to no grid hour
    f = _reports(["2022-06-01 00:51", "2023-01-01 07:51", "2023-01-01 08:51"], [OPEN, RES40, RES40])
    assert check_period(f, grid, None, NON_US).restricted == {}
    # inside the year but outside the period mask
    _, month, _, _ = timegrid.epw_fields(grid, -6.0)
    f2 = _reports(["2022-03-15 12:51", "2022-06-15 12:51"], [RES40, RES40])
    assert check_period(f2, grid, month == 6, NON_US).restricted == {v.DRY_BULB: 1}
    assert check_period(f2, grid, month == 12, NON_US).restricted == {}


def test_source_357_is_excluded_everywhere():
    f = _hourly(4, [OPEN, NC, NC, OPEN])
    us = check_period(f, _grid(), None, US)
    assert us.excluded == {v.DRY_BULB: 2} and us.restricted == {} and not us.needs_reanalysis
    non_us = check_period(f, _grid(), None, NON_US)
    assert non_us.restricted == {v.DRY_BULB: 2} and non_us.needs_reanalysis


def test_the_input_frame_is_not_mutated():
    f = _hourly(3, [NC, RES40, OPEN])
    before = f.copy()
    check_period(f, _grid(), None, NON_US)
    remove_restricted(f, NON_US)
    pd.testing.assert_frame_equal(f, before)


# --- remove_restricted ------------------------------------------------------------------------


def test_remove_restricted_drops_357_at_a_us_station_only():
    f = _hourly(4, [OPEN, NC, RES40, OPEN])
    out = remove_restricted(f, US)
    assert out[v.DRY_BULB].isna().tolist() == [False, True, False, False]


def test_remove_restricted_drops_outside_period_values_at_a_non_us_station():
    f = _hourly(4, [OPEN, NC, RES40, OPEN])
    out = remove_restricted(f, NON_US)
    assert out[v.DRY_BULB].isna().tolist() == [False, True, True, False]


def test_precip_period_follows_precip():
    f = _hourly(3, [OPEN] * 3)
    f["precip_mm" + CODE] = [OPEN, RES40, OPEN]
    out = remove_restricted(f, NON_US)
    assert out["precip_mm"].isna().tolist() == [False, True, False]
    assert out[ghcnh_mod.PRECIP_PERIOD].isna().tolist() == [False, True, False]


# --- history ----------------------------------------------------------------------------------


class _Coded(FakeStationAdapter):
    """The synthetic station (one report per hour, at :51) with chosen codes rewritten."""

    def __init__(self, recode, **kw):
        super().__init__(**kw)
        self._recode = recode  # frame -> codes of the dry-bulb column

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame[v.DRY_BULB + CODE] = self._recode(frame)
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _registry(recode, has_key=True):
    return SourceRegistry.fakes(
        station=_Coded(recode),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def _all(code):
    return lambda f: [code] * len(f)


def _one_hour(f):  # exactly one restricted report: 2022-06-15 12:51Z
    t = pd.Timestamp("2022-06-15 12:51", tz="UTC")
    return [RES40 if x == t else CCBY for x in f[OBS]]


def _january(f):
    # January up to the 27th UTC: Adelaide's February (LST) starts on 31 January 14:30Z
    return [RES40 if t.month == 1 and t.day < 28 else CCBY for t in f[OBS]]


def test_history_us_station_is_unchanged():
    base = build_history(CHICAGO, YEAR, "station", _registry(_all(OPEN)))
    odd = build_history(
        CHICAGO,
        YEAR,
        "station",
        _registry(lambda f: [("220", "88", "999")[i % 3] for i in range(len(f))]),
    )
    assert base.stats.mode == odd.stats.mode == "station"
    assert not odd.stats.licence_switched and odd.stats.licence_restricted == {}
    assert "LICENCE_SWITCHED_TO_REANALYSIS" not in odd.stats.warning_codes()
    pd.testing.assert_frame_equal(base.data.values, odd.data.values)  # US: any code is kept


def test_history_non_us_open_or_cc_by_stays_in_station_mode():
    hist = build_history(ADELAIDE, YEAR, "station", _registry(_all(CCBY), has_key=False))
    s = hist.stats
    assert s.mode == "station" and s.licence_non_us and not s.licence_switched
    assert s.licence_restricted == {} and s.licence_excluded == {}
    assert (hist.data.flags[v.DRY_BULB] == Flag.OBSERVED).all()
    assert any(u.role == "station" for u in s.sources)


def test_history_one_restricted_hour_switches_the_whole_station():
    hist = build_history(ADELAIDE, YEAR, "station", _registry(_one_hour))
    s = hist.stats
    assert s.mode == "reanalysis" and s.licence_switched and s.licence_non_us
    assert s.licence_restricted == {v.DRY_BULB: 1}  # exactly one hour, one variable
    assert "LICENCE_SWITCHED_TO_REANALYSIS" in s.warning_codes()
    msg = next(w.message for w in s.warnings if w.code == "LICENCE_SWITCHED_TO_REANALYSIS")
    assert "switched to reanalysis" in msg and "data licensing" in msg and "dry_bulb_c 1" in msg
    assert "replaced" not in msg and "filled" not in msg
    # same values as choosing reanalysis at the station's coordinates
    direct = build_history(ADELAIDE, YEAR, "reanalysis", _registry(_all(CCBY)))
    pd.testing.assert_frame_equal(hist.data.values, direct.data.values)


def test_history_switched_run_provenance_is_all_reanalysis():
    hist = build_history(ADELAIDE, YEAR, "station", _registry(_one_hour))
    flags = hist.data.flags
    for col in flags.columns:
        assert not (flags[col] == Flag.OBSERVED).any()
        assert not (flags[col] == Flag.FILLED_REANALYSIS).any()  # nothing was "filled from ERA5"
        assert not (flags[col] == Flag.INTERPOLATED).any()
    assert (flags[v.DRY_BULB] == Flag.SOURCE_GRIDDED).all()
    assert not any(u.role == "station" for u in hist.stats.sources)


def test_history_restricted_value_only_in_the_margin_year_does_not_switch():
    grid = _grid(ADELAIDE.tz_offset_h)

    def margin_only(f):
        return [RES40 if t < grid[0] - pd.Timedelta(minutes=30) else CCBY for t in f[OBS]]

    reg = _registry(margin_only, has_key=False)  # no key: a switch would raise
    hist = build_history(ADELAIDE, YEAR, "station", reg)
    assert hist.stats.mode == "station" and not hist.stats.licence_switched
    assert hist.stats.licence_restricted == {}


def test_history_period_limits_the_check():
    feb = (date(2022, 2, 1), date(2022, 2, 28))
    ok = build_history(ADELAIDE, YEAR, "station", _registry(_january), period=feb)
    assert ok.stats.mode == "station" and ok.stats.licence_restricted == {}
    jan_hours = ok.data.values.index[(ok.data.values.index < "2022-01-27")]
    assert not (ok.data.flags.loc[jan_hours[10:], v.DRY_BULB] == Flag.OBSERVED).any()
    jan = (date(2022, 1, 5), date(2022, 1, 5))
    sw = build_history(ADELAIDE, YEAR, "station", _registry(_january), period=jan)
    assert sw.stats.mode == "reanalysis" and sw.stats.licence_restricted == {v.DRY_BULB: 24}


def test_history_switch_without_key_raises_with_a_licensing_reason():
    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, YEAR, "station", _registry(_all(RES40), has_key=False))
    text = str(exc.value)
    assert "CDS" in text and "data licensing" in text and "switched to reanalysis" in text
    # nothing restricted: no key needed
    build_history(ADELAIDE, YEAR, "station", _registry(_all(CCBY), has_key=False))


def test_history_partial_year_no_key_gives_a_licensing_reason():
    """Cleanup 7 (T32 m1): restricted values outside the period were removed, ERA5 is needed."""
    feb = (date(2022, 2, 1), date(2022, 2, 28))
    lo, hi = pd.Timestamp("2022-01-31 12:00", tz="UTC"), pd.Timestamp("2022-03-01", tz="UTC")

    def feb_only(f):
        return [CCBY if lo <= t < hi else RES40 for t in f[OBS]]

    with pytest.raises(CredentialsMissing) as exc:
        build_history(ADELAIDE, YEAR, "station", _registry(feb_only, has_key=False), period=feb)
    text = str(exc.value)
    assert "CDS" in text and "data licensing" in text and "removed" in text
    # with a key it works and stays in station mode
    ok = build_history(ADELAIDE, YEAR, "station", _registry(feb_only), period=feb)
    assert ok.stats.mode == "station"


def test_357_text_mentions_precipitation_set_to_zero():
    from meteoman.report.codes import CODES  # noqa: PLC0415

    entry = CODES["LICENCE_SOURCE_357_DROPPED"]
    assert "precipitation" in entry.message and "set to 0" in entry.message


def test_history_357_on_a_us_station_stays_station_mode_and_is_dropped():
    t = pd.date_range("2022-03-01 00:51", periods=5, freq="h", tz="UTC")
    hist = build_history(
        CHICAGO, YEAR, "station", _registry(lambda f: [NC if x in t else OPEN for x in f[OBS]])
    )
    s = hist.stats
    assert s.mode == "station" and not s.licence_switched
    assert s.licence_excluded == {v.DRY_BULB: 5} and s.licence_restricted == {}
    assert "LICENCE_SOURCE_357_DROPPED" in s.warning_codes()
    assert "LICENCE_SWITCHED_TO_REANALYSIS" not in s.warning_codes()
    # the five hours are gaps under the normal rules, not observations
    obs = hist.data.flags[v.DRY_BULB] == Flag.OBSERVED
    assert int(obs.sum()) == len(hist.data.flags) - 5


# --- products, report -------------------------------------------------------------------------


def _settings(tmp_path):
    return Settings(data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j")


def _request(station_id):
    return {
        "product": "amy",
        "location": {"station_id": station_id, "tz_offset_h": -6.0},
        "mode": "station",
        "period": {"start": "2022-02-01", "end": "2022-02-28"},
    }


def _run(tmp_path, recode, station_id, has_key=True):
    reg = _registry(recode, has_key)
    res = run_amy(_request(station_id), reg, _settings(tmp_path), out_dir=tmp_path / "jobs")
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    return res, report, res.report_md.read_text(encoding="utf-8")


def test_february_amy_counts_only_the_delivered_period_once_per_hour(tmp_path):
    _, report, md = _run(tmp_path, _all(RES40), NON_US)
    lic = report.licensing
    assert lic is not None and lic.switched_to_reanalysis and lic.non_us_rule
    assert [(x.variable, x.hours) for x in lic.restricted] == [(v.DRY_BULB, 672)]  # 28 * 24
    assert report.mode == "reanalysis"
    assert "switched to reanalysis" in md and "| dry_bulb_c | 672 |" in md
    assert "replaced from ERA5" not in md and "replaced from reanalysis" not in md


def test_report_for_a_switched_run_states_the_reason_and_has_no_station_source(tmp_path):
    res, report, md = _run(tmp_path, _all(RES40), NON_US)
    assert "LICENCE_SWITCHED_TO_REANALYSIS" in {w.code for w in report.warnings}
    assert all(s.key != "ghcnh" for s in report.sources)
    assert report.licensing.cc_by_providers == []
    epw = next(f for f in res.files if f.suffix == ".epw").read_text(encoding="utf-8")
    assert "Mode: reanalysis" in epw and "LICENCE_SWITCHED_TO_REANALYSIS" in epw
    assert "## Data licensing" in md and "data licensing" in md.lower()


def test_january_restriction_does_not_affect_a_february_amy(tmp_path):
    # Restricted January values are not used (they are removed, not delivered); the key is
    # needed only because their removal leaves a long gap in the history that ERA5 closes.
    _, report, _ = _run(tmp_path, _january, NON_US)
    assert report.mode == "station"
    lic = report.licensing
    assert lic is not None and lic.non_us_rule and not lic.switched_to_reanalysis
    assert lic.restricted == []


def test_station_mode_report_names_every_cc_by_provider_with_licence_and_modification(tmp_path):
    res, report, md = _run(tmp_path, _all(CCBY), NON_US)
    lic = report.licensing
    assert [p.code for p in lic.cc_by_providers] == PROVIDERS
    ghcnh = next(s for s in report.sources if s.key == "ghcnh")
    epw = next(f for f in res.files if f.suffix == ".epw").read_text(encoding="utf-8")
    for p in lic.cc_by_providers:
        for text in (ghcnh.attribution, md):
            assert p.name in text and CC_BY_LICENCE in text and CC_BY_URI in text
            assert "were modified" in text
        assert p.name in epw
        assert cc_by_provider_notice(p.code, p.name) in ghcnh.attribution
    assert "LICENCE_SWITCHED_TO_REANALYSIS" not in {w.code for w in report.warnings}


def test_report_for_an_unrestricted_us_station_has_no_licensing_section(tmp_path):
    _, report, md = _run(tmp_path, _all(OPEN), US)
    assert report.licensing is None and "Data licensing" not in md
    ghcnh = next(s for s in report.sources if s.key == "ghcnh")
    assert "CC BY" not in ghcnh.attribution


def test_report_357_on_a_us_station(tmp_path):
    t = pd.date_range("2022-02-03 00:51", periods=10, freq="h", tz="UTC")
    _, report, _ = _run(tmp_path, lambda f: [NC if x in t else OPEN for x in f[OBS]], US)
    lic = report.licensing
    assert report.mode == "station"
    assert lic is not None and not lic.non_us_rule and not lic.switched_to_reanalysis
    assert [(x.variable, x.hours) for x in lic.excluded_357] == [(v.DRY_BULB, 10)]
    assert lic.restricted == [] and lic.cc_by_providers == []
    assert "LICENCE_SOURCE_357_DROPPED" in {w.code for w in report.warnings}


def test_tmy_2018_2022_all_restricted_runs_in_reanalysis_mode(tmp_path):
    """Review M1: this case used to fail with 'Only 0 usable year(s)'; it now switches."""
    req = {
        "product": "tmy",
        "location": {"station_id": NON_US, "tz_offset_h": 9.5},
        "mode": "station",
        "period": {"start_year": 2018, "end_year": 2022},
    }
    res = run_tmy(req, _registry(_all(RES40)), _settings(tmp_path), out_dir=tmp_path / "jobs")
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    assert report.mode == "reanalysis"
    assert "LICENCE_SWITCHED_TO_REANALYSIS" in {w.code for w in report.warnings}
    lic = report.licensing
    assert lic.switched_to_reanalysis and lic.restricted[0].variable == v.DRY_BULB
    assert lic.restricted[0].hours == 1826 * 24  # 2018-2022 with one leap year (2020)
    with pytest.raises(CredentialsMissing, match="data licensing"):
        run_tmy(
            req,
            _registry(_all(RES40), has_key=False),
            _settings(tmp_path),
            out_dir=tmp_path / "nokey",
        )


# --- notices, API -----------------------------------------------------------------------------


def test_every_cc_by_notice_has_licence_name_uri_and_modification():
    providers = [(p.code, p.name) for p in load_restrictions().cc_by_providers]
    text = cc_by_notice(providers)
    for code, name in providers:
        one = cc_by_provider_notice(code, name)
        assert name in one and f"source code {code}" in one
        assert CC_BY_LICENCE in one and CC_BY_URI in one and "were modified" in one
        assert one in text
    assert cc_by_notice([]) == ""


def _client(tmp_path):
    from fastapi.testclient import TestClient

    settings = Settings(
        data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j", fake_sources=True
    )
    app = create_app(settings, static_dir=tmp_path / "none")
    return TestClient(app, base_url="http://localhost")


def test_api_station_licence_hint(tmp_path):
    client = _client(tmp_path)
    us = client.get("/api/stations/USW00094846").json()
    es = client.get("/api/stations/SP000003195").json()
    au = client.get("/api/stations", params={"q": "adelaide"}).json()
    assert us["licence_hint"] == "observed"
    assert es["licence_hint"] == "may_use_reanalysis"
    assert au and all(s["licence_hint"] == "may_use_reanalysis" for s in au)


def test_api_config_names_the_cc_by_providers(tmp_path):
    cfg = _client(tmp_path).get("/api/config").json()
    assert [p["code"] for p in cfg["cc_by_providers"]] == PROVIDERS
    assert all(p["name"] for p in cfg["cc_by_providers"])
