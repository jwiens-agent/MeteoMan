"""Record a 3-day ERA5 CSV fixture from the live CDS (needs CDSAPI_KEY; never prints it).

    uv run python scripts/record/era5.py [--lat 41.98] [--lon -87.90] [--start 2023-06-20]
        [--days 3] [--out tests/fixtures/era5/chicago_2023-06-20_22.csv]

One point, a few days, one request: CDS asks for sequential requests and small ones.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import zipfile
from pathlib import Path

from meteoman.sources.era5 import DATASET_ID, CdsApiClient, build_request

DEFAULT_OUT = Path("tests/fixtures/era5/chicago_2023-06-20_22.csv")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lat", type=float, default=41.98)
    ap.add_argument("--lon", type=float, default=-87.90)
    ap.add_argument("--start", type=dt.date.fromisoformat, default=dt.date(2023, 6, 20))
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    end = args.start + dt.timedelta(days=args.days - 1)
    request = build_request(args.lat, args.lon, args.start, end)
    payload = CdsApiClient().retrieve(DATASET_ID, request)
    if payload[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            payload = zf.read([n for n in zf.namelist() if n.endswith(".csv")][0])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(payload)
    print(f"wrote {args.out} ({len(payload)} bytes) for {request['date']}")


if __name__ == "__main__":
    main()
