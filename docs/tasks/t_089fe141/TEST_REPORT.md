# T1 TEST_REPORT (tester, card t_089fe141, PR #4)

Developer head tested: `c4e8db6`. Tester added `tests/unit/test_ci_skeleton_tester.py` (14 tests) and this report. No application code was changed.

## 1. Sandbox results (fresh `uv sync --locked`, Python 3.12.16, linux-aarch64)

Environment note: `/tmp` and `/var/tmp` in the sandbox are small tmpfs mounts, so the venv went to `/opt/t1venv` (`UV_PROJECT_ENVIRONMENT=/opt/t1venv UV_LINK_MODE=copy`). Not a project issue.

Commands and results:
- `uv sync --locked` exit 0; `git status --short` clean; `uv lock --check` exit 0.
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest`: all exit 0. Licence check ends `OK: 46 packages checked, 4 via overrides.` Developer's 36 tests pass; with my 14 the suite is 50 passed, 1 warning (python-multipart import-name PendingDeprecationWarning from the smoke test; harmless).
- `uv run pytest -m live`, `-m external`, `-m eplus`: "36 deselected", no error, exit 0 (live exit confirmed 0). `uv run pytest --strict-markers` clean; `--markers` lists live, external, eplus.
- GPL probe by hand (`/opt/probe.py` from the handoff): prints the failing table, `evil` on stderr, `exit= 1`.
- `git check-ignore -v external .venv/x node_modules/x frontend/dist/x a.epw b.ddy` all ignored; `tests/fixtures/x/a.epw` not ignored (rc 1).
- `.python-version` = `3.12`; `meteoman.__version__` = `0.1.0`.

Handoff cases (TEST_HANDOFF.md) and my automated coverage:

| # | Case | Result | Automated in |
|---|---|---|---|
| 1 | Triggers only pull_request + workflow_dispatch | PASS | test_triggers_only_pull_request_and_workflow_dispatch |
| 1 | paths-ignore `**/*.md`, `docs/**` | PASS | test_paths_ignore_on_pull_request |
| 2 | Concurrency group, cancel-in-progress | PASS | test_concurrency_group_and_cancel |
| 3 | Single job `ci`, ubuntu-latest, timeout 10, no matrix | PASS | test_single_job_ci_ubuntu_timeout_no_matrix |
| 3 | Step order and setup-uv cache on uv.lock | PASS | test_steps_in_required_order |
| 3 | No EnergyPlus step, no `[skip ci]` | PASS | test_no_eplus_or_skip_ci_in_workflow |
| 4 | PR CI green | PASS (see section 2) | n/a |
| 5 | GPL unit probe (developer tests) | PASS | tests/unit/test_check_licenses.py |
| 5 | GPL end to end: real fake `.dist-info` with GPL licence on PYTHONPATH, script run unmocked | PASS (nonzero exit, name reported) | test_real_gpl_dist_info_makes_script_exit_nonzero |
| 6 | GPL probe by hand | PASS | manual |
| 7 | Offline tests | PASS | full suite |
| 8 | live/external/eplus collect 0, exit 0 | PASS | test_live_marker_collects_zero_and_exits_zero |
| 9 | Markers registered, addopts | PASS | test_markers_registered_and_addopts |
| 10 | Licence table, clean run exits 0 | PASS | test_clean_environment_script_exits_zero_and_lists_packages |
| 11 | Dependencies exactly section 5 (runtime and dev) | PASS | test_runtime_dependencies_exactly_section5, test_dev_dependencies_exactly_section5 |
| 12 | Python pin, version | PASS | test_python_pin_and_requirement |
| 13 | Ignore rules | PASS | manual |
| 14 | Lock current | PASS | manual |
| - | Ruff config (100, E,F,I,B,UP) | PASS | test_ruff_config |

Not verified end to end: "a `.md`/`docs`-only PR does not start CI". Only the `paths-ignore` config was read. GitHub evaluates `paths-ignore` on a pull request against the whole PR diff, so a docs-only commit pushed to a PR that also changes code still starts a run (observed on this PR). The rule only skips PRs whose entire diff is Markdown or docs.

## 2. Exact-head CI results

- `cfae22b` (developer c4e8db6 + tester tests and report): run 48186907070, job `ci` conclusion `success` (Lint "All checks passed!", Licence "OK: 46 packages checked, 4 via overrides.", Tests "50 passed, 1 warning").
- `4d24940` (adds a CI section to this report): run 48187039006, job `ci` conclusion `success`.
- The final head (the commit that corrects this report) and its run id are in the PR body Verification section and the Kanban verdict. Earlier developer run 48186465878 (c4e8db6) also `success`. No empty or retrigger commits were pushed.

## 3. Acceptance criteria coverage

All seven T1 acceptance bullets are covered (triggers, paths-ignore, concurrency, job shape and steps, green PR CI plus GPL probe, offline pass and `-m live` collecting 0, no extra dependency plus licence table). Uncovered: none.

## 4. Handoff notes

- Handoff was accurate and followable. Minor: setup says `git checkout feat/t1-ci-skeleton`; in a worktree the branch is already checked out under another name, so I used the existing worktree at the same commit.
- Extra developer additions to note: the `extend-exclude = ["*.md"]` ruff setting and a `tests/conftest.py` hook turning pytest's exit 5 into 0 for empty `-m` selections (the hook is what makes `-m live` exit 0; plain pytest would exit 5).
- Four licence overrides (cffi, numpy, timezonefinder, timezonefinder-data) are flagged for the architect, each with a reason.


