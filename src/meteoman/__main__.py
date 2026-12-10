"""``python -m meteoman serve`` (web tool) and ``python -m meteoman openapi``."""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
import sys
import tempfile
from pathlib import Path

from meteoman.core.errors import MeteoManError

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "schemas" / "openapi.json"


def render_openapi(schema: dict) -> str:
    """The committed form of the OpenAPI document (stable key order, trailing newline)."""
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def allowed_hosts_for(host: str) -> list[str]:
    """Extra ``Host`` values the server accepts when bound to ``host``.

    ``localhost``, ``127.0.0.1`` and ``[::1]`` are always allowed, so they add nothing. A
    wildcard address (``0.0.0.0``, ``::``) allows any ``Host`` and warns. Any other loopback
    address (``127.0.0.2``) or address or name is added as it is; an IPv6 address is bracketed,
    the way a ``Host`` header and an ``Origin`` write it.
    """
    if host == "localhost":
        return []
    try:
        addr = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return [host]
    if addr.is_unspecified:
        logging.getLogger("meteoman").warning(
            "serving on %s: the Host header is not checked, so DNS rebinding is not blocked; "
            "bind to 127.0.0.1 or a named host instead",
            host,
        )
        return ["*"]
    if addr in (ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1")):
        return []
    return [f"[{addr}]" if addr.version == 6 else str(addr)]


def _serve(host: str, port: int) -> int:
    import uvicorn

    from meteoman.api import create_app
    from meteoman.core.config import Settings

    try:
        settings = Settings.from_env()
        settings.ensure_dirs()
        app = create_app(settings, allowed_hosts=allowed_hosts_for(host))
    except MeteoManError as exc:
        print(f"meteoman: {exc}", file=sys.stderr)
        return 2
    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


def _openapi(out: Path) -> int:
    from meteoman.api import create_app
    from meteoman.core.config import Settings

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        settings = Settings(data_dir=root, cache_dir=root / "cache", jobs_dir=root / "jobs")
        out.write_text(render_openapi(create_app(settings).openapi()), encoding="utf-8")
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="meteoman")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the web tool")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    gen = sub.add_parser("openapi", help="write schemas/openapi.json")
    gen.add_argument("--out", type=Path, default=OPENAPI_PATH)
    args = parser.parse_args(argv)
    if args.command == "serve":
        return _serve(args.host, args.port)
    return _openapi(args.out)


if __name__ == "__main__":
    sys.exit(main())
