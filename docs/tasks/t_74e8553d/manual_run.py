"""Manual T24 run on the offline fakes and on an uploaded EPW.

    uv run python docs/tasks/t_74e8553d/manual_run.py OUT_DIR [UPLOAD.epw]

Writes the DDY products of a Chicago history built from the fake sources (2022-2023) to
OUT_DIR/history, and of the uploaded EPW (default: the TMYx test fixture) to OUT_DIR/upload.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))

from support.synth import CHICAGO, make_registry  # noqa: E402

from meteoman.core.config import Settings  # noqa: E402
from meteoman.products.ddy import run_ddy, run_ddy_upload  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    upload = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "tests/fixtures/epw/tmyx_small.epw"
    settings = Settings(data_dir=out, cache_dir=out / "cache", jobs_dir=out / "jobs")
    for sub in ("history", "upload"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    request = {
        "product": "ddy",
        "location": {
            "lat": CHICAGO.lat,
            "lon": CHICAGO.lon,
            "elevation_m": CHICAGO.elevation_m,
            "tz_offset_h": CHICAGO.tz_offset_h,
            "name": CHICAGO.name,
        },
        "period": {"start_year": 2022, "end_year": 2023},
    }
    hist = run_ddy(request, make_registry(), settings, out_dir=out / "history")
    print("history:", *[p.name for p in (*hist.files, hist.bundle)], sep="\n  ")
    up = run_ddy_upload(
        {"product": "ddy_upload", "upload_id": "manual"}, upload, settings, out_dir=out / "upload"
    )
    print("upload:", *[p.name for p in (*up.files, up.bundle)], sep="\n  ")
    print("upload warnings:", [w.code for w in up.report.warnings] or "none")


main()
