# T2 fix round 1: test report

Developer head tested: 065443e. Tester file added: tests/unit/core/test_core_round1_tester.py (no application code changed).

## Sandbox results (fresh `uv sync --locked`, Linux aarch64)
| # | Item | Test | Result |
|---|------|------|--------|
| 1 | put never recreates root (root removed after init: raises DataDirMissing, root absent, parent empty; root replaced by file also raises; put with root still works) | test_put_after_root_removed_raises_and_creates_nothing, test_put_root_replaced_by_file_raises, test_put_with_root_creates_source_and_key | PASS |
| 2 | corrupt deflate body (bytes 12-19 and 20-28 flipped, header intact, gzip.decompress confirmed to raise) is a miss | test_corrupt_deflate_body_is_miss x2 + developer's test_cache.py case | PASS |
| 3 | relative CACHE/JOBS dirs resolve against cwd; absolute unchanged | test_relative_cache_and_jobs_resolve_against_cwd + developer's test | PASS |
| 4 | fill_counts offset required: `fill_counts()` TypeError, `fill_counts(0.0)` works; `grep -rn "fill_counts()" src tests` only matches my negative test | test_fill_counts_offset_required | PASS |
| 5 | OWNER_GUIDE lines 7-8 (never creates data dir) and 45-47 (corrupt = miss, put never recreates root, offset has no default) match code | read and compared | PASS |

Commands: `uv sync --locked`; `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`.
Full suite: ruff clean, format clean, licences OK (46 packages), **150 passed**, 1 warning (multipart PendingDeprecation, pre-existing).

## Exact-head CI
Tester commit e453a20 (developer 065443e + tester test file and report): `ci` job **success**, run 48193298710 (developer's 065443e: run 48192807239, success). The final head, which only adds this CI note to the report, is checked in the PR body Verification section (docs-only commit; no code differs from e453a20).

## Uncovered criteria / handoff notes
None uncovered. Handoff was accurate (the manual byte range 14-23 works as stated).
