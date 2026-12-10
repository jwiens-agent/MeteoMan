"""Shared helpers of the API tests."""

import warnings

with warnings.catch_warnings():
    # starlette's TestClient warns about httpx at import time; the project uses httpx on purpose
    warnings.simplefilter("ignore")
    from fastapi.testclient import TestClient as _TestClient

__all__ = ["TestClient"]


class TestClient(_TestClient):
    """Starlette's client, with ``Host: localhost`` (the API only accepts local hosts)."""

    __test__ = False

    def __init__(self, app, base_url: str = "http://localhost", **kw):
        super().__init__(app, base_url=base_url, **kw)
