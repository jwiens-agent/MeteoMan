# T2 Test report (tester)

PR #5, branch `feat/t2-core-types`. Developer head 1485e17; tester adds only test files and this report.

## Sandbox results (fresh `uv sync --locked`)
Commands: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`;
`uv run python scripts/check_licenses.py`; `uv run pytest -q`.
Result: lint clean, format clean, licence check OK, 140 passed (108 developer + 32 tester), 1 warning.

Tester tests (independent of the developer's): `tests/unit/core/test_config_tester.py`,
`test_cache_tester.py`, `test_model_tester.py`. All 32 pass.

| Criterion | Cases | Result |
|---|---|---|
| AC-1 missing data dir: `DataDirMissing`, message has path and "drive may be unplugged", nothing created (target, its parent, cwd) | test_missing_data_dir_message_and_not_created, test_default_external_missing_does_not_create, test_existing_root_does_not_create_subdirs | pass |
| AC-1 env edge cases (workers 0/abc, retention -1, secret not in repr) | test_bad_numbers_rejected (3), test_secret_not_in_repr | pass |
| AC-2 round trip, gzip magic, sidecar sha256/url/retrieved_utc | test_round_trip_gzip_sidecar | pass |
| AC-2 atomic write (no .tmp; failed rename keeps old entry) | test_no_temp_files_and_atomic_failure | pass |
| AC-2 max_age expiry | test_expiry | pass |
| AC-2 corrupt entry = miss (tamper, bad gzip, bad/missing sidecar) | test_corrupt_entries_are_misses | pass |
| AC-2 ignores `._*` when listing | test_listing_ignores_appledouble | pass |
| AC-2 path traversal (12 keys x source/key x get/put; nothing created outside root) | test_traversal_rejected_nothing_created | pass |
| AC-2 RawCache(missing root) creates nothing, incl. parents; negative-coordinate keys OK | test_missing_root_not_created, test_negative_coordinate_key_ok | pass |
| AC-3 fill_counts hand-built (UTC and local offset, month boundary) | test_fill_counts_hand_built, test_fill_counts_local_offset | pass |
| §1 interfaces (variables, Flag codes, frozen Site, SourceKind, SourceData fields, SourceAdapter protocol, HourlyData validation/empty) | test_empty_defaults, test_rejects_non_utc_and_mismatch, test_section1_types, test_source_protocol | pass |

Uncovered criteria: none. `external/` does not exist in the sandbox and no test touched it.

## Handoff notes
Handoff was clear and followable. The by-hand AC-1 snippet was not run separately; the same
behaviour is asserted by the tests above. Not tested: `Settings.ensure_dirs` parent-missing path
(covered by the developer's tests only).

## Exact-head CI results
Head 18a6336 (developer 1485e17 + tester tests and report), run 48190503486: job `ci` conclusion success (140 tests). The final head differs from 18a6336 only by this line; its run id and conclusion are in the PR body Verification section and the card summary.
