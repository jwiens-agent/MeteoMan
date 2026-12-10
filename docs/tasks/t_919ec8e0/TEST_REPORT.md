# Test report: t_919ec8e0 (Cleanup 3), PR #31

Developer head tested: 325d5e1. Tester tests: `tests/unit/test_cleanup3_tester.py` (21 cases).

## Sandbox results (not CI)
Commands: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`; `uv run python scripts/check_licenses.py`; `TMPDIR=<scratch> uv run pytest`.
- ruff check, format and licence check: clean.
- Full suite: **2046 passed, 8 skipped, 7 deselected, 0 warnings** (2025 developer + 21 tester).
- Tester file alone: 21 passed.
- Mutation check on a scratch clone (removed the 77777 rule, the future-stamp rule, the ERA5 `end` rule, `GhcnhError(SourceUnavailable)`): 7 of 21 tester cases failed, so the tests can fail.

| Item | Cases (all PASS) |
|---|---|
| 1 ERA5 | partial year (sidecar end 2023-08-08) refetched exactly once then hit (2 requests total); final year retrieved 2024-04-15 is a hit 10 years later; retrieved inside the grace window expires after 24 h; hand-written bad sidecars (no `end`, earlier `end`, garbage `end`, no `retrieved_utc`, naive, far-future) all miss; good sidecar with +02:00 offset hits |
| 2 GHCNh | mid-year stamp refetched once then hit; stamp 2024-04-05 permanent; recent stamp expires after 24 h; naive / far-future / empty stamp miss |
| 3 hierarchy | isinstance for `CdsRequestError`, `Era5FormatError`, `GhcnhError`, `GhcnhFormatError`; ValueError bases kept; `CredentialsMissing` not SourceUnavailable; `power.SourceUnavailable is core.errors.SourceUnavailable`; a real HTTP 500 through GhcnhAdapter raises SourceUnavailable |
| 4 future stamp | +4 min hit, +6 min miss, past stamp hit |
| 6 warnings | `parse_psv` on the fixture with warnings as errors: clean; whole suite 0 warnings |
| 7 EPW | written line field 26 = `77777`, `21999`, `77777` for 22000 / 21999 / 22000.5; 35 fields; canonical frame unchanged |
| 5 nits | inspected diff: docs lines fixed as asked, `test_power_r1` fixture now ends Dec 31 and asserts the last index is Jan 1 00:00, doc-wording assertion removed |

Scope: no changes under pipeline/, registry, fake.py, tests/support/, pyproject, uv.lock or .github/.

## Criteria coverage
All seven items are covered. Item 5 is checked by the developer's tests and my diff inspection, not a new tester test.

## Notes on the handoff
- The handoff is accurate. Case 8 boundary (exactly 5 min is a hit) is covered by the developer's tests; I tested 4 and 6 minutes.
- Sandbox: /tmp (512 MB tmpfs) was full from other jobs, which made `test_live_marker_collects_zero_and_exits_zero` fail with "No space left on device" in a nested pytest run. Running with `TMPDIR` pointed at scratch fixed it. This is an environment issue, not a code issue.

## CI (exact head)
Filled in below after the push.
