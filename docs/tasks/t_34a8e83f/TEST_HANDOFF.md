# T2 fix round 1: test handoff (items 1-5)

Setup: `git fetch origin && git checkout feat/t2-core-types && uv sync --locked`

| # | Check | Command / input | Expected |
|---|-------|-----------------|----------|
| 1 | put never recreates root | `uv run pytest -q tests/unit/core/test_cache.py -k never_recreates` | pass. Manual probe: `RawCache(root)`, `root.rmdir()`, `put(...)` raises `DataDirMissing`, `root.exists()` is False. Also `put` still works when root exists and creates `<source>/<key>` |
| 2 | corrupt deflate body is a miss | `uv run pytest -q tests/unit/core/test_cache.py -k corrupt` | pass. Manual: flip bytes 14-23 of a `.gz`, `get` returns None, no exception |
| 3 | relative cache/jobs dirs | `uv run pytest -q tests/unit/core/test_config.py -k relative` | `cache_dir == cwd/c/raw`, `jobs_dir == cwd/j` |
| 4 | fill_counts offset required | `fill_counts()` raises `TypeError`; `fill_counts(0.0)` works; `grep -rn "fill_counts()" src tests` finds nothing | as stated |
| 5 | OWNER_GUIDE matches code | read docs/tasks/t_730933f4/OWNER_GUIDE.md "Decisions" section | says root never recreated, corrupt entries are misses, offset has no default |

Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`. Expected: all pass (previous count plus 3 new tests).
Only files touched: src/meteoman/core/{cache,config,model}.py, tests/unit/core/*, docs/tasks/t_730933f4, docs/tasks/t_34a8e83f.
