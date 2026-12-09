"""Run the jobs tests with the multiprocessing default start method forced to 'spawn'.

Usage: uv run python docs/tasks/t_231bac5c/tester/run_spawn.py
"""

import multiprocessing
import sys

import pytest

if __name__ == "__main__":
    multiprocessing.set_start_method("spawn", force=True)
    print("default start method:", multiprocessing.get_start_method())
    sys.exit(pytest.main(["tests/unit/jobs", "-q", "-p", "no:cacheprovider"]))
