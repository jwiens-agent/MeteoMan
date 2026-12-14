"""A fake CDS client that answers any date range with a CDS-like CSV (tests only)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from meteoman.sources.era5 import CdsRequestError


def csv_for(request: dict) -> bytes:
    """A CDS-like CSV for the request's date range; values vary with the time."""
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


class BatchClient:
    """Replays a CDS-like CSV for whatever dates are asked; can reject big requests."""

    def __init__(self, *, max_years: int | None = None, error: str = "request too large"):
        self.calls: list[tuple[str, dict]] = []
        self.max_years = max_years
        self.error = error

    def retrieve(self, dataset: str, request: dict) -> bytes:
        self.calls.append((dataset, request))
        first, last = request["date"].split("/")
        span = int(last[:4]) - int(first[:4]) + 1
        if self.max_years is not None and span > self.max_years:
            raise CdsRequestError(f"CDS request for {dataset} failed (HTTPError): {self.error}")
        return csv_for(request)

    @property
    def dates(self) -> list[str]:
        return [req["date"] for _, req in self.calls]
