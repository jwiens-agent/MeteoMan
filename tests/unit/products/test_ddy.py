"""DDY products on the offline fakes and fixture EPWs (PLAN T24). No test reaches the network."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest
from support.synth import CHICAGO, make_registry

from meteoman import psychro
from meteoman.core.config import Settings
from meteoman.core.model import Flag
from meteoman.design.stats import OBSERVED_ONLY, compute_design_stats
from meteoman.epw.convert import to_hourly
from meteoman.epw.reader import read_epw_file
from meteoman.products import RequestError, run_amy
from meteoman.products.common import product_name
from meteoman.products.ddy import (
    REANALYSIS_ELIGIBILITY,
    UPLOAD_ELIGIBILITY,
    UPLOAD_ELIGIBILITY_TEXT,
    run_ddy,
    run_ddy_upload,
)
from meteoman.report.model import Report

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "epw"
TMYX = FIXTURES / "tmyx_small.epw"
REAL_DAY = FIXTURES / "real_year_small.epw"
LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": CHICAGO.name,
}
OHARE_STATION = {"station_id": "USW00094846", "tz_offset_h": -6.0}
MULTIPLIERS = (
    0.88, 0.92, 0.95, 0.98, 1.00, 0.98, 0.91, 0.74, 0.55, 0.38, 0.23, 0.13,
    0.05, 0.00, 0.00, 0.06, 0.14, 0.24, 0.39, 0.50, 0.59, 0.68, 0.75, 0.82,
)  # fmt: skip


def _settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, cache_dir=tmp_path / "cache", jobs_dir=tmp_path / "jobs")


def _request(**extra) -> dict:
    return {
        "product": "ddy",
        "location": dict(LOCATION),
        "period": {"start_year": 2021, "end_year": 2023},
        **extra,
    }


def _upload_request(**extra) -> dict:
    return {"product": "ddy_upload", "upload_id": "u1", **extra}


def _objects(text: str) -> list[dict]:
    """Every SizingPeriod:DesignDay of a DDY as {name, field -> value} (comments dropped)."""
    out = []
    for block in text.split("SizingPeriod:DesignDay,")[1:]:
        fields = []
        for line in block.split("\n"):
            m = re.match(r"\s*(.*?)\s*[,;]\s*!-\s*(.+?)\s*$", line)
            if m:
                fields.append((re.sub(r"\s*\{.*", "", m.group(2)), m.group(1)))
            if line.rstrip().endswith(";") and "!-" in line:
                break
        out.append(dict(fields))
    return out


@pytest.fixture(scope="module")
def history_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ddy")
    (tmp / "jobs").mkdir()
    req = _request()
    res = run_ddy(req, make_registry(), _settings(tmp), out_dir=tmp / "jobs", job_id="j1")
    return req, res


# --- acceptance: 120 design days, files, report ----------------------------------------------


def test_default_output_is_120_design_days(history_run):
    _, res = history_run
    ddy = next(p for p in res.files if p.suffix == ".ddy")
    objs = _objects(ddy.read_text())
    assert len(objs) == 120
    names = [o["Name"] for o in objs]
    assert len(set(names)) == 120
    for kind, metric, n in (("Cooling", "DB", 3), ("Cooling", "Enthalpy", 3),
                            ("Heating", "DB", 2), ("Heating", "Enthalpy", 2)):  # fmt: skip
        assert sum(f" {kind} {metric} " in nm for nm in names) == 12 * n
    assert "MeteoMan Jul Cooling DB 0.4% MCWB" in names
    assert "MeteoMan Jan Heating Enthalpy 99% MCDB" in names


def test_file_names_and_bundle(history_run):
    _, res = history_run
    assert [p.name for p in res.files] == [
        "MeteoMan_DDY_N41.98_W087.91_2021-2023.ddy",
        "MeteoMan_DDY_N41.98_W087.91_2021-2023_design_stats.csv",
    ]
    assert res.bundle is not None and res.bundle.suffix == ".zip"
    with zipfile.ZipFile(res.bundle) as z:
        assert sorted(z.namelist()) == sorted(
            [p.name for p in res.files] + ["report.json", "report.md"]
        )
        assert z.testzip() is None


def test_csv_has_one_row_per_design_day(history_run):
    _, res = history_run
    lines = res.files[1].read_text().strip().split("\n")
    assert lines[0].startswith("month,type,metric,percentile,value,")
    assert len(lines) == 121


def test_report_contract(history_run):
    req, res = history_run
    rep = res.report
    on_disk = json.loads(res.report_json.read_text(encoding="utf-8"))
    assert Report.model_validate(on_disk) == rep
    assert rep.job.product == "ddy" and rep.job.request == req
    assert rep.mode == "reanalysis"  # effective mode: lat/lon without station
    assert rep.design_days is not None
    assert rep.design_days.year_range == (2021, 2023)
    assert len(rep.design_days.days) == 120
    assert [o.name for o in rep.outputs] == [p.name for p in res.files]
    assert "Design days" in res.report_md.read_text(encoding="utf-8")


def test_enthalpy_days_report_h_p(history_run):
    _, res = history_run
    rows = res.files[1].read_text().strip().split("\n")[1:]
    h_p = {}
    for r in rows:
        c = r.split(",")
        h_p[(c[0], c[1], c[2], c[3])] = float(c[4])
    for d in res.report.design_days.days:
        if " Enthalpy " in d.name:
            key = (str(d.month), d.kind, "Enthalpy", repr(d.percentile))
            assert d.values["enthalpy_h_p_j_kg"] == pytest.approx(h_p[key], rel=1e-9)


def test_heating_db_day_acceptance(history_run):
    """Minimum of the default profile = T_p (0.05 K); humidity ratio = W(T_p, MCWB) (1e-5)."""
    _, res = history_run
    rows = res.files[1].read_text().strip().split("\n")
    header = rows[0].split(",")
    stats = [dict(zip(header, r.split(","), strict=True)) for r in rows[1:]]
    objs = {o["Name"]: o for o in _objects(res.files[0].read_text())}
    checked = 0
    for s in stats:
        if s["type"] != "heating" or s["metric"] != "DB":
            continue
        mon = ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())[int(s["month"]) - 1]
        o = objs[f"MeteoMan {mon} Heating DB {float(s['percentile']):g}% MCWB"]
        max_db = float(o["Maximum Dry-Bulb Temperature"])
        rng = float(o["Daily Dry-Bulb Temperature Range"])
        t_p = float(s["value"])
        assert max_db - rng * max(MULTIPLIERS) == pytest.approx(t_p, abs=0.05)
        p = float(o["Barometric Pressure"])
        w_day = float(
            psychro.w_from_wet_bulb(max_db, float(o["Wetbulb or DewPoint at Maximum Dry-Bulb"]), p)
        )
        w_target = float(psychro.w_from_wet_bulb(t_p, float(s["coincident_wb_c"]), p))
        assert w_day == pytest.approx(w_target, abs=1e-5)
        checked += 1
    assert checked == 24


def test_cooling_enthalpy_day_acceptance(history_run):
    _, res = history_run
    rows = res.files[1].read_text().strip().split("\n")
    header = rows[0].split(",")
    stats = [dict(zip(header, r.split(","), strict=True)) for r in rows[1:]]
    objs = {o["Name"]: o for o in _objects(res.files[0].read_text())}
    n = 0
    for s in stats:
        if s["type"] == "cooling" and s["metric"] == "Enthalpy":
            mon = ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())[int(s["month"]) - 1]
            o = objs[f"MeteoMan {mon} Cooling Enthalpy {float(s['percentile']):g}% MCDB"]
            assert float(o["Enthalpy at Maximum Dry-Bulb"]) == pytest.approx(
                float(s["value"]), abs=100
            )
            assert float(o["Maximum Dry-Bulb Temperature"]) == pytest.approx(
                float(s["coincident_db_c"]), abs=1e-3
            )
            n += 1
    assert n == 36


# --- options and request validation ----------------------------------------------------------


def test_options_change_percentiles_and_clearness(tmp_path):
    (tmp_path / "jobs").mkdir()
    req = _request(
        options={"cooling_percentiles": [1.0], "heating_percentiles": [99.0], "clearness": 0.8},
    )
    res = run_ddy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")
    objs = _objects(res.files[0].read_text())
    assert len(objs) == 12 * (1 + 1 + 1 + 1)
    cool = [o for o in objs if o["Day Type"] == "SummerDesignDay"]
    assert {o["Sky Clearness"] for o in cool} == {"0.8"}
    heat = [o for o in objs if o["Day Type"] == "WinterDesignDay"]
    assert {float(o["Sky Clearness"]) for o in heat} == {0.0}


@pytest.mark.parametrize(
    "req,message",
    [
        ({"period": {"start_year": 2023, "end_year": 2022}}, "before"),
        ({"period": {"start_year": 1950, "end_year": 2023}}, "at most"),
        ({"period": {"start_year": "a", "end_year": 2023}}, "whole years"),
        ({"period": None}, "period"),
        ({"options": {"cooling_percentiles": []}}, "cooling_percentiles"),
        ({"options": {"heating_percentiles": [99.0, 99.0]}}, "duplicate"),
        ({"options": {"cooling_percentiles": [0.0]}}, "between 0 and 100"),
        ({"options": {"clearness": 2.0}}, "clearness"),
        ({"options": {"clearness": True}}, "clearness"),
    ],
)
def test_bad_requests_are_request_errors(tmp_path, req, message):
    (tmp_path / "jobs").mkdir()
    with pytest.raises(RequestError, match=message):
        run_ddy(_request(**req), make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")


def test_station_mode_uses_observed_values_only(tmp_path):
    (tmp_path / "jobs").mkdir()
    req = {
        "product": "ddy",
        "location": OHARE_STATION,
        "mode": "station",
        "period": {"start_year": 2021, "end_year": 2023},
    }
    res = run_ddy(req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert res.report.mode == "station"
    assert len(res.report.design_days.days) == 120
    assert res.report.excluded_months == []


def test_reanalysis_mode_does_not_exclude_every_gridded_month(history_run):
    """Gridded values are the observations in reanalysis mode (D23): no month is excluded."""
    _, res = history_run
    assert res.report.excluded_months == []
    assert "MONTH_EXCLUDED" not in [w.code for w in res.report.warnings]


def test_month_exclusion_follows_the_modes_eligibility(tmp_path):
    """A month with too many ineligible values drops out of the statistics and is reported."""
    (tmp_path / "jobs").mkdir()
    gap = ("2022-03-01T00:00:00Z", "2022-03-20T00:00:00Z")
    req = {
        "product": "ddy",
        "location": OHARE_STATION,
        "mode": "station",
        "period": {"start_year": 2020, "end_year": 2023},
    }
    res = run_ddy(req, make_registry(gaps=[gap]), _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert [(e.year, e.month) for e in res.report.excluded_months] == [(2022, 3)]
    assert any(w.code == "MONTH_EXCLUDED" for w in res.report.warnings)
    march = [r for r in res.files[1].read_text().split("\n")[1:] if r.startswith("3,")]
    # the excluded March gives no data to the statistics: the other three years are used
    assert march and all(r.split(",")[-2:] == ["2020;2021;2023", "2022-03"] for r in march)


# --- upload ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def tmyx_upload(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("up")
    (tmp / "jobs").mkdir()
    req = _upload_request()
    res = run_ddy_upload(req, TMYX, _settings(tmp), out_dir=tmp / "jobs", job_id="u1")
    return req, res


def test_typical_year_upload_gives_ddy_and_warning(tmyx_upload):
    _, res = tmyx_upload
    assert [w.code for w in res.report.warnings] == ["TYPICAL_YEAR_INPUT"]
    assert res.files[0].suffix == ".ddy" and res.files[0].stat().st_size > 0
    assert len(_objects(res.files[0].read_text())) == 120
    assert res.bundle is not None


def test_upload_report_has_no_mode_and_no_history_sections(tmyx_upload):
    req, res = tmyx_upload
    rep = res.report
    assert rep.mode is None and rep.job.product == "ddy_upload" and rep.job.request == req
    assert rep.qc == [] and rep.fill == [] and rep.excluded_months == [] and rep.sources == []
    assert Report.model_validate_json(res.report_json.read_text()) == rep


def test_upload_report_states_the_eligibility_rule(tmyx_upload):
    _, res = tmyx_upload
    first = res.report.design_days.days[0]
    assert first.kind == "policy" and UPLOAD_ELIGIBILITY_TEXT in first.name
    assert len(res.report.design_days.days) == 121
    assert UPLOAD_ELIGIBILITY_TEXT in res.report_md.read_text(encoding="utf-8")


def _q9_epw(tmp_path: Path) -> Path:
    """The TMYx fixture with every source flag set to ``?9``, as real TMYx/TMY3 files have."""
    out = []
    for line in TMYX.read_text().splitlines(keepends=True):
        parts = line.split(",")
        if re.fullmatch(r"\d{4}", parts[0]) and len(parts) > 6:
            parts[5] = "?9" * (len(parts[5]) // 2)
            line = ",".join(parts)
        out.append(line)
    path = tmp_path / "tmyx_q9.epw"
    path.write_text("".join(out))
    return path


def test_question_mark_9_flags_are_eligible_and_never_relabelled(tmp_path, monkeypatch):
    """Real-style ``?9`` values (MODELLED) count; an observed-only rule would find no hours."""
    from meteoman.products import ddy as ddy_mod

    path = _q9_epw(tmp_path)
    _, hourly = to_hourly(read_epw_file(path))
    core = ["dry_bulb_c", "dew_point_c", "wind_speed_ms", "station_pressure_pa"]
    for c in core:
        assert (hourly.flags[c] == Flag.MODELLED).all()
    assert len(compute_design_stats(hourly, -6.0, eligibility=OBSERVED_ONLY)) == 0
    assert len(compute_design_stats(hourly, -6.0, eligibility=UPLOAD_ELIGIBILITY)) == 120
    # spy: the hourly data the runner really hands to the statistics keeps its MODELLED flags
    seen = []
    real = ddy_mod.compute_design_stats

    def spy(h, *args, **kwargs):
        seen.append(h.flags[core].copy())
        return real(h, *args, **kwargs)

    monkeypatch.setattr(ddy_mod, "compute_design_stats", spy)
    (tmp_path / "jobs").mkdir()
    res = run_ddy_upload(_upload_request(), path, _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert len(_objects(res.files[0].read_text())) == 120
    assert seen, "the runner did not call compute_design_stats"
    for flags in seen:
        assert (flags == Flag.MODELLED).all().all()


def test_upload_eligibility_rejects_missing_values():
    _, hourly = to_hourly(read_epw_file(TMYX))
    hourly.flags.iloc[:5, hourly.flags.columns.get_loc("dry_bulb_c")] = Flag.MISSING
    ok = UPLOAD_ELIGIBILITY(hourly)
    assert not ok["dry_bulb_c"].iloc[:5].any() and ok["dry_bulb_c"].iloc[5:].all()


def test_reanalysis_eligibility_accepts_gridded_but_not_filled():
    _, hourly = to_hourly(read_epw_file(TMYX))
    hourly.flags.iloc[:3, hourly.flags.columns.get_loc("dry_bulb_c")] = Flag.SOURCE_GRIDDED
    hourly.flags.iloc[3:6, hourly.flags.columns.get_loc("dry_bulb_c")] = Flag.FILLED_REANALYSIS
    ok = REANALYSIS_ELIGIBILITY(hourly)["dry_bulb_c"]
    assert ok.iloc[:3].all() and not ok.iloc[3:6].any()


def test_amy_style_upload_gives_no_warning(tmp_path):
    (tmp_path / "jobs").mkdir()
    amy_req = {
        "product": "amy",
        "location": dict(LOCATION),
        "period": {"start": "2023-01-01", "end": "2023-12-31"},
    }
    amy = run_amy(
        amy_req, make_registry(), _settings(tmp_path), out_dir=tmp_path / "jobs", job_id="a"
    )
    epw = next(p for p in amy.files if p.suffix == ".epw")
    res = run_ddy_upload(
        _upload_request(), epw, _settings(tmp_path), out_dir=tmp_path / "jobs", job_id="u"
    )
    assert res.report.warnings == []
    assert len(_objects(res.files[0].read_text())) == 120
    assert res.report.design_days.year_range == (2023, 2023)
    assert res.files[0].name == product_name(amy_site(epw), "DDY", "2023", "ddy")


def amy_site(epw: Path):
    return to_hourly(read_epw_file(epw))[0]


def test_single_real_day_upload_gives_only_that_month(tmp_path):
    """A month without data gets no design days (none is invented); the data's month does."""
    (tmp_path / "jobs").mkdir()
    res = run_ddy_upload(
        _upload_request(), REAL_DAY, _settings(tmp_path), out_dir=tmp_path / "jobs"
    )
    objs = _objects(res.files[0].read_text())
    assert len(objs) == 10 and all(o["Month"] == "1" for o in objs)
    assert res.report.warnings == []


def test_upload_without_eligible_hours_is_a_request_error(tmp_path):
    (tmp_path / "jobs").mkdir()
    lines = []
    for line in TMYX.read_text().splitlines(keepends=True):
        parts = line.split(",")
        if re.fullmatch(r"\d{4}", parts[0]) and len(parts) > 6:
            parts[6] = "99.9"  # missing dry bulb in every hour
            line = ",".join(parts)
        lines.append(line)
    bad = tmp_path / "nodb.epw"
    bad.write_text("".join(lines))
    with pytest.raises(RequestError, match="no eligible hours"):
        run_ddy_upload(_upload_request(), bad, _settings(tmp_path), out_dir=tmp_path / "jobs")


def test_unreadable_upload_is_a_request_error(tmp_path):
    (tmp_path / "jobs").mkdir()
    bad = tmp_path / "bad.epw"
    bad.write_text("LOCATION,only,three\n")
    with pytest.raises(RequestError, match="cannot be used"):
        run_ddy_upload(_upload_request(), bad, _settings(tmp_path), out_dir=tmp_path / "jobs")


def test_upload_options_apply(tmp_path):
    (tmp_path / "jobs").mkdir()
    req = _upload_request(options={"cooling_percentiles": [2.0], "heating_percentiles": [99.6]})
    res = run_ddy_upload(req, TMYX, _settings(tmp_path), out_dir=tmp_path / "jobs")
    assert len(_objects(res.files[0].read_text())) == 48
