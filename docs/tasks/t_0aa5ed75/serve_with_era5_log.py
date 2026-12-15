"""Start ``meteoman serve`` with INFO logging, so the ``ERA5 request: ...`` lines are printed.

Why a file and not ``python -c``: jobs run in *spawned* worker processes. A spawned worker
re-imports this file as its main module, so the ``logging.basicConfig`` call below (top level)
runs there too. Only ``main(["serve"])`` sits under ``if __name__ == "__main__"``.

Usage (from the repository root)::

    uv run python docs/tasks/t_0aa5ed75/serve_with_era5_log.py

Set ``ERA5_OFFLINE_FAKE=1`` to answer every ERA5 request from a built-in fake instead of the real
CDS (no key, no network). The fake logs one ``FAKE CDS retrieve: <dates>`` line per request, so
the number of requests can be counted. The fake is installed at top level for the same reason.
"""

from __future__ import annotations

import logging
import os
import sys

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

if os.environ.get("ERA5_OFFLINE_FAKE") == "1":
    import numpy as np
    import pandas as pd

    from meteoman.sources import era5 as _era5

    def _fake_retrieve(self, dataset: str, request: dict) -> bytes:  # noqa: ARG001
        logging.getLogger("fake-cds").info("FAKE CDS retrieve: %s", request["date"])
        first, last = request["date"].split("/")
        times = pd.date_range(first, pd.Timestamp(last) + pd.Timedelta(hours=23), freq="h")
        phase = ((times - pd.Timestamp("2000-01-01")) / pd.Timedelta(hours=1)).to_numpy(float)
        df = pd.DataFrame(
            {
                "valid_time": times.strftime("%Y-%m-%d %H:%M:%S"),
                "u10": np.sin(phase / 7.0) * 3.0,
                "v10": np.cos(phase / 11.0) * 2.0,
                "d2m": 275.0 + np.sin(phase / 24.0),
                "t2m": 283.0 + 8.0 * np.sin(phase / 24.0 * 2 * np.pi),
                "msl": 101325.0 + phase * 0.1,
                "sp": 99000.0 + phase * 0.1,
                "ssrd": np.abs(np.sin(phase / 24.0 * np.pi)) * 1.0e6,
                "strd": 1.0e6 + phase,
                "tcc": (phase % 11) / 10.0,
                "tp": (phase % 5) * 1e-4,
            }
        )
        df["latitude"] = 50.0
        df["longitude"] = 8.5
        return df.to_csv(index=False).encode()

    _era5.CdsApiClient.retrieve = _fake_retrieve  # type: ignore[method-assign]
    _era5.check_credentials = lambda: None  # no key needed for the offline fake

if __name__ == "__main__":
    from meteoman.__main__ import main

    sys.exit(main(["serve"]))
