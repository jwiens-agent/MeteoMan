# Test handoff: t_919ec8e0 (Cleanup 3)

Branch `chore/cleanup-3`.

## Setup
```
uv sync --locked
```
Full suite: `uv run pytest` -> **2025 passed, 8 skipped, 7 deselected, 0 warnings**. Also `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py`.

## Cases (pin `now` via the adapter's `now=` argument; hand-write sidecars with `RawCache.put(..., meta)` or by editing `<year>.json`)
| # | Item | Input | Expected |
|---|------|-------|----------|
| 1 | ERA5 permanence | fetch 2024 with now=2024-07-01 (sidecar `end` 2024-06-24), then fetch with now=2025-06-01 | 2nd call refetches once (`cache_hit` False, `end` now 2024-12-31); 3rd call is a hit |
| 2 | ERA5 permanence | fetch 2024 with now=2025-04-20, read with now=2031 | hit, no new request |
| 3 | ERA5 bad sidecar | remove `end`; `end` 2024-12-30; remove/naive/future `retrieved_utc` | each is a miss (refetch) |
| 4 | ERA5 recent | retrieved 2025-02-01 for 2024 | hit up to 24 h later, miss after |
| 5 | GHCNh permanence | seed 2024 retrieved 2024-07-01, read now=2025-06-01 | refetched once, then hit |
| 6 | GHCNh permanence | seed 2024 retrieved 2025-04-02, read now=2031 | hit, no request |
| 7 | GHCNh bad stamp | naive / far-future / garbage `retrieved_utc` | miss |
| 8 | Future stamp | `entry_retrieved` with stamp now+5 min (hit) and now+5 min+1 s (miss) | as stated |
| 9 | Errors | `isinstance` / `issubclass` | `CdsRequestError`, `Era5FormatError`, `GhcnhError`, `GhcnhFormatError`, `PowerFormatError` are `SourceUnavailable`; `Era5FormatError` and `GhcnhFormatError` still `ValueError`; `CredentialsMissing` is a `MeteoManError` but NOT `SourceUnavailable`; `power.SourceUnavailable is core.errors.SourceUnavailable` |
| 10 | Warnings | `uv run pytest` | 0 warnings |
| 11 | EPW ceiling | ceiling values 22000, 21999, 30000 through `write_epw` | field 26 is `77777`, `21999`, `77777`; canonical frame still 22000/21999/30000 |
| 12 | POWER attribution | `test_whole_year_fetch_reports_that_year` | passes; breaks if `_meta` uses interval ends instead of starts |
| 13 | Docs | `docs/tasks/t_c9e0a27d/OWNER_GUIDE.md` lines 6, 28 and `TEST_HANDOFF.md` line 36 | SourceUnavailable home is `core/errors.py`; line 6 says an unparsable 200 raises it at once |

Cases 1-9 and 11-12 are automated in `tests/unit/sources/test_cleanup3.py`, `tests/unit/epw/test_writer.py` and `tests/unit/sources/test_power_r1.py`.

## Edge cases
- Entry exactly at the 5 min skew limit is still a hit.
- Old ERA5 sidecars without `end` are a miss.
- POWER behaviour is unchanged apart from the future-stamp rule.
