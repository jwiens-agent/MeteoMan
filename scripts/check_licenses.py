"""Check the licences of every installed Python package against an allow-list.

Reads metadata with importlib.metadata (stdlib only), prints a table of every
package and the licence it resolved to, and exits 1 if any package is neither
on the allow-list nor covered by an entry in licenses-overrides.toml.

Licence resolution order per package: PEP 639 ``License-Expression``; else the
``License`` field when it is a short single line; else ``License ::`` trove
classifiers. Anything that cannot be resolved counts as unknown and fails.
"""

from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OVERRIDES_FILE = ROOT / "licenses-overrides.toml"
PROJECT_NAME = "meteoman"

ALLOWED = frozenset(
    {
        "MIT",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "Apache-2.0",
        "ISC",
        "0BSD",
        "PSF-2.0",
        "Python-2.0",
        "MPL-2.0",
        "Unlicense",
        "CC0-1.0",
        "CC-BY-4.0",
        "BlueOak-1.0.0",
    }
)

# Free-text and classifier spellings seen in package metadata -> SPDX id.
# Keys are compared after lower-casing and collapsing non-alphanumerics to spaces.
# "BSD License" is generic: every BSD variant on the allow-list is accepted for it,
# the real clause count is not recoverable from a classifier.
ALIASES = {
    "mit": "MIT",
    "mit license": "MIT",
    "the mit license mit": "MIT",
    "bsd": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "bsd 2 clause": "BSD-2-Clause",
    "bsd 3 clause": "BSD-3-Clause",
    "new bsd license": "BSD-3-Clause",
    "apache 2 0": "Apache-2.0",
    "apache license 2 0": "Apache-2.0",
    "apache license version 2 0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "mpl 2 0": "MPL-2.0",
    "mozilla public license 2 0 mpl 2 0": "MPL-2.0",
    "isc license": "ISC",
    "isc license iscl": "ISC",
    "python software foundation license": "PSF-2.0",
    "the unlicense unlicense": "Unlicense",
}

# Anything containing one of these is reported by name in the failure message.
COPYLEFT_HINTS = ("gpl", "agpl", "lgpl", "sspl", "busl", "hippocratic", "noncommercial")


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    expression: str | None = None
    license: str | None = None
    classifiers: tuple[str, ...] = ()


@dataclass
class Result:
    package: Package
    resolved: str  # human readable licence, or "UNKNOWN"
    status: str  # "ok", "override" or "FAIL"
    note: str = ""


@dataclass
class Report:
    results: list[Result] = field(default_factory=list)

    @property
    def failures(self) -> list[Result]:
        return [r for r in self.results if r.status == "FAIL"]


def canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def normalise_id(text: str) -> str | None:
    """Map a licence name to its SPDX id when known, else None."""
    text = text.strip()
    if text in ALLOWED:
        return text
    return ALIASES.get(_key(text))


def _tokens(expr: str) -> list[str]:
    return re.findall(r"\(|\)|[^\s()]+", expr)


def expression_ok(expr: str) -> bool:
    """Evaluate a simple SPDX expression (AND, OR, parentheses, WITH unsupported)."""
    tokens = _tokens(expr)
    pos = 0

    def parse_or() -> bool:
        nonlocal pos
        value = parse_and()
        while pos < len(tokens) and tokens[pos].upper() == "OR":
            pos += 1
            value = parse_and() or value
        return value

    def parse_and() -> bool:
        nonlocal pos
        value = parse_atom()
        while pos < len(tokens) and tokens[pos].upper() == "AND":
            pos += 1
            value = parse_atom() and value
        return value

    def parse_atom() -> bool:
        nonlocal pos
        if pos >= len(tokens):
            return False
        tok = tokens[pos]
        pos += 1
        if tok == "(":
            value = parse_or()
            if pos < len(tokens) and tokens[pos] == ")":
                pos += 1
            return value
        # Exact (case-insensitive) SPDX id only; free text is handled elsewhere.
        return tok.rstrip("+") in ALLOWED or tok in ALLOWED

    result = parse_or()
    return result and pos == len(tokens)


def resolve(pkg: Package) -> tuple[str, bool]:
    """Return (display text, allowed) from the package's metadata."""
    if pkg.expression:
        return pkg.expression, expression_ok(pkg.expression)
    lic = (pkg.license or "").strip()
    if lic and len(lic) <= 100 and "\n" not in lic:
        if expression_ok(lic):
            return lic, True
        spdx = normalise_id(lic)
        if spdx:
            return spdx, spdx in ALLOWED
        return lic, False
    classifiers = [c.split("::")[-1].strip() for c in pkg.classifiers if c.startswith("License")]
    names = [c for c in classifiers if c != "OSI Approved"]
    if names:
        ids = [normalise_id(c) for c in names]
        shown = ", ".join(names)
        return shown, all(i in ALLOWED for i in ids if i) and all(ids)
    if lic:
        return "(free-text licence)", False
    return "UNKNOWN", False


def check(packages: list[Package], overrides: dict[str, dict]) -> Report:
    report = Report()
    over = {canon(k): v for k, v in overrides.items()}
    for pkg in sorted(packages, key=lambda p: canon(p.name)):
        if canon(pkg.name) == PROJECT_NAME:
            continue
        shown, allowed = resolve(pkg)
        entry = over.get(canon(pkg.name))
        if allowed:
            report.results.append(Result(pkg, shown, "ok"))
        elif entry is not None:
            reason = str(entry.get("reason", "")).strip()
            if reason:
                report.results.append(Result(pkg, shown, "override", reason))
            else:
                report.results.append(Result(pkg, shown, "FAIL", "override without reason"))
        else:
            note = "not on the allow-list"
            if any(h in shown.lower() for h in COPYLEFT_HINTS):
                note = "copyleft or restricted licence"
            report.results.append(Result(pkg, shown, "FAIL", note))
    return report


def installed_packages() -> list[Package]:
    seen: dict[str, Package] = {}
    for dist in metadata.distributions():
        md = dist.metadata
        name = md["Name"]
        if not name:
            continue
        seen[canon(name)] = Package(
            name=name,
            version=dist.version,
            expression=md.get("License-Expression"),
            license=md.get("License"),
            classifiers=tuple(md.get_all("Classifier") or ()),
        )
    return list(seen.values())


def load_overrides(path: Path = OVERRIDES_FILE) -> dict[str, dict]:
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        return tomllib.load(fh).get("override", {})


def format_report(report: Report) -> str:
    rows = [("PACKAGE", "VERSION", "LICENCE", "STATUS")]
    for r in report.results:
        rows.append((r.package.name, r.package.version, r.resolved, r.status))
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in rows]
    return "\n".join(line.rstrip() for line in lines)


def main() -> int:
    report = check(installed_packages(), load_overrides())
    print(format_report(report))
    overridden = [r for r in report.results if r.status == "override"]
    for r in overridden:
        print(f"override: {r.package.name}: {r.note}")
    if report.failures:
        print(f"\n{len(report.failures)} package(s) failed the licence check:", file=sys.stderr)
        for r in report.failures:
            print(
                f"  {r.package.name} {r.package.version}: {r.resolved} ({r.note})", file=sys.stderr
            )
        return 1
    print(f"\nOK: {len(report.results)} packages checked, {len(overridden)} via overrides.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
