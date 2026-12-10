"""Record the NASA POWER fixtures from the live API (no key needed).

    uv run python scripts/record/power.py [--out-dir tests/fixtures/power]

Writes two one-day replies, exactly as POWER sent them (one request each):

* ``chicago_2023-06-21.json``: Chicago (41.98, -87.90), 2023-06-21, real values;
* ``fill_2026-09-01.json``: the same point on a day POWER had not published yet when
  this was recorded (2026-12-09), so every value is the fill value -999.0.
  This fixture is frozen: re-recording it once
  that day is published would no longer give fill values (the unit tests build on it).
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import httpx

from meteoman.sources.power import build_url

DEFAULT_OUT = Path("tests/fixtures/power")
RECORDINGS = (
    ("chicago_2023-06-21.json", dt.date(2023, 6, 21)),
    ("fill_2026-09-01.json", dt.date(2026, 9, 1)),
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lat", type=float, default=41.98)
    ap.add_argument("--lon", type=float, default=-87.90)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, day in RECORDINGS:
        url = build_url(args.lat, args.lon, day, day)
        resp = httpx.get(url, timeout=60.0, headers={"User-Agent": "MeteoMan"})
        resp.raise_for_status()
        (args.out_dir / name).write_bytes(resp.content)
        print(f"wrote {args.out_dir / name} ({len(resp.content)} bytes) from {url}")


if __name__ == "__main__":
    main()
