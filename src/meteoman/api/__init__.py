"""HTTP API (PLAN T26). ``api`` may import every other package; nothing imports ``api``."""

from meteoman.api.app import create_app

__all__ = ["create_app"]
