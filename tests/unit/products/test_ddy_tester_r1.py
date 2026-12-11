"""Round-1 tester checks for T24 (DDY products): no clamp, typed errors, own synthetic sites.

Sites are the fake reanalysis at several biases (fixed here, not copied from the developer's
parameters) and hand-built design-stats rows. Behaviour only.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

import pytest
from support.synth import CHICAGO, make_registry

from meteoman import psychro
from meteoman.core.config import Settings
from meteoman.core.model import Site
from meteoman.ddy import DdyFile, ddy_text
from meteoman.design.days import design_day_for_row, report_entries
from meteoman.design.stats import DesignStats, DesignStatsRow
from meteoman.products import RequestError
from meteoman.products.ddy import run_ddy, run_ddy_upload

TMYX = Path(__file__).resolve().parents[2] / "fixtures" / "epw" / "tmyx_small.epw"
LOCATION = {
    "lat": CHICAGO.lat,
    "lon": CHICAGO.lon,
    "elevation_m": CHICAGO.elevation_m,
    "tz_offset_h": CHICAGO.tz_offset_h,
    "name": "R1 tester site",
}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
SITE = Site(41.98, -87.92, 201.8, -6.0, "R1 site")
P = float(psychro.standard_pressure(SITE.elevation_m))


def _run(tmp: Path, bias_k: float):
    settings = Settings(data_dir=tmp, cache_dir=tmp / "cache", jobs_dir=tmp / "jobs")
    (tmp / "jobs").mkdir()
    request = {
        "product": "ddy",
        "location": dict(LOCATION),
        "period": {"start_year": 2021, "end_year": 2023},
    }
    return run_ddy(request, make_registry(bias_k=bias_k), settings, out_dir=tmp / "jobs")


def _upload(tmp: Path, epw: Path):
    settings = Settings(data_dir=tmp, cache_dir=tmp / "cache", jobs_dir=tmp / "jobs")
    (tmp / "jobs").mkdir()
    return run_ddy_upload(
        {"product": "ddy_upload", "upload_id": "u"}, epw, settings, out_dir=tmp / "jobs"
    )


def _blocks(text: str) -> list[tuple[str, dict[str, str]]]:
    """(comment text above, field -> value) of every SizingPeriod:DesignDay object."""
    out = []
    parts = text.split("SizingPeriod:DesignDay,")
    for before, block in zip(parts[:-1], parts[1:], strict=False):
        fields = {}
        for line in block.split("\n"):
            m = re.match(r"\s*(.*?)\s*[,;]\s*!-\s*(.+?)\s*$", line)
            if m:
                fields[re.sub(r"\s*\{.*", "", m.group(2))] = m.group(1)
            if line.rstrip().endswith(";"):
                break
        comment = "\n".join(ln for ln in before.split("\n")[-4:] if ln.startswith("!"))
        out.append((comment, fields))
    return out


def _csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text())))


def _row(type_: str, metric: str, p: float, value: float, **kw) -> DesignStatsRow:
    base = {
        "month": 3,
        "coincident_db_c": 0.0,
        "coincident_wb_c": 0.0,
        "coincident_dp_c": -3.0,
        "coincident_h_j_kg": 0.0,
        "wind_speed_ms": 3.0,
        "wind_dir_deg": 90.0,
        "daily_range_k": 9.0,
        "band": 0.5,
        "n_coincident_hours": 40,
        "n_hours": 600,
        "n_years": 3,
        "years": (2021, 2022, 2023),
        "excluded_months": (),
    }
    base.update(kw)
    return DesignStatsRow(type=type_, metric=metric, percentile=p, value=value, **base)  # type: ignore[arg-type]


# --- 1. very humid site: typed error, no output ------------------------------------------------


@pytest.fixture(scope="module")
def humid_error(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("humid")
    with pytest.raises(RequestError) as e:
        _run(tmp, 9.5)
    return e.value, tmp


def test_very_humid_site_raises_request_error_with_every_named_field(humid_error):
    err, tmp = humid_error
    msg = str(err)
    for needle in ("month ", "cooling", "Enthalpy", "0.4", "h_p", "Max DB", "0.03"):
        assert needle in msg, needle
    # the needed humidity ratio is reported and is really over the limit
    needed = float(re.search(r"humidity ratio of (\d\.\d+)", msg).group(1))
    assert needed > 0.03
    # no .ddy, and nothing else was left behind either
    assert list((tmp / "jobs").rglob("*.ddy")) == []
    assert list((tmp / "jobs").rglob("*.*")) == []


def test_named_h_p_matches_the_number_in_the_message_format(humid_error):
    m = re.search(r"h_p = (\d+) J/kg at Max DB (-?\d+\.\d) C", str(humid_error[0]))
    assert m, str(humid_error[0])
    h_p, db = float(m.group(1)), float(m.group(2))
    w = float(psychro.w_from_t_h(db, h_p))
    assert w > 0.03  # the message's own numbers justify the refusal


# --- 2. h > 130000 with W <= 0.03: HumidityRatio encoding, name and h_p kept -------------------


@pytest.mark.parametrize(("h", "mcdb"), [(131000.0, 60.0), (135000.0, 58.0)])
def test_h_over_130000_with_w_in_range_is_humidity_ratio_day_keeping_h_p(h, mcdb):
    r = _row("cooling", "Enthalpy", 0.4, h, coincident_db_c=mcdb)
    d = design_day_for_row(r, P)
    w_expected = float(psychro.w_from_t_h(mcdb, h))
    assert 0.0 <= w_expected <= 0.03
    assert d.humidity_ratio == pytest.approx(w_expected)
    assert d.enthalpy_j_kg == h
    assert "Enthalpy" in d.name

    ((comment, fields),) = _blocks(ddy_text(DdyFile(SITE, [d])))
    assert fields["Humidity Condition Type"] == "HumidityRatio"
    assert "Original enthalpy" in comment
    assert f"{h:.0f}" in comment
    assert "Enthalpy" in fields["Name"]

    entry = report_entries([d], DesignStats(rows=[r]))[0]
    assert entry.values["enthalpy_h_p_j_kg"] == h
    assert "enthalpy_written_j_kg" not in entry.values


def test_w_just_over_limit_raises_and_just_under_does_not():
    over = _row("cooling", "Enthalpy", 0.4, 140000.0, coincident_db_c=50.0)
    assert float(psychro.w_from_t_h(50.0, 140000.0)) > 0.03
    with pytest.raises(ValueError, match="0.03"):
        design_day_for_row(over, P)
    ok = _row("cooling", "Enthalpy", 0.4, 140000.0, coincident_db_c=65.0)
    assert float(psychro.w_from_t_h(65.0, 140000.0)) <= 0.03
    assert design_day_for_row(ok, P).enthalpy_j_kg == 140000.0


def test_heating_enthalpy_keeps_the_zero_floor_and_h_p():
    r = _row("heating", "Enthalpy", 99.0, -30000.0, coincident_db_c=-25.0, coincident_wb_c=-26.0)
    d = design_day_for_row(r, P)
    assert d.humidity_type == "HumidityRatio"
    assert d.humidity_ratio == 0.0
    assert report_entries([d], DesignStats(rows=[r]))[0].values["enthalpy_h_p_j_kg"] == -30000.0


# --- 3. normal sites: h_p written unclamped, nothing renamed or dropped ------------------------


@pytest.fixture(scope="module", params=[-22.0, 6.0])
def site(request, tmp_path_factory):
    return request.param, _run(tmp_path_factory.mktemp("r1"), request.param)


def test_normal_sites_write_h_p_of_the_csv_and_keep_120_days(site):
    bias, res = site
    days = _blocks(res.files[0].read_text())
    assert len(days) == 120
    names = {f["Name"] for _, f in days}
    assert len(names) == 120
    by_name = {f["Name"]: (c, f) for c, f in days}
    n_enth = 0
    for r in _csv(res.files[1]):
        if r["metric"] != "Enthalpy":
            continue
        n_enth += 1
        h_p = float(r["value"])
        kind = r["type"].capitalize()
        prefix = (
            f"MeteoMan {MONTHS[int(r['month']) - 1]} {kind} Enthalpy {float(r['percentile']):g}%"
        )
        ((comment, f),) = [v for n, v in by_name.items() if n.startswith(prefix + " ")]
        if r["type"] == "heating":  # written value derives from W_p >= 0; h_p is only reported
            continue
        if f["Humidity Condition Type"] == "Enthalpy":
            assert 0.0 <= h_p <= 130000.0
            assert float(f["Enthalpy at Maximum Dry-Bulb"]) == pytest.approx(h_p, abs=1.0)
        else:
            assert f["Humidity Condition Type"] == "HumidityRatio"
            assert "Original enthalpy" in comment
            assert h_p < 0.0 or h_p > 130000.0
            w = float(f["Humidity Ratio at Maximum Dry-Bulb"])
            h_day = float(psychro.enthalpy(float(f["Maximum Dry-Bulb Temperature"]), w))
            assert h_day == pytest.approx(h_p, abs=100.0)
    assert n_enth == 60


def test_report_has_no_written_enthalpy_key_and_carries_h_p(site):
    _, res = site
    rep = json.loads(res.report_json.read_text())
    enth = [d for d in rep["design_days"]["days"] if "Enthalpy" in d["name"]]
    assert len(enth) == 60
    for d in enth:
        assert "enthalpy_written_j_kg" not in d["values"]
        assert "enthalpy_h_p_j_kg" in d["values"]
    assert "enthalpy_written_j_kg" not in res.report_json.read_text()


def test_heating_humidity_ratios_are_never_negative(site):
    _, res = site
    for _, f in _blocks(res.files[0].read_text()):
        if f["Humidity Condition Type"] == "HumidityRatio":
            assert 0.0 <= float(f["Humidity Ratio at Maximum Dry-Bulb"]) <= 0.03


# --- 4. sparse month upload ---------------------------------------------------------------------


def _sparse_epw(tmp: Path, month: int) -> Path:
    """The TMYx fixture where ``month`` keeps one valid dry-bulb hour (hour 12) a day."""
    out = []
    for line in TMYX.read_text().splitlines(keepends=True):
        parts = line.split(",")
        if re.fullmatch(r"\d{4}", parts[0]) and len(parts) > 6:
            if int(parts[1]) == month and parts[3] != "12":
                parts[6] = "99.9"
                line = ",".join(parts)
        out.append(line)
    path = tmp / f"sparse{month}.epw"
    path.write_text("".join(out))
    return path


@pytest.mark.parametrize("month", [2, 10])
def test_sparse_month_upload_is_request_error_and_writes_no_ddy(tmp_path, month):
    epw = _sparse_epw(tmp_path, month)
    with pytest.raises(RequestError, match=f"month {month}"):
        _upload(tmp_path, epw)
    assert list((tmp_path / "jobs").rglob("*.ddy")) == []


def test_the_unmodified_upload_still_works(tmp_path):
    res = _upload(tmp_path, TMYX)
    assert len(_blocks(res.files[0].read_text())) == 120
