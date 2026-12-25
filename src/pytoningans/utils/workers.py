"""Shared detached QThread lifecycle tracking."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtCore import QThread

_ACTIVE_WORKERS: set[QThread] = set()


def track_worker(worker: QThread) -> None:
    """Keeps a detached QThread alive until `finished`, then schedules `deleteLater`."""
    _ACTIVE_WORKERS.add(worker)

    def _release() -> None:
        _ACTIVE_WORKERS.discard(worker)
        worker.deleteLater()

    worker.finished.connect(_release)
