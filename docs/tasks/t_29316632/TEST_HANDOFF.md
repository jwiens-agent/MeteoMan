# T14 round 2 — test handoff

Change: `_drop_duplicates` (src/meteoman/preprocess/regularise.py) now resets the index first, so it works by position. Before, a frame built with `pd.concat` (no ignore_index, repeated labels) lost or kept the wrong rows.

## Setup
    git fetch origin && git checkout feat/t14-regularise   # or your worktree at origin/feat/t14-regularise
    uv sync --locked

## Cases
1. Architect probe. Concat [FM15 + FM16 identical at 12:00] with [two distinct reports at 13:00 and 13:10], once with `ignore_index=True` and once without. Grid 10:00..13:00 UTC.
   Expected: both runs give `duplicates_dropped == 1`, `multi_report_hours == 1`, identical `data.values`.
   Covered by `test_duplicates_by_position_when_index_labels_repeat`; it fails on the round-1 code.
2. Non-default index (string labels, shuffled integer index, duplicate labels). Expected: same counts and values as the default index.
3. Round-1 rule: FM15 kept over FM16 whatever the input order (`test_same_observation_as_fm15_and_fm16_is_one_duplicate`).

## Full suite
    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
Expected: 1000 passed locally (999 before this round plus 1 new test). Check CI's count on the final head.
Optional items (type rank once, Etc/UTC) were not done.
