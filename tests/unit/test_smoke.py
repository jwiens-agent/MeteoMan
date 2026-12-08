import importlib

import pytest

import meteoman

RUNTIME_MODULES = [
    "fastapi",
    "starlette",
    "pydantic",
    "uvicorn",
    "multipart",
    "httpx",
    "numpy",
    "pandas",
    "pvlib",
    "cdsapi",
    "timezonefinder",
    "psychrolib",
]


def test_version():
    assert meteoman.__version__ == "0.1.0"


@pytest.mark.parametrize("name", RUNTIME_MODULES)
def test_dependency_imports(name):
    assert importlib.import_module(name) is not None
