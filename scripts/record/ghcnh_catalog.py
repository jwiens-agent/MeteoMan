"""Record the small GHCNh catalog fixtures used by tests/unit/stations (PLAN T10).

Downloads the real station list and streams the real inventory (~93 MB), keeps only the
stations named in ``STATION_IDS`` and writes

    tests/fixtures/ghcnh/station-list.csv   (header + selected rows, unchanged)
    tests/fixtures/ghcnh/inventory.txt      (header + selected rows, unchanged)

Run from the repo root:  uv run python scripts/record/ghcnh_catalog.py
Never commit the full list or inventory: only these trimmed files.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from meteoman.stations.catalog import INVENTORY_URL, STATION_LIST_URL  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "ghcnh"

STATION_IDS = [
    # Chicago area (nearby tests, exact-ID and name-prefix ranking)
    "USW00094846", "USW00014819", "USW00094866", "USW00094892", "USW00004838",
    "USW00014855", "USW00014881", "USW00004831", "USW00004808", "USW00004807",
    "USL000CHII2", "USC00111577", "USP111557-1", "USL000PCOC1",
    # Madrid
    "SPN00003129", "SPM00008222", "SPM00008220", "SPMU0098221", "SPM00008273",
    "SPN0009501X",
    # Adelaide
    "ASN00023034", "ASN00023000", "ASA00956720", "ASU34-00001", "AYM00088956",
    # Odd rows: elevation sentinel, tiny records, other countries
    "CAN0220B6Q3", "ACL000BARA9", "ACM00078861", "ACU55-00189", "AFA00409814",
    "AFI0000OAGN", "NPU00000020",
    "ARI0000SAWU", "BRI0000SBSC", "BRM00083115", "BLU00085245",
    "USW00003017", "USW00022521", "USW00000160", "USI0000KBOU", "USC00050843",
    "USW00000269", "USW00094075", "USC00241008",
    "SPN000C449A", "SPN0001229X", "ASN00012038", "BRM00081876", "ARU00087912",
]  # fmt: skip


def main() -> None:
    wanted = set(STATION_IDS)
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=httpx.Timeout(120.0), follow_redirects=True) as client:
        resp = client.get(STATION_LIST_URL)
        resp.raise_for_status()
        lines = resp.text.splitlines()
        rows = [lines[0]] + [ln for ln in lines[1:] if ln.split(",", 1)[0] in wanted]
        (OUT / "station-list.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        inv = []
        with client.stream("GET", INVENTORY_URL) as r:
            r.raise_for_status()
            for ln in r.iter_lines():
                first = ln.split(None, 1)[0] if ln.strip() else ""
                if first == "GHCNh_ID" or first in wanted:
                    inv.append(ln)
        (OUT / "inventory.txt").write_text("\n".join(inv) + "\n", encoding="utf-8")
    print(f"station-list.csv: {len(rows) - 1} stations; inventory.txt: {len(inv) - 1} lines")
    missing = wanted - {ln.split(",", 1)[0] for ln in rows[1:]}
    if missing:
        print("not found in the live list:", sorted(missing))


if __name__ == "__main__":
    main()
