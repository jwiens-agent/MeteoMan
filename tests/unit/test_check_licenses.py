import importlib.util
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_licenses.py"
_spec = importlib.util.spec_from_file_location("check_licenses", _PATH)
cl = importlib.util.module_from_spec(_spec)
sys.modules["check_licenses"] = cl
_spec.loader.exec_module(cl)

P = cl.Package


def statuses(packages, overrides=None):
    return {r.package.name: r.status for r in cl.check(packages, overrides or {}).results}


def test_gpl_expression_fails():
    fake = P("evil-pkg", "1.0", expression="GPL-3.0-only")
    assert statuses([fake]) == {"evil-pkg": "FAIL"}


def test_gpl_in_license_field_fails():
    fake = P("evil-pkg", "1.0", license="GPL-3.0")
    report = cl.check([fake], {})
    assert report.failures
    assert "copyleft" in report.failures[0].note


def test_gpl_classifier_fails():
    fake = P(
        "evil-pkg",
        "1.0",
        classifiers=("License :: OSI Approved :: GNU General Public License v3 (GPLv3)",),
    )
    assert statuses([fake]) == {"evil-pkg": "FAIL"}


def test_main_exits_nonzero_with_gpl_package(monkeypatch, capsys):
    monkeypatch.setattr(cl, "installed_packages", lambda: [P("evil", "1", expression="GPL-3.0")])
    monkeypatch.setattr(cl, "load_overrides", lambda: {})
    assert cl.main() == 1
    assert "evil" in capsys.readouterr().err


def test_main_exits_zero_when_clean(monkeypatch, capsys):
    monkeypatch.setattr(cl, "installed_packages", lambda: [P("good", "2.0", expression="MIT")])
    monkeypatch.setattr(cl, "load_overrides", lambda: {})
    assert cl.main() == 0
    out = capsys.readouterr().out
    assert "good" in out and "MIT" in out


@pytest.mark.parametrize(
    "expr,ok",
    [
        ("MIT", True),
        ("BSD-3-Clause AND MIT", True),
        ("Apache-2.0 OR GPL-3.0-only", True),
        ("MIT AND GPL-3.0-only", False),
        ("(MIT OR BSD-2-Clause) AND Apache-2.0", True),
        ("LGPL-2.1-or-later", False),
        ("Zlib", False),
        ("", False),
    ],
)
def test_expression_ok(expr, ok):
    assert cl.expression_ok(expr) is ok


def test_aliases_resolve():
    assert cl.resolve(P("a", "1", license="Apache 2.0")) == ("Apache-2.0", True)
    assert cl.resolve(P("a", "1", classifiers=("License :: OSI Approved :: MIT License",)))[1]


def test_long_license_text_without_classifier_is_unknown():
    pkg = P("a", "1", license="Some long text\nthat is not an id")
    assert statuses([pkg]) == {"a": "FAIL"}


def test_missing_metadata_fails():
    assert statuses([P("a", "1")]) == {"a": "FAIL"}


def test_override_allows_with_reason():
    pkg = P("odd", "1", license="Zlib")
    assert statuses([pkg], {"odd": {"reason": "permissive"}}) == {"odd": "override"}


def test_override_without_reason_fails():
    pkg = P("odd", "1", license="Zlib")
    assert statuses([pkg], {"odd": {}}) == {"odd": "FAIL"}


def test_override_name_matching_is_normalised():
    pkg = P("Odd_Pkg", "1", license="Zlib")
    assert statuses([pkg], {"odd-pkg": {"reason": "x"}}) == {"Odd_Pkg": "override"}


def test_override_does_not_hide_allowed_package():
    assert statuses([P("ok", "1", expression="MIT")], {"ok": {"reason": "x"}}) == {"ok": "ok"}


def test_project_itself_is_skipped():
    assert cl.check([P("meteoman", "0.1.0")], {}).results == []


def test_table_lists_every_package():
    report = cl.check([P("a", "1", expression="MIT"), P("b", "2", expression="ISC")], {})
    table = cl.format_report(report)
    assert "PACKAGE" in table and "a " in table and "ISC" in table


def test_repo_overrides_file_parses_with_reasons():
    for name, entry in cl.load_overrides().items():
        assert entry.get("reason"), name
