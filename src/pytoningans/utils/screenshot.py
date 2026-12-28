"""Clean window screenshot capture helper with configurable save modes."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from .paths import get_screenshots_directory

if TYPE_CHECKING:
    from PySide6.QtGui import QClipboard, QPixmap
    from PySide6.QtWidgets import QWidget

_VERSION_SUFFIX_RE: re.Pattern[str] = re.compile(r"\s*v?\d+\.\d+(?:\.\d+)*\s*$")
_MODE_SAVE_FILE: str = "save_file"
_MODE_SAVE_AND_COPY: str = "save_and_copy"
_MODE_COPY_ONLY: str = "copy_only"
_MODE_ASK_SAVE_AS: str = "ask_save_as"


@dataclass(frozen=True, slots=True, kw_only=True)
class ScreenshotResult:
    """Outcome of capturing a window screenshot."""

    success: bool
    message: str
    saved_path: Optional[Path] = None
    copied_to_clipboard: bool = False
    cancelled: bool = False


def _slugify_window_title(title: str) -> str:
    cleaned: str = _VERSION_SUFFIX_RE.sub("", (title or "").strip()).lower()
    slug: str = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return slug[:48] if slug else "window"


def capture_window_screenshot(
    window: QWidget,
    *,
    mode: str = _MODE_SAVE_FILE,
    hide_widgets: Sequence[QWidget] = (),
    save_dir: Optional[Path] = None,
    title_hint: str = "",
) -> ScreenshotResult:
    """
    Captures a clean screenshot of `window`, temporarily hiding `hide_widgets`
    (such as the title-bar camera button) so they never appear in the image.
    """
    previously_visible: list[QWidget] = [w for w in hide_widgets if w.isVisible()]
    try:
        for w in previously_visible:
            w.hide()
        window.repaint()
        pixmap: QPixmap = window.grab()
    finally:
        for w in previously_visible:
            w.show()

    if pixmap.isNull():
        return ScreenshotResult(
            success=False,
            message="Failed to capture window image.",
        )

    slug: str = _slugify_window_title(title_hint or window.windowTitle())
    timestamp: str = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename: str = f"{slug}_{timestamp}.png"

    if mode == _MODE_COPY_ONLY:
        clipboard: Optional[QClipboard] = QGuiApplication.clipboard()
        if clipboard is None:
            return ScreenshotResult(
                success=False,
                message="Clipboard is unavailable.",
            )
        clipboard.setPixmap(pixmap)
        print(f"[Screenshot] Copied '{slug}' to clipboard.")
        return ScreenshotResult(
            success=True,
            message="Copied screenshot to clipboard!",
            copied_to_clipboard=True,
        )

    target_dir: Path = save_dir if save_dir is not None else get_screenshots_directory()
    target_path: Path = target_dir / filename

    if mode == _MODE_ASK_SAVE_AS:
        chosen, _ = QFileDialog.getSaveFileName(
            window,
            "Save Window Screenshot",
            dir=str(target_path),
            filter="PNG Images (*.png)",
        )
        if not chosen:
            return ScreenshotResult(
                success=False,
                message="Screenshot cancelled.",
                cancelled=True,
            )
        target_path = Path(chosen)
        if target_path.suffix.lower() != ".png":
            target_path = target_path.with_suffix(".png")

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        saved: bool = pixmap.save(str(target_path), "PNG")
    except Exception as exc:
        return ScreenshotResult(
            success=False,
            message=f"Failed to save screenshot: {exc}",
        )

    if not saved:
        return ScreenshotResult(
            success=False,
            message=f"Failed to write screenshot to '{target_path.name}'.",
        )

    copied: bool = False
    if mode == _MODE_SAVE_AND_COPY:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setPixmap(pixmap)
            copied = True

    print(f"[Screenshot] Saved '{target_path}'.")
    msg: str = (
        f"Saved {target_path.name} and copied to clipboard!"
        if copied
        else f"Saved {target_path.name}"
    )
    return ScreenshotResult(
        success=True,
        message=msg,
        saved_path=target_path,
        copied_to_clipboard=copied,
    )
