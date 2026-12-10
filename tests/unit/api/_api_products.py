"""Stand-in product functions for the API tests (module level, so ``spawn`` can import them).

They raise the product layer's own exception classes with the messages the real products use,
so the tests check how the API reports a job that ends in a ``RequestError``.
"""

from meteoman.products.common import RequestError
from meteoman.products.tmy import RequestRejected

SPARSE = "no eligible hours: no design day can be built from these data"
ENTHALPY = (
    "no DDY can be built from these data: humidity ratio 0.0412 is outside [0, 0.03]; "
    "the enthalpy design day cannot be encoded"
)
FEW_YEARS = (
    "A typical year needs at least 3 years of data; the range 2020-2021 has 2. "
    "Choose a longer range."
)


def sparse_month(ctx):
    raise RequestError(SPARSE)


def enthalpy_range(ctx):
    raise RequestError(ENTHALPY)


def too_few_years(ctx):
    raise RequestRejected(FEW_YEARS)


def wrapped_diagnostic(ctx):
    raise RuntimeError(
        "step failed\nTraceback (most recent call last):\n"
        '  File "/srv/meteoman/secret_module.py", line 3, in f\n    boom()\nValueError: inner'
    )


def unexpected(ctx):
    raise KeyError("internal_column_name")
