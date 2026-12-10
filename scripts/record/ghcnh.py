"""Record the small GHCNh by-year PSV fixture used by tests/unit/sources/test_ghcnh.py (PLAN T11).

Downloads the real by-year file for one station and writes only the rows of a few days, with
the full 329-column header and every row unchanged, to

    tests/fixtures/ghcnh/USW00094846_2023-01-01_03.psv

then appends ONE exact copy of the first SPECI (FM16) row, so the fixture holds a duplicate
report as the acceptance test needs it (the only edited line; it is a verbatim copy).

Run from the repo root:  uv run python scripts/record/ghcnh.py
Never commit a full year PSV: only the trimmed fixture.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from meteoman.sources.ghcnh import psv_url  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "ghcnh"
STATION, YEAR = "USW00094846", 2023
DAYS = ("2023-01-01", "2023-01-02", "2023-01-03")


def main() -> None:
    resp = httpx.get(psv_url(STATION, YEAR), timeout=120.0, follow_redirects=True)
    resp.raise_for_status()
    lines = resp.text.splitlines()
    header = lines[0].split("|")
    date_i = header.index("DATE")
    rows = [ln for ln in lines[1:] if ln.split("|")[date_i][:10] in DAYS]
    speci_i = header.index("temperature_Report_Type")
    speci = next(ln for ln in rows if ln.split("|")[speci_i] == "FM16")
    rows.append(speci)  # verbatim duplicate of the first SPECI report
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{STATION}_{DAYS[0]}_03.psv"
    path.write_text("\n".join([lines[0], *rows]) + "\n")
    print(f"wrote {path} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
