"""Shared helpers of the API tests."""

import warnings

with warnings.catch_warnings():
    # starlette's TestClient warns about httpx at import time; the project uses httpx on purpose
    warnings.simplefilter("ignore")
    from fastapi.testclient import TestClient

__all__ = ["TestClient"]
