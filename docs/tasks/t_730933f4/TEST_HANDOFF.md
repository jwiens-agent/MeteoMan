# T2 Test handoff: core types, settings and raw cache

Branch `feat/t2-core-types`. Card t_730933f4. Everything is offline; tests use `tmp_path` only
and never touch `external/` or `/Volumes`.

## Setup (fresh sandbox)

```
git fetch origin && git checkout feat/t2-core-types
uv sync --locked
```

## Full suite

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: lint clean, licence check prints `OK`, all tests pass (new tests are in
`tests/unit/core/test_config.py`, `test_cache.py`, `test_model.py`).

## Acceptance cases

### AC-1 Settings with a missing data dir (`tests/unit/core/test_config.py`)
Run `uv run pytest tests/unit/core/test_config.py -q`, then by hand:
```
cd "$(mktemp -d)" && uv run --project <repo> python - <<'EOF'
from pathlib import Path
from meteoman.core.config import Settings
from meteoman.core.errors import DataDirMissing
p = Path("unplugged/MeteoMan")
try:
    Settings.from_env({"METEOMAN_DATA_DIR": str(p)})
except DataDirMissing as e:
    print(e)
print("exists:", p.exists(), p.parent.exists())
EOF
```
Expected: message `MeteoMan data directory unplugged/MeteoMan does not exist. If it is on the external
drive, the drive may be unplugged. Set METEOMAN_DATA_DIR.` then `exists: False False`.
Also: no env var and no `./external` -> `DataDirMissing` naming `<cwd>/external`; with `./external`
present it is used and `cache_dir`/`jobs_dir` are `external/cache`, `external/jobs` (not created by
`from_env`). `Settings.ensure_dirs()` creates only `cache/` and `jobs/` in an existing root and
raises `DataDirMissing` (creating nothing) if a parent is missing.

### AC-2 RawCache (`test_cache.py`)
- Round trip: `put("ghcnh","USW00094846",2023,b"...",{"url":"u"})`, `get(..., None)` returns the same bytes.
- On disk: `<root>/ghcnh/USW00094846/2023.gz` starts with bytes `1f 8b`; `2023.json` holds `sha256`
  (of the uncompressed payload), `url`, `retrieved_utc` (tz-aware ISO), plus your meta keys.
- Atomic: no `*.tmp` left after put; if the rename fails the old entry is intact and no temp file remains.
- Expiry: entry with `retrieved_utc` 30 h ago: `get(max_age=timedelta(hours=24))` -> `None`;
  `max_age=None` or 2 days -> bytes. Tampered `.gz` (sha mismatch), bad gzip, bad/missing sidecar -> `None`.
- Listing: `years(source,key)` and `keys(source)` ignore `._*` files (and anything starting with `.`).
- Traversal: source or key `..`, `../x`, `a/b`, `a\b`, `/abs`, empty, `.`, `.hidden`, `._x`, `a..b`,
  NUL -> `InvalidCacheKey` from both `get` and `put`; nothing is created outside the root.
- `RawCache(missing_dir)` raises `DataDirMissing` and creates nothing, including parents.
- `max_age_for_year` (D10): year ended > 90 days ago -> `None`, otherwise 24 h.

### AC-3 `HourlyData.fill_counts()` (`test_model.py`)
Hand-built example in `test_fill_counts_hand_built_example`: 5 hourly interval ends
2023-01-31 22:00..2023-02-01 02:00 UTC, DRY_BULB flags `[0,0,1,2,0]`, GHI all `9` gives counts
`(dry_bulb,2023,1,0)=2, (…,1,1)=1, (…,2,0)=1, (…,2,2)=1, (ghi,2023,1,9)=3, (ghi,2023,2,9)=2`
(interval ending 00:00 Feb 1 belongs to January). With `tz_offset_h=-6` months follow local standard
time (hour 24 of Dec 31 counts in December).

## Edge cases to try
- `METEOMAN_MAX_WORKERS=0` or `abc`, `METEOMAN_RETENTION_DAYS=-1` -> `SettingsError`.
- `METEOMAN_FAKE_SOURCES` is true only for exactly `1`.
- `repr(settings)` does not contain `CDSAPI_KEY`.
- `HourlyData` rejects a naive or non-UTC index and mismatched flags/qc_failed frames.
- Keys with a leading `-` (negative coordinates, e.g. `-33.9_151.2`) are accepted.

## Interface check against PLAN §1
`from meteoman.core import variables as v; v.DRY_BULB == "dry_bulb_c"`; `Flag` codes 0..5 and 9;
`Site` is frozen; `SourceKind` values `station/reanalysis/solar`; a structural class passes
`isinstance(x, SourceAdapter)`.
