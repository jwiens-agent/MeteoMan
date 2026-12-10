"""Licence enforcement on GHCNh observations (PLAN T32; docs/DATA_LICENSING.md section 8).

``data/restrictions.toml`` holds the rules. A GHCNh ``<var>_Source_Code`` belongs to one
observation, not to a station, so the filter works on the ``<var>_source_code`` columns that
the GHCNh adapter keeps (T11), before ``regularise``:

* a code in ``always_excluded`` (357, CC-BY-NC) is removed for every station;
* a US station is otherwise used as observed;
* any other station keeps a value only if its code is open-access or CC BY; every other value
  (restricted, unknown or without a code) becomes NaN and the history pipeline fills it from
  reanalysis under its normal gap rules.

:func:`licence_hint` is the catalog-level hint for the UI. It is not an enforcement point.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

__all__ = [
    "CcByProvider",
    "FilterResult",
    "LicenceHint",
    "Replaced",
    "Restrictions",
    "apply_restrictions",
    "is_us_station",
    "licence_hint",
    "load_restrictions",
]

SOURCE_CODE_SUFFIX = "_source_code"
#: ``precip_period_h`` has no code of its own; it follows ``precip_mm``.
_FOLLOWS = {"precip_period_h": "precip_mm"}
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "restrictions.toml"

LicenceHint = Literal["observed", "may_use_reanalysis"]
_CODE = re.compile(r"\d+")


@dataclass(frozen=True)
class CcByProvider:
    code: int
    name: str


@dataclass(frozen=True)
class Restrictions:
    non_us_filter: bool
    us_station_prefixes: frozenset[str]
    unknown_allowed: bool
    always_excluded: frozenset[int]
    open_access: frozenset[int]
    cc_by: frozenset[int]
    cc_by_providers: tuple[CcByProvider, ...]
    restricted: frozenset[int] = frozenset()  # documentation lists, not used for the decision

    @property
    def allowed_non_us(self) -> frozenset[int]:
        return self.open_access | self.cc_by


@dataclass(frozen=True)
class Replaced:
    """Observation values of one variable removed because of licensing."""

    restricted: int = 0  # non-US value with a code that is not open-access / CC BY
    excluded: int = 0  # code in ``always_excluded`` (357)

    @property
    def total(self) -> int:
        return self.restricted + self.excluded


@dataclass
class FilterResult:
    reports: pd.DataFrame
    non_us: bool  # the non-US rule was in force for this station
    replaced: dict[str, Replaced] = field(default_factory=dict)


def _codes(table: dict, key: str) -> frozenset[int]:
    return frozenset(int(c) for c in table.get(key, []))


def _parse(raw: dict) -> Restrictions:
    policy, codes = raw.get("policy", {}), raw.get("codes", {})
    unknown = str(policy.get("unknown_code", "restricted"))
    if unknown not in ("restricted", "allowed"):
        raise ValueError(
            f"restrictions.toml: unknown_code must be restricted or allowed: {unknown}"
        )
    providers = tuple(
        CcByProvider(int(p["code"]), str(p["name"])) for p in raw.get("cc_by_provider", [])
    )
    cc_by = _codes(codes, "cc_by")
    if {p.code for p in providers} != set(cc_by):
        raise ValueError("restrictions.toml: cc_by_provider entries must match the cc_by codes")
    restricted = frozenset().union(
        *(_codes(codes, k) for k in codes if k.startswith("restricted_"))
    )
    return Restrictions(
        non_us_filter=bool(policy.get("non_us_filter", True)),
        us_station_prefixes=frozenset(
            str(p).upper() for p in policy.get("us_station_prefixes", [])
        ),
        unknown_allowed=unknown == "allowed",
        always_excluded=_codes(codes, "always_excluded"),
        open_access=_codes(codes, "open_access"),
        cc_by=cc_by,
        cc_by_providers=providers,
        restricted=restricted,
    )


_cache: dict[tuple[str, int], Restrictions] = {}


def load_restrictions(path: Path | str | None = None) -> Restrictions:
    """Read the rules (default: ``data/restrictions.toml``); re-read when the file changes."""
    p = Path(path) if path is not None else DEFAULT_PATH
    key = (str(p), p.stat().st_mtime_ns)
    if key not in _cache:
        with p.open("rb") as fh:
            _cache[key] = _parse(tomllib.load(fh))
    return _cache[key]


def is_us_station(station_id: str | None, rules: Restrictions | None = None) -> bool:
    """True when the station ID starts with a US prefix (``USW00094846``)."""
    rules = rules or load_restrictions()
    return bool(station_id) and station_id[:2].upper() in rules.us_station_prefixes  # type: ignore[index]


def licence_hint(station_id: str | None, rules: Restrictions | None = None) -> LicenceHint:
    """UI hint for the station list: ``may_use_reanalysis`` for a non-US station under (b)."""
    rules = rules or load_restrictions()
    if not rules.non_us_filter or is_us_station(station_id, rules):
        return "observed"
    return "may_use_reanalysis"


def _code_sets(codes: pd.Series) -> list[tuple[int, ...]]:
    return [tuple(int(t) for t in _CODE.findall(str(c))) for c in codes.to_numpy()]


def _usable(codes: tuple[int, ...], rules: Restrictions) -> bool:
    """A non-US value is usable when every code it carries is allowed (no code: per policy)."""
    if not codes:
        return rules.unknown_allowed
    return all(
        c in rules.allowed_non_us
        or (rules.unknown_allowed and c not in rules.restricted and c not in rules.always_excluded)
        for c in codes
    )


def apply_restrictions(
    reports: pd.DataFrame, station_id: str | None, rules: Restrictions | None = None
) -> FilterResult:
    """Set to NaN every observation value that may not be used; count them per variable."""
    rules = rules or load_restrictions()
    non_us = rules.non_us_filter and not is_us_station(station_id, rules)
    out = reports.copy()
    replaced: dict[str, Replaced] = {}
    for code_col in [c for c in reports.columns if c.endswith(SOURCE_CODE_SUFFIX)]:
        var = code_col[: -len(SOURCE_CODE_SUFFIX)]
        if var not in out.columns:
            continue
        sets = _code_sets(reports[code_col])
        has_value = out[var].notna().to_numpy()
        excluded = np.array([bool(set(s) & rules.always_excluded) for s in sets], dtype=bool)
        if non_us:
            bad = np.array([not _usable(s, rules) for s in sets], dtype=bool)
        else:
            bad = np.zeros(len(sets), dtype=bool)
        drop_excluded = has_value & excluded
        drop_restricted = has_value & bad & ~excluded
        drop = drop_excluded | drop_restricted
        if drop.any():
            out.loc[drop, var] = np.nan
            for follower, lead in _FOLLOWS.items():
                if lead == var and follower in out.columns:
                    out.loc[drop, follower] = np.nan
            replaced[var] = Replaced(int(drop_restricted.sum()), int(drop_excluded.sum()))
    return FilterResult(out, non_us, replaced)
