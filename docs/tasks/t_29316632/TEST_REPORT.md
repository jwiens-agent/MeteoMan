# T14 round 2 — TEST_REPORT

Developer head under test: d5ea05b. Tester file: tests/unit/preprocess/test_regularise_round2_tester.py (8 cases).

## Sandbox
Commands: `uv sync --locked` (a .venv already existed; lockfile check passed), `uv run ruff check .`, `uv run ruff format --check .`, `uv run python scripts/check_licenses.py`, `uv run pytest -q`.
- Developer suite: 1000 passed. With my 8 cases: 1008 passed. ruff, format and licence checks clean.
- Source diff vs round 1 is one line (`df = df.reset_index(drop=True)` in `_drop_duplicates`); nothing else in src changed.

| Case | Result |
|---|---|
| Architect probe: counts (1, 1) with and without ignore_index, identical values | PASS |
| Non-default index: string labels | PASS |
| Non-default index: shuffled integers | PASS |
| Non-default index: all-zero (fully repeated) labels | PASS |
| FM15 kept over FM16, either input order, with/without ignore_index (4 cases) | PASS |

Negative check: with round-1 regularise.py swapped in, 4 of the 8 fail (probe, constant index, FM16-first with no ignore_index x2). The new head fixes them. Source was restored afterwards.

## Exact-head CI
See the section appended below after the run.

## Coverage / handoff notes
- Every card criterion (position-based dedupe, the no-ignore_index test, counts and value equality) is covered. Optional items (type rank once, Etc/UTC) not done, as stated.
- TEST_HANDOFF says 1000 passed; CI reported 1033 and I get 1000 locally. The gap is unexplained; the handoff's own note says to use CI's count.
