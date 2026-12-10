"""Check a downloaded file with the real EPW reader (called by flow.spec.ts).

``check_epw.py FILE.epw`` parses it with ``read_epw`` and prints one JSON line.
``check_epw.py BUNDLE.zip`` does the same for every .epw inside and also lists the names.
Exit status 1 (with the parser's message on stderr) when a file does not parse.
"""

import json
import sys
import zipfile
from pathlib import Path

from meteoman.epw.reader import read_epw


def describe(data: bytes) -> dict:
    epw = read_epw(data)
    return {"rows": len(epw.data), "ok": True}


def main(path: str) -> int:
    p = Path(path)
    if p.suffix == ".zip":
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            epws = {n: describe(z.read(n)) for n in names if n.lower().endswith(".epw")}
        print(json.dumps({"names": names, "epws": epws}))
    else:
        print(json.dumps(describe(p.read_bytes())))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1]))
    except Exception as exc:  # report any parse failure as a plain message
        print(f"read_epw failed: {exc}", file=sys.stderr)
        sys.exit(1)
