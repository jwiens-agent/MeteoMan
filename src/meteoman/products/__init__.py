"""Product runners: AMY (T20), TMY (T22), DDY (T24), on the shared helpers of ``common``."""

from meteoman.products.amy import run_amy
from meteoman.products.common import ProductResult, RequestError

__all__ = ["ProductResult", "RequestError", "run_amy"]
