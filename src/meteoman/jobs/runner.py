"""Process-pool job runner.

* Jobs run in a ``ProcessPoolExecutor`` using the ``spawn`` start method (identical on
  Windows, macOS and Linux), so product functions must be module-level (picklable).
* Workers report progress through a ``multiprocessing`` queue; one listener thread in the
  parent writes it to the :class:`JobStore`.
* A product function raising, or a worker process dying, marks the job ``failed`` with a short
  message. The traceback is logged server-side only.
* The public ``error`` of a failed job is the exception message passed through
  :func:`public_error`: a message that carries a stack dump is replaced by a short summary
  (tracebacks are only ever logged).
* A dead worker breaks the whole pool (and may die holding the queue's lock), so a crash
  replaces the pool *and* its queue; jobs that were pending in the broken pool fail too.
"""

from __future__ import annotations

import logging
import multiprocessing
import queue
import re
import threading
import traceback
from collections.abc import Callable, Mapping
from concurrent.futures import BrokenExecutor, CancelledError, Future, ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from meteoman.core.config import Settings
from meteoman.jobs.retention import INTERVAL_SECONDS, RetentionThread
from meteoman.jobs.store import Job, JobState, JobStore

log = logging.getLogger(__name__)

_CTX = multiprocessing.get_context("spawn")
CRASH_MESSAGE = "worker process terminated unexpectedly"
DISPATCH_MESSAGE = "could not prepare job directory"
STOPPED_MESSAGE = "the server stopped before the job could start"
PUBLIC_ERROR_MAX_CHARS = 500
_STACK_DUMP = re.compile(r'Traceback \(most recent call last\)|^\s*File "[^"\n]*", line \d+', re.M)


def public_error(message: str | None, exc_type: str = "Error") -> str:
    """The text a client may see in ``JobStatus.error`` (error policy of PLAN T26).

    Product code raises messages meant for the user (``RequestError``); they pass through
    trimmed and capped at :data:`PUBLIC_ERROR_MAX_CHARS`. A message that carries a stack dump
    (a wrapped diagnostic) is replaced by ``"<ExcType>: internal error (details are in the
    server log)"``. Raw diagnostics and tracebacks stay in the server log.
    """
    text = (message or "").strip()
    if not text:
        return exc_type or "job failed"
    if _STACK_DUMP.search(text):
        return f"{exc_type or 'Error'}: internal error (details are in the server log)"
    return text[:PUBLIC_ERROR_MAX_CHARS]


@dataclass
class JobContext:
    """What a product function receives (in the worker process)."""

    job_id: str
    request: dict[str, Any]
    job_dir: Path
    _queue: Any

    def progress(self, stage: str, fraction: float) -> None:
        """Report ``stage`` and overall progress in [0, 1]."""
        self._queue.put(("progress", self.job_id, stage, float(fraction)))


# ``fn(ctx)`` returns an optional list of warnings ``[{"code": ..., "message": ...}]``.
ProductFn = Callable[[JobContext], "list[dict[str, Any]] | None"]

_worker_queue: Any = None


def _init_worker(q: Any) -> None:
    global _worker_queue
    _worker_queue = q


def _run_job(
    fn: ProductFn, job_id: str, request: dict[str, Any], job_dir: str, jobs_dir: str
) -> tuple[Any, ...]:
    """Runs in the worker. Never raises.

    Commits ``running`` to the store *before* the product starts, so a terminal write always
    follows a durable ``running`` row. Returns ("ok", warnings), ("error", msg, tb) or
    ("skipped",) when the job is no longer queued (nothing was run).
    """
    try:
        if not JobStore(Path(jobs_dir)).mark_running(job_id):
            return ("skipped",)
    except Exception as exc:
        return ("error", "could not start job", f"{exc!r}\n{traceback.format_exc()}")
    try:
        warnings = fn(JobContext(job_id, request, Path(job_dir), _worker_queue))
        return ("ok", list(warnings or []))
    except Exception as exc:
        return ("error", public_error(str(exc), type(exc).__name__), traceback.format_exc())


class _Generation:
    """One pool plus its progress queue and the listener thread draining that queue."""

    def __init__(self, max_workers: int, store: JobStore) -> None:
        self._store = store
        self._stop = threading.Event()
        self.closed = threading.Event()  # set once close() has finished
        self.dispatched = False  # set once work was handed to the pool
        self._queue = _CTX.Queue()
        self.pool = ProcessPoolExecutor(
            max_workers=max_workers,
            mp_context=_CTX,
            initializer=_init_worker,
            initargs=(self._queue,),
        )
        self._thread = threading.Thread(target=self._listen, name="meteoman-progress", daemon=True)
        self._thread.start()

    def _listen(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            except (EOFError, OSError, ValueError):
                return
            try:
                if msg[0] == "progress":
                    self._store.update_progress(msg[1], msg[2], msg[3])
            except Exception:
                log.exception("could not record progress message %r", msg)

    def close(self, wait: bool) -> None:
        try:
            self.pool.shutdown(wait=wait, cancel_futures=True)
            self._stop.set()
            self._thread.join(timeout=10)
            self._queue.cancel_join_thread()  # a dead worker may have left it unflushable
            self._queue.close()
        finally:
            self.closed.set()


class JobRunner:
    def __init__(
        self,
        store: JobStore,
        products: Mapping[str, ProductFn],
        max_workers: int = 1,
        retention_interval: float = INTERVAL_SECONDS,
    ) -> None:
        self.store = store
        self.products = dict(products)
        self.max_workers = max_workers
        self._retention_interval = retention_interval
        self._lock = threading.Lock()
        self._gen: _Generation | None = None
        self._detached: list[_Generation] = []  # unwound generations that may still run work
        self._retention: RetentionThread | None = None

    @classmethod
    def from_settings(cls, settings: Settings, products: Mapping[str, ProductFn]) -> JobRunner:
        settings.ensure_dirs()
        store = JobStore(settings.jobs_dir, settings.retention_days)
        return cls(store, products, settings.max_workers)

    # -- lifecycle ----------------------------------------------------------------------
    def start(self) -> None:
        """Recover from a previous process, start workers and retention, requeue leftovers.

        A start that fails halfway undoes itself. When work had already been handed to the pool
        by then, the undo waits (after releasing the lock) for that work to finish, and a
        ``start()`` called meanwhile waits for it too. So no product of an aborted start is
        still running when the next start marks leftover ``running`` jobs as interrupted.
        """
        while True:
            with self._lock:
                if self._gen is not None:
                    return
                waiting = [g for g in self._detached if not g.closed.is_set()]
                self._detached = waiting
                if not waiting:
                    leftovers = self._start_locked()
                    break
            for g in waiting:
                g.closed.wait()
        try:
            for job in leftovers:  # queued by a previous process: run them now
                self._dispatch(job.id)
        except BaseException:
            with self._lock:
                gen = self._unwind()
            if gen is not None:
                # wait for products that already began (the lock is released); a generation
                # with nothing dispatched is still closed, so its pool and thread do not leak
                gen.close(gen.dispatched)
            raise

    def _start_locked(self) -> list[Job]:
        """Caller holds the lock. Returns the queued jobs to replay."""
        interrupted = self.store.fail_interrupted()
        if interrupted:
            log.warning("marked %d interrupted job(s) as failed", interrupted)
        self._gen = _Generation(self.max_workers, self.store)
        try:
            self._retention = RetentionThread(self.store, self._retention_interval)
            self._retention.start()
            return self.store.list(JobState.QUEUED)
        except BaseException:
            gen = self._unwind()  # nothing was dispatched yet
            if gen is not None:
                gen.close(False)
            raise

    def _unwind(self) -> _Generation | None:
        """Detach the current generation and stop retention (caller holds the lock).

        Returns the detached generation. When work was dispatched to it, it is also kept in
        ``_detached`` so that the next ``start()`` waits for it; the caller then closes it
        with ``close(True)`` after releasing the lock.
        """
        gen, self._gen = self._gen, None
        retention, self._retention = self._retention, None
        if retention:
            retention.stop()
        if gen is not None and gen.dispatched:
            self._detached.append(gen)
        return gen

    def shutdown(self, wait: bool = True) -> None:
        with self._lock:
            gen, self._gen = self._gen, None
        if gen is None:
            return
        if self._retention:
            self._retention.stop()
        gen.close(wait)

    # -- submission ---------------------------------------------------------------------
    def submit(self, product: str, request: dict[str, Any]) -> str:
        """Store a queued job and hand it to the pool. Returns the job id."""
        if product not in self.products:
            raise KeyError(f"unknown product {product!r}")
        if self._gen is None:
            raise RuntimeError("JobRunner.start() has not been called")
        job = self.store.create(product, request)
        self._dispatch(job.id)
        return job.id

    def _dispatch(self, job_id: str) -> None:
        """Hand one queued job to the pool; any failure fails that job only."""
        try:
            self._dispatch_inner(job_id)
        except Exception:
            log.exception("job %s: could not be dispatched", job_id)
            try:
                self.store.mark_failed(job_id, DISPATCH_MESSAGE)
            except Exception:
                log.exception("job %s: could not record the dispatch failure", job_id)

    def _dispatch_inner(self, job_id: str) -> None:
        job = self.store.get(job_id)
        if job is None or job.state is not JobState.QUEUED:
            return
        fn = self.products.get(job.product)
        if fn is None:
            self.store.mark_failed(job_id, f"unknown product {job.product!r}")
            return
        job_dir = self.store.job_dir(job_id)
        job_dir.mkdir(exist_ok=True)
        args = (_run_job, fn, job_id, job.request, str(job_dir), str(self.store.jobs_dir))
        with self._lock:
            gen = self._gen
            if gen is None:
                # shutdown() ran between the insert and the handoff. Decision (T25 follow-up
                # b): fail the job, as shutdown does for the jobs it cancels, rather than
                # leave a queued row that only a later process would run.
                self.store.mark_failed(job_id, STOPPED_MESSAGE)
                return
            try:
                future = gen.pool.submit(*args)
            except BrokenExecutor:
                gen = self._replace(gen)
                future = gen.pool.submit(*args)
            gen.dispatched = True
        future.add_done_callback(lambda f, jid=job_id, g=gen: self._finished(jid, f, g))

    def _replace(self, broken: _Generation) -> _Generation:
        """Swap in a fresh pool + queue (caller holds the lock)."""
        new = _Generation(self.max_workers, self.store)
        self._gen = new
        threading.Thread(target=broken.close, args=(False,), daemon=True).start()
        return new

    # -- completion ---------------------------------------------------------------------
    def _finished(self, job_id: str, future: Future[Any], gen: _Generation) -> None:
        try:
            result = future.result()
        except BaseException as exc:  # worker died, or the future was cancelled
            if isinstance(exc, BrokenExecutor):
                log.error("job %s: worker process crashed: %r", job_id, exc)
                with self._lock:
                    if self._gen is gen:  # first failure of this pool replaces it
                        self._replace(gen)
                self.store.mark_failed(job_id, CRASH_MESSAGE)
            else:
                log.error("job %s: not completed: %r", job_id, exc)
                cancelled = isinstance(exc, CancelledError)
                self.store.mark_failed(job_id, STOPPED_MESSAGE if cancelled else type(exc).__name__)
            return
        if result[0] == "skipped":
            return
        if result[0] == "ok":
            self.store.mark_succeeded(job_id, result[1])
        else:
            _, message, tb = result
            log.error("job %s failed: %s\n%s", job_id, message, tb)
            self.store.mark_failed(job_id, message)
