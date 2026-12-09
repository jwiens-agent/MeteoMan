"""Job store, runner and retention (PLAN §8 T25).

Product functions are plain module-level callables ``fn(ctx: JobContext) -> warnings | None``.
"""

from meteoman.jobs.retention import purge_expired
from meteoman.jobs.runner import JobContext, JobRunner, ProductFn
from meteoman.jobs.store import Job, JobState, JobStore

__all__ = [
    "Job",
    "JobContext",
    "JobRunner",
    "JobState",
    "JobStore",
    "ProductFn",
    "purge_expired",
]
