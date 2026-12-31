"""Shared detached QThread lifecycle tracking and generic async task runner."""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Qt, QThread, Signal
from shiboken6 import isValid

type TaskCallable = Callable[[], Any]
type SuccessCallback = Callable[[Any], None]
type ErrorCallback = Callable[[Exception], None]
type FinishedCallback = Callable[[], None]

_ACTIVE_WORKERS: set[QThread] = set()


def track_worker(worker: QThread) -> None:
    """Keeps a detached QThread alive until `finished`, then schedules `deleteLater`."""
    _ACTIVE_WORKERS.add(worker)

    def _release() -> None:
        _ACTIVE_WORKERS.discard(worker)
        worker.deleteLater()

    worker.finished.connect(_release)


class AsyncTaskWorker(QThread):
    """
    Generic one-shot QThread worker for running blocking callables off the UI thread.
    """

    succeeded = Signal(object)
    failed = Signal(object)

    def __init__(self, fn: TaskCallable, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._fn: TaskCallable = fn

    def run(self) -> None:
        try:
            result: Any = self._fn()
        except Exception as exc:
            self.failed.emit(exc)
            return
        self.succeeded.emit(result)


def run_async_task(
    fn: TaskCallable,
    *,
    on_success: Optional[SuccessCallback] = None,
    on_error: Optional[ErrorCallback] = None,
    on_finished: Optional[FinishedCallback] = None,
    guard: Optional[object] = None,
) -> AsyncTaskWorker:
    """
    Runs `fn` on a tracked background QThread and dispatches callbacks on the UI thread.
    """
    worker = AsyncTaskWorker(fn, parent=None)
    track_worker(worker)

    def _guard_alive() -> bool:
        if guard is None:
            return True
        if isinstance(guard, QObject):
            return bool(isValid(guard) and getattr(guard, "_alive", True))
        return bool(getattr(guard, "_alive", True))

    if on_success is not None:
        def _handle_success(result: Any) -> None:
            if _guard_alive():
                on_success(result)

        worker.succeeded.connect(_handle_success, Qt.ConnectionType.QueuedConnection)

    if on_error is not None:
        def _handle_error(exc: object) -> None:
            if _guard_alive():
                error: Exception = (
                    exc if isinstance(exc, Exception) else RuntimeError(str(exc))
                )
                on_error(error)

        worker.failed.connect(_handle_error, Qt.ConnectionType.QueuedConnection)

    if on_finished is not None:
        def _handle_finished() -> None:
            if _guard_alive():
                on_finished()

        worker.finished.connect(_handle_finished, Qt.ConnectionType.QueuedConnection)

    worker.start()
    return worker


def run_fire_and_forget(fn: TaskCallable) -> AsyncTaskWorker:
    """Runs a non-critical background task without UI callbacks."""
    return run_async_task(fn)


def wait_for_active_workers(timeout_ms: int = 2000) -> bool:
    """Waits up to `timeout_ms` total for all tracked QThread workers to finish."""
    deadline: float = time.monotonic() + max(0, int(timeout_ms)) / 1000.0
    all_done: bool = True
    for worker in list(_ACTIVE_WORKERS):
        if not isValid(worker) or not worker.isRunning():
            continue
        remaining_ms: int = max(0, int((deadline - time.monotonic()) * 1000.0))
        if not worker.wait(remaining_ms):
            all_done = False
    return all_done
