"""Tester checks for T32 (licence enforcement), written independently of the developer's tests.

Own synthetic GHCNh frames and fake sources; no source-text or history-based assertions.
"""

from __future__ import annotations

import re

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
from meteoman.stations import restrictions as rmod
from meteoman.stations.restrictions import apply_restrictions, load_restrictions

CODE = ghcnh_mod.SOURCE_CODE_SUFFIX
CC_BY = {
    88: "Algeria",
    158: "Met Éireann",
    253: "KNMI",
    272: "National Norwegian meteorological database",
    297: "Stockholm University",
    331: "Met Norway",
    332: None,
}
US, NON_US = "USW00094846", "ASN00023034"
YEARS = range(2022, 2023)


def _frame(codes: list[str], var: str = v.DRY_BULB) -> pd.DataFrame:
    n = len(codes)
    return pd.DataFrame(
        {
            ghcnh_mod.OBS_TIME: pd.date_range("2022-03-01 00:51", periods=n, freq="h", tz="UTC"),
            var: np.linspace(1.0, 2.0, n),
            var + CODE: codes,
            v.WIND_SPEED: np.full(n, 4.0),
            v.WIND_SPEED + CODE: ["343"] * n,
        }
    )


# ---------------------------------------------------------------- unit level, own frames


def test_us_station_frame_is_unchanged_whatever_the_codes():
    f = _frame(["220", "343", "88", "", "999", "249"])
    res = apply_restrictions(f, US)
    pd.testing.assert_frame_equal(res.reports, f)
    assert res.replaced == {} and not res.non_us


def test_non_us_exactly_the_restricted_values_go():
    codes = ["343", "88", "158", "332", "220", "279", "342", "", "500", "343"]
    f = _frame(codes)
    res = apply_restrictions(f, NON_US)
    kept = res.reports[v.DRY_BULB].notna().tolist()
    assert kept == [True, True, True, True, False, False, False, False, False, True]
    assert res.replaced[v.DRY_BULB].restricted == 5 and res.replaced[v.DRY_BULB].excluded == 0
    assert res.replaced[v.DRY_BULB].total == 5
    assert v.WIND_SPEED not in res.replaced
    # untouched values are bit-identical
    assert res.reports.loc[kept, v.DRY_BULB].tolist() == f.loc[kept, v.DRY_BULB].tolist()


@pytest.mark.parametrize("station", [US, NON_US])
def test_357_is_excluded_everywhere_and_counted_as_excluded(station):
    f = _frame(["343", "357", "343", "357", "357"])
    res = apply_restrictions(f, station)
    assert res.reports[v.DRY_BULB].isna().tolist() == [False, True, False, True, True]
    assert res.replaced[v.DRY_BULB].excluded == 3
    assert res.replaced[v.DRY_BULB].restricted == 0


@pytest.mark.parametrize("code", sorted(CC_BY))
def test_every_cc_by_code_is_kept_at_a_non_us_station(code):
    res = apply_restrictions(_frame([str(code), "343"]), NON_US)
    assert res.reports[v.DRY_BULB].notna().all() and res.replaced == {}


def test_input_frame_is_not_mutated():
    f = _frame(["220", "343"])
    before = f.copy()
    apply_restrictions(f, NON_US)
    pd.testing.assert_frame_equal(f, before)


# ---------------------------------------------------------------- the toml drives it


def _write_rules(tmp_path, edit):
    text = rmod.DEFAULT_PATH.read_text(encoding="utf-8")
    new = edit(text)
    assert new != text
    p = tmp_path / "restrictions.toml"
    p.write_text(new, encoding="utf-8")
    return p


def test_editing_toml_changes_the_pipeline_without_code(tmp_path, monkeypatch):
    reg = lambda: SourceRegistry.fakes(  # noqa: E731
        station=_Coded(lambda h: "220"),
        reanalysis=FakeReanalysisAdapter(has_key=True),
        solar=FakeSolarAdapter(),
    )
    strict = build_history(ADELAIDE, YEARS, "station", reg())
    assert strict.stats.licence_replaced[v.DRY_BULB].restricted > 1000
    # move 220 into open_access in the file only
    relaxed_path = _write_rules(
        tmp_path, lambda t: re.sub(r"open_access = \[", "open_access = [\n  220,", t, count=1)
    )
    monkeypatch.setattr(rmod, "DEFAULT_PATH", relaxed_path)
    relaxed = build_history(ADELAIDE, YEARS, "station", reg())
    assert relaxed.stats.licence_replaced == {}
    obs = lambda h: int((h.data.flags[v.DRY_BULB] == Flag.OBSERVED).sum())  # noqa: E731
    assert obs(relaxed) > obs(strict)


def test_toml_option_a_keeps_non_us_values_but_still_drops_357(tmp_path):
    p = _write_rules(tmp_path, lambda t: t.replace("non_us_filter = true", "non_us_filter = false"))
    rules = load_restrictions(p)
    res = apply_restrictions(_frame(["220", "357", "343"]), NON_US, rules)
    assert res.reports[v.DRY_BULB].isna().tolist() == [False, True, False]
    assert res.replaced[v.DRY_BULB].excluded == 1


def test_toml_can_make_a_us_prefix_non_us(tmp_path):
    p = _write_rules(
        tmp_path,
        lambda t: t.replace('us_station_prefixes = ["US"]', 'us_station_prefixes = ["ZZ"]'),
    )
    rules = load_restrictions(p)
    res = apply_restrictions(_frame(["220", "343"]), US, rules)
    assert res.non_us and res.replaced[v.DRY_BULB].restricted == 1


# ---------------------------------------------------------------- pipeline and report


class _Coded(FakeStationAdapter):
    """Synthetic station; the dry-bulb source code of each report comes from ``code_of(i)``."""

    def __init__(self, code_of, **kw):
        super().__init__(**kw)
        self._code_of = code_of

    def fetch_year(self, site, year, variables):
        data = super().fetch_year(site, year, variables)
        frame = data.frame.copy()
        frame[v.DRY_BULB + CODE] = [self._code_of(i) for i in range(len(frame))]
        return type(data)(data.source, frame, data.raw_obs, data.meta)


def _registry(code_of, has_key=True):
    return SourceRegistry.fakes(
        station=_Coded(code_of),
        reanalysis=FakeReanalysisAdapter(has_key=has_key),
        solar=FakeSolarAdapter(),
    )


def test_non_us_pipeline_counts_match_the_values_that_were_replaced():
    def code_of(i):
        return "220" if i % 4 == 0 else "88"

    allowed = build_history(ADELAIDE, YEARS, "station", _registry(lambda i: "88"))
    mixed = build_history(ADELAIDE, YEARS, "station", _registry(code_of))
    n = mixed.stats.licence_replaced[v.DRY_BULB].restricted
    assert n > 0 and mixed.stats.licence_replaced[v.DRY_BULB].excluded == 0
    assert list(mixed.stats.licence_replaced) == [v.DRY_BULB]
    obs_a = int((allowed.data.flags[v.DRY_BULB] == Flag.OBSERVED).sum())
    obs_m = int((mixed.data.flags[v.DRY_BULB] == Flag.OBSERVED).sum())
    assert obs_a > obs_m
    # replaced values are not observed any more, and nothing else lost observed status
    assert (allowed.data.flags[v.WIND_SPEED] == Flag.OBSERVED).sum() == (
        mixed.data.flags[v.WIND_SPEED] == Flag.OBSERVED
    ).sum()
    assert "LICENCE_VALUES_REPLACED" in mixed.stats.warning_codes()
    assert "LICENCE_VALUES_REPLACED" not in allowed.stats.warning_codes()


def test_us_pipeline_output_is_identical_for_any_non_357_code():
    a = build_history(CHICAGO, YEARS, "station", _registry(lambda i: "343"))
    b = build_history(CHICAGO, YEARS, "station", _registry(lambda i: "220" if i % 3 else ""))
    pd.testing.assert_frame_equal(a.data.values, b.data.values)
    assert a.stats.licence_replaced == {} == b.stats.licence_replaced


def test_us_357_pipeline_counts_excluded_and_reports_it():
    h = build_history(CHICAGO, YEARS, "station", _registry(lambda i: "357" if i % 2 else "343"))
    r = h.stats.licence_replaced[v.DRY_BULB]
    assert r.excluded > 100 and r.restricted == 0 and not h.stats.licence_non_us


def test_missing_key_follows_existing_rules():
    from meteoman.sources.era5 import CredentialsMissing

    with pytest.raises(CredentialsMissing):
        build_history(ADELAIDE, YEARS, "station", _registry(lambda i: "220", has_key=False))
    build_history(ADELAIDE, YEARS, "station", _registry(lambda i: "88", has_key=False))


def _request(station_id):
    return {
        "product": "amy",
        "location": {"station_id": station_id, "tz_offset_h": 9.5 if station_id == NON_US else -6},
        "mode": "station",
        "period": {"start": "2022-02-01", "end": "2022-02-28"},
    }


def _run(tmp_path, code_of, station_id):
    settings = Settings(data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j")
    res = run_amy(_request(station_id), _registry(code_of), settings, out_dir=tmp_path / "out")
    report = Report.model_validate_json(res.report_json.read_text(encoding="utf-8"))
    return res, report, res.report_md.read_text(encoding="utf-8")


def test_every_cc_by_provider_is_named_in_epw_report_and_markdown(tmp_path):
    res, report, md = _run(tmp_path, lambda i: "220" if i % 5 == 0 else "88", NON_US)
    epw = next(f for f in res.files if f.suffix == ".epw").read_text(encoding="utf-8")
    comments = [ln for ln in epw.splitlines() if ln.startswith("COMMENTS")]
    comments_text = "\n".join(comments)
    ghcnh = next(s for s in report.sources if s.key == "ghcnh")
    lic = report.licensing
    assert lic is not None
    assert {p.code for p in lic.cc_by_providers} == set(CC_BY)
    for p in lic.cc_by_providers:
        assert p.name in ghcnh.attribution, p
        assert p.name in md, p
        assert p.name in epw, p
    assert comments_text  # COMMENTS lines exist
    # report counts add up with the markdown table of replaced values
    dry = next(r for r in lic.replaced if r.variable == v.DRY_BULB)
    assert dry.restricted > 0 and dry.excluded == 0
    assert {w.code for w in report.warnings} >= {"LICENCE_VALUES_REPLACED"}


def test_report_json_licensing_is_consistent_with_a_357_us_run(tmp_path):
    _, report, md = _run(tmp_path, lambda i: "357" if i % 3 == 0 else "343", US)
    lic = report.licensing
    assert lic is not None and not lic.non_us_rule
    dry = next(r for r in lic.replaced if r.variable == v.DRY_BULB)
    assert dry.excluded > 0 and dry.restricted == 0
    assert "## Data licensing" in md


def test_us_unrestricted_run_has_no_licensing_section_or_warning(tmp_path):
    _, report, md = _run(tmp_path, lambda i: "343", US)
    assert report.licensing is None
    assert "LICENCE_VALUES_REPLACED" not in {w.code for w in report.warnings}
    assert "Data licensing" not in md


# ---------------------------------------------------------------- API


def test_api_stations_carry_the_licence_hint(tmp_path):
    from fastapi.testclient import TestClient

    settings = Settings(
        data_dir=tmp_path, cache_dir=tmp_path / "c", jobs_dir=tmp_path / "j", fake_sources=True
    )
    client = TestClient(
        create_app(settings, static_dir=tmp_path / "none"), base_url="http://localhost"
    )
    assert client.get("/api/stations/USW00094846").json()["licence_hint"] == "observed"
    assert client.get("/api/stations/SP000003195").json()["licence_hint"] == "may_use_reanalysis"
    near = client.get("/api/stations/nearby", params={"lat": -34.9, "lon": 138.6}).json()
    assert near
    for item in near:
        st = item["station"]
        expect = "observed" if st["id"].startswith("US") else "may_use_reanalysis"
        assert st["licence_hint"] == expect
