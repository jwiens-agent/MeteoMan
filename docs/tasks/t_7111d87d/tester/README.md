Tester harness: the emitted-code scan (AST, any `*Warning(code, ...)` call under src/) lives in
tests/unit/report/test_report_tester.py. Schema mutation check: rename `Report.warnings` locally,
run `uv run pytest tests/unit/report -q`, revert.
