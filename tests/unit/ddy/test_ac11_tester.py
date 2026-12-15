"""Independent tester checks for T36 (AC11 harness). Offline, no EnergyPlus."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "tests/fixtures/ddy/ac11"
REFS = ROOT / "tests/fixtures/ddy/eplus_reference"
COLS = [
    "environment",
    "hour",
    "dry_bulb",
    "humidity_ratio",
    "wet_bulb",
    "dew_point",
    "pressure",
    "dni",
    "dhi",
    "altitude",
]


def test_manifest_sha256_independent():
    m = json.loads((REFS / "manifest.json").read_text())
    assert set(m["inputs"]) == {"north.ddy", "south.ddy"}
    for n, h in m["inputs"].items():
        assert hashlib.sha256((CASES / n).read_bytes()).hexdigest() == h
    assert m["energyplus_version"].startswith("EnergyPlus, Version 26.2")
    assert sorted(m["references"]) == sorted(p.name for p in REFS.glob("*.csv"))


def test_design_day_counts_match_matrix():
    n = len(re.findall(r"^SizingPeriod:DesignDay", (CASES / "north.ddy").read_text(), re.M))
    s = len(re.findall(r"^SizingPeriod:DesignDay", (CASES / "south.ddy").read_text(), re.M))
    assert (n, s) == (7, 4)


def test_references_24_hours_per_day_and_finite():
    for name in ["north_ts1", "north_ts4", "south_ts1", "south_ts4"]:
        with (REFS / f"{name}.csv").open() as f:
            rows = list(csv.DictReader(f))
        assert list(rows[0].keys()) == COLS
        per_env = Counter(r["environment"] for r in rows)
        assert len(per_env) == (7 if name.startswith("north") else 4)
        for env, c in per_env.items():
            assert c == 24, (name, env)
            hours = sorted(int(r["hour"]) for r in rows if r["environment"] == env)
            assert hours == list(range(1, 25))
        for r in rows:
            for c in COLS[2:]:
                assert float(r[c]) == float(r[c])  # not NaN


def test_timestep_variants_have_same_environments():
    for side in ("north", "south"):
        e = [
            {r["environment"] for r in csv.DictReader((REFS / f"{side}_ts{t}.csv").open())}
            for t in (1, 4)
        ]
        assert e[0] == e[1]


def test_ci_yml_t1_rules_and_17_4():
    t = (ROOT / ".github/workflows/ci.yml").read_text()
    jobs = t.split("\njobs:")[1]
    assert re.findall(r"^  [a-z0-9_-]+:\s*$", jobs, re.M) == ["  ci:"]
    assert "timeout-minutes: 15" in t
    assert "concurrency:" in t and "paths-ignore:" in t
    assert "workflow_dispatch" in t and "pull_request:" in t and "push:" not in t
    assert t.count("actions/upload-artifact") == 1
    a = t.index("- name: EnergyPlus check")
    b = t.index("actions/upload-artifact@v4")
    assert a < b
    assert "METEOMAN_EPLUS_REF_OUT" in t[a:b]
    assert "if: failure()" in t[b - 120 : b]
    assert "retention-days: 3" in t[b:] and "if-no-files-found: ignore" in t[b:]
