"""Licence enforcement on GHCNh observations (PLAN T32; docs/DATA_LICENSING.md section 8).

``data/restrictions.toml`` holds the rules. A GHCNh ``<var>_Source_Code`` belongs to one
observation, not to a station, so the filter works on the ``<var>_source_code`` columns that
the GHCNh adapter keeps (T11), before ``regularise``:

* a code in ``always_excluded`` (357, CC-BY-NC) is removed for every station;
* a US station is otherwise used as observed;
* with ``non_us_station_mode = false`` (v1, owner 2026-12-10) a non-US station never runs in
  station mode: :func:`station_mode_blocked`, the history pipeline goes to reanalysis directly;
* any other station runs in station mode only if every value in the delivered period has an
  open-access or CC BY code. A value that is restricted, has an unknown code or has no code
  (including a variable with no ``<var>_source_code`` column at all) is reported by
  :func:`check_period`, and the history pipeline then switches the whole station to reanalysis
  mode (DATA_LICENSING section 6.2, owner decision 2026-12-10). There are no partial files.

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

from meteoman.preprocess.regularise import (
    OBS_TIME,
    PRECIP_PERIOD,
    REGULARISE_WINDOW,
    REPORT_TYPE,
)

__all__ = [
    "CcByProvider",
    "LicenceHint",
    "PeriodCheck",
    "Restrictions",
    "check_period",
    "is_us_station",
    "licence_hint",
    "load_restrictions",
    "remove_restricted",
    "station_mode_blocked",
]

SOURCE_CODE_SUFFIX = "_source_code"
#: ``precip_period_h`` has no code of its own; it follows ``precip_mm``.
_FOLLOWS = {"precip_period_h": "precip_mm"}
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "restrictions.toml"

LicenceHint = Literal["observed", "may_use_reanalysis", "reanalysis_only"]
_CODE = re.compile(r"\d+")


@dataclass(frozen=True)
class CcByProvider:
    code: int
    name: str


@dataclass(frozen=True)
class Restrictions:
    non_us_filter: bool
    non_us_station_mode: bool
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


@dataclass
class PeriodCheck:
    """What the licence rules found in the reports of the delivered period.

    Counts are LST hours of the delivered period, once per hour and variable, not raw reports.
    """

    non_us: bool  # the non-US rule is in force for this station
    # v1 (owner, 2026-12-10): a non-US station never runs in station mode
    station_mode_blocked: bool = False
    restricted: dict[str, int] = field(default_factory=dict)  # non-US: hours that may not be used
    excluded: dict[str, int] = field(
        default_factory=dict
    )  # source 357 hours at a station that stays

    @property
    def needs_reanalysis(self) -> bool:
        return bool(self.restricted) or self.station_mode_blocked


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
        non_us_station_mode=bool(raw.get("non_us_station_mode", True)),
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
    if is_us_station(station_id, rules):
        return "observed"
    if not rules.non_us_station_mode:
        return "reanalysis_only"
    return "observed" if not rules.non_us_filter else "may_use_reanalysis"


def station_mode_blocked(station_id: str | None, rules: Restrictions | None = None) -> bool:
    """True when ``station_id`` may not run in station mode at all (v1: every non-US station).

    Set by ``non_us_station_mode = false`` in ``restrictions.toml``. No GHCNh value of such a
    station is fetched or used; the run goes to reanalysis mode with the licensing reason.
    """
    rules = rules or load_restrictions()
    return not rules.non_us_station_mode and not is_us_station(station_id, rules)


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


def _value_columns(reports: pd.DataFrame) -> list[str]:
    skip = (OBS_TIME, REPORT_TYPE, PRECIP_PERIOD)
    return [c for c in reports.columns if c not in skip and not c.endswith(SOURCE_CODE_SUFFIX)]


def _bad_masks(
    reports: pd.DataFrame, var: str, non_us: bool, rules: Restrictions
) -> tuple[np.ndarray, np.ndarray]:
    """``(restricted, excluded)`` per report of ``var``; both are False where there is no value.

    ``restricted``: non-US value that may not be used (this includes source 357 and a variable
    without a source-code column, which is an unknown code). ``excluded``: source 357 at a
    station that otherwise stays in station mode.
    """
    has_value = reports[var].notna().to_numpy()
    code_col = var + SOURCE_CODE_SUFFIX
    if code_col in reports.columns:
        sets = _code_sets(reports[code_col])
        is_357 = np.array([bool(set(s) & rules.always_excluded) for s in sets], dtype=bool)
        unusable = np.array([not _usable(s, rules) for s in sets], dtype=bool)
    else:  # values but no source code: an unknown code, which the policy decides
        is_357 = np.zeros(len(reports), dtype=bool)
        unusable = np.full(len(reports), not rules.unknown_allowed, dtype=bool)
    if non_us:
        return has_value & unusable, np.zeros(len(reports), dtype=bool)
    return np.zeros(len(reports), dtype=bool), has_value & is_357


def check_period(
    reports: pd.DataFrame,
    grid: pd.DatetimeIndex,
    in_period: np.ndarray | None,
    station_id: str | None,
    rules: Restrictions | None = None,
) -> PeriodCheck:
    """Count, per variable, the LST hours of the delivered period whose values may not be used.

    ``grid`` is the history grid; ``in_period`` (bool per grid hour, ``None`` = all) marks the
    delivered period. A report counts for the grid hour ``regularise`` assigns it to, so
    reports of the margin year and of hours outside the period are not counted, and several
    reports of one hour count once.
    """
    rules = rules or load_restrictions()
    non_us = rules.non_us_filter and not is_us_station(station_id, rules)
    check = PeriodCheck(non_us, station_mode_blocked=station_mode_blocked(station_id, rules))
    if reports.empty or len(grid) == 0:
        return check
    t_ns = pd.DatetimeIndex(reports[OBS_TIME]).as_unit("ns").asi8
    g_ns = grid.as_unit("ns").asi8
    pos = np.searchsorted(g_ns, t_ns + REGULARISE_WINDOW.value, side="right") - 1
    safe = np.where(pos >= 0, pos, 0)
    dist = t_ns - g_ns[safe]
    keep = (pos >= 0) & (dist >= -REGULARISE_WINDOW.value) & (dist < REGULARISE_WINDOW.value)
    if in_period is not None:
        keep &= np.asarray(in_period, dtype=bool)[safe]
    for var in _value_columns(reports):
        restricted, excluded = _bad_masks(reports, var, non_us, rules)
        if (n := len(np.unique(pos[keep & restricted]))) > 0:
            check.restricted[var] = n
        if (n := len(np.unique(pos[keep & excluded]))) > 0:
            check.excluded[var] = n
    return check


def remove_restricted(
    reports: pd.DataFrame, station_id: str | None, rules: Restrictions | None = None
) -> pd.DataFrame:
    """Set to NaN the values that may not be used; the station stays in station mode.

    Called after :func:`check_period` found nothing restricted in the delivered period. It
    removes source 357 values (every station) and, at a non-US station, restricted values in
    history hours outside the delivered period, so that they cannot reach the ground
    temperatures. Hours of the delivered period are not changed by the second part.
    """
    rules = rules or load_restrictions()
    non_us = rules.non_us_filter and not is_us_station(station_id, rules)
    out = reports.copy()
    for var in _value_columns(reports):
        restricted, excluded = _bad_masks(reports, var, non_us, rules)
        drop = restricted | excluded
        if drop.any():
            out.loc[drop, var] = np.nan
            for follower, lead in _FOLLOWS.items():
                if lead == var and follower in out.columns:
                    out.loc[drop, follower] = np.nan
    return out
