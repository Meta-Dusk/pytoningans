"""Background QThread workers for non-blocking update checks and downloads."""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QThread, Signal

from ...core.updater import check_for_updates, download_installer_asset

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtCore import QObject
    from ...core.updater import ReleaseAssetInfo


class UpdateCheckWorker(QThread):
    """Checks GitHub Releases for the latest stable version off the UI thread."""

    check_completed = Signal(object)

    def __init__(
        self,
        *,
        current_version: Optional[str] = None,
        prefer_console: Optional[bool] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._current_version = current_version
        self._prefer_console = prefer_console

    def run(self) -> None:
        result = check_for_updates(
            current_version=self._current_version,
            prefer_console=self._prefer_console,
        )
        self.check_completed.emit(result)


class UpdateDownloadWorker(QThread):
    """Downloads and verifies a Windows installer asset off the UI thread."""

    progress_changed = Signal(int, int)
    download_completed = Signal(object)

    def __init__(
        self,
        asset: ReleaseAssetInfo,
        dest_dir: Path,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._asset = asset
        self._dest_dir = dest_dir
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """Signals the active download loop to abort and clean up."""
        self._cancel_event.set()

    def run(self) -> None:
        result = download_installer_asset(
            self._asset,
            self._dest_dir,
            on_progress=self.progress_changed.emit,
            cancel_event=self._cancel_event,
        )
        self.download_completed.emit(result)
