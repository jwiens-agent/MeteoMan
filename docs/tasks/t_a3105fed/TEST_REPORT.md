# Test report: Cleanup 1 (t_a3105fed), PR #23

Developer head 06c8abb. Tests: `tests/unit/test_cleanup1_tester.py` (27 cases).

## Sandbox results (fresh `uv sync --locked`)
Commands:
- `uv run pytest tests/unit/test_cleanup1_tester.py -q` -> 27 passed
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` -> clean
- `uv run pytest -q` -> **1502 passed, 0 warnings** (1475 developer + 27 mine)
- Baseline `origin/main` (518b220): `1462 passed, 380 warnings`. Warnings 380 -> 0.

| Case | Result |
|---|---|
| Item 1: full-year UTC->LST->UTC identical (value and int64 ns) at 1.13, 5.1, -9.3, 5.75, -3.5; LST whole hours (5) | pass |
| Item 1: golden EPW with header tz set to each of the five offsets imports via `to_hourly`, and `epw_fields` accepts the index, hours 1,2,3 (5) | pass |
| `from_lst` rejects +-14.5 (2) | pass |
| Item 2: comment round-trips -0.01, -0.004, -0.04, 130000.01, 130000.04; never 0.0 / 130000.0 (5) | pass |
| Item 2: in-range Enthalpy field still `78500.0`, no comment | pass |
| Item 2: W at -40 C (H = -39500 J/kg, W = 3e-4) written within 5e-4 relative, >= 4 significant digits | pass |
| Item 5: conftest has exactly 2 `ignore:` filters, names pvlib / Pandas4Warning / python_multipart, no blanket `ignore::` or `simplefilter("ignore")` | pass |
| Warnings-as-errors around `lst_grid`/`to_lst`/`from_lst` | pass |
| Item 4: `reverse_import` and git-diff test gone from test_lst_tester_r1.py; run 48402122868 in t_835b991a report | pass |
| Item 3: OWNER_GUIDEs of 4 tasks mention clamped transit, 90.05 and scoped guarantee (4); scope sentence in `interval_sun` docstring and position.py | pass |

Filter lines quoted from tests/conftest.py (both narrow: message, category, module):
- `ignore:DatetimeIndex\.dayofyear is deprecated:pandas.errors.Pandas4Warning:pvlib\.`
- `ignore:Please use `import python_multipart` instead\.:PendingDeprecationWarning:importlib`

Scope: diff vs origin/main touches none of pyproject.toml, uv.lock, .github, README, tests/eplus, scripts, src/meteoman/jobs, SPEC.md, docs/PLAN.md.

## Uncovered criteria
None. The 89.5N test and the PR #21 equal/below-DB value assertions are the developer's tests; I read and ran them (pass) but did not rewrite them.

## Handoff notes
- Wording nit (not blocking): the four OWNER_GUIDEs use the sense of "start, end and clamped transit at < 90.05°, with the scoped guarantee" but not the literal string (word order differs; t_f7a1a713 refers to `interval_sun` instead of restating the guarantee).
- Handoff case 6 mentions the PR #21 test names correctly; no other errors found.
- Case 4 of the handoff uses -0.01 at -40 C, where W is 0.0166 (not small); I used H = -39500 to get a genuinely small W.

## Exact-head CI results
Run 48405976382 on the PR head: `ci` job conclusion `success`.
