"""Themed in-app update dialog supporting GitHub release notes and downloads."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.settings import SettingsManager
from ...core.updater import (
    RELEASES_PAGE_URL,
    UpdateCheckResult,
    UpdateCheckStatus,
    UpdateDownloadResult,
    launch_installer,
)
from ...utils import (
    formatted_size,
    get_app_version,
    get_updates_cache_directory,
    is_compiled,
    track_worker,
)
from ..mod_editor.components import CustomSizeGrip
from ..theme import (
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    get_active_palette,
    get_main_icon,
    get_themed_pixmap,
)
from ..title_bar import CustomTitleBar
from .workers import UpdateCheckWorker, UpdateDownloadWorker

if TYPE_CHECKING:
    from PySide6.QtGui import QCloseEvent, QResizeEvent
    from pathlib import Path


class AppUpdateDialog(QDialog):
    """Shows update status, release notes, and downloads the Inno Setup installer."""

    version_skipped = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("App Updates")
        self.setWindowIcon(get_main_icon())
        self._alive: bool = True
        self._force_close: bool = False
        self._current_result: Optional[UpdateCheckResult] = None
        self._check_worker: Optional[UpdateCheckWorker] = None
        self._download_worker: Optional[UpdateDownloadWorker] = None
        self._setup_ui()
        self._set_idle_state()

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(460, 400)
        self.resize(560, 490)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, "App Updates", can_minimize=False, can_maximize=False
        )
        main_layout.addWidget(self.title_bar)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Status card
        p = get_active_palette()
        self.status_card = QFrame()
        self.status_card.setObjectName("ActionRow")
        card_layout = QHBoxLayout(self.status_card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(10)

        self.status_icon_lbl = QLabel()
        self.status_icon_lbl.setFixedSize(26, 26)
        self.status_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_icon_lbl.setStyleSheet("background: transparent; border: none;")
        card_layout.addWidget(self.status_icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.status_title_lbl = QLabel("App Updates")
        self.status_title_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {p.text_base};"
            " background: transparent; border: none;"
        )
        self.status_detail_lbl = QLabel("")
        self.status_detail_lbl.setObjectName("HelperText")
        self.status_detail_lbl.setWordWrap(True)
        self.status_detail_lbl.setStyleSheet("background: transparent; border: none;")
        self.status_detail_pills = PillGroupWidget(
            self.status_card, h_spacing=5, v_spacing=3
        )
        text_col.addWidget(self.status_title_lbl)
        text_col.addWidget(self.status_detail_lbl)
        text_col.addWidget(self.status_detail_pills)
        card_layout.addLayout(text_col, stretch=1)
        layout.addWidget(self.status_card)

        # Source checkout banner (hidden in compiled builds)
        self.source_banner = QFrame()
        self.source_banner.setObjectName("SecurityWarning")
        src_layout = QHBoxLayout(self.source_banner)
        src_layout.setContentsMargins(10, 6, 10, 6)
        src_layout.setSpacing(6)
        src_lbl = QLabel(
            "Running from a source checkout (uv run). Downloading the installer "
            "will install the packaged release separately rather than updating "
            "this source folder."
        )
        src_lbl.setObjectName("StatusTitle")
        src_lbl.setWordWrap(True)
        src_layout.addWidget(src_lbl)
        self.source_banner.setVisible(not is_compiled())
        layout.addWidget(self.source_banner)

        # Release notes section
        notes_hdr = QLabel("Release Notes:")
        notes_hdr.setObjectName("SectionHeader")
        layout.addWidget(notes_hdr)

        self.notes_browser = QTextBrowser()
        self.notes_browser.setReadOnly(True)
        self.notes_browser.setOpenExternalLinks(True)
        self.notes_browser.setPlaceholderText(
            "Release notes will appear here after checking GitHub Releases."
        )
        self._apply_release_notes_stylesheet()
        layout.addWidget(self.notes_browser, stretch=1)

        # Progress bar section (visible only during download)
        self.progress_widget = QWidget()
        prog_layout = QVBoxLayout(self.progress_widget)
        prog_layout.setContentsMargins(0, 0, 0, 0)
        prog_layout.setSpacing(4)
        self.progress_lbl = QLabel("Preparing download...")
        self.progress_lbl.setObjectName("HelperText")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        prog_layout.addWidget(self.progress_lbl)
        prog_layout.addWidget(self.progress_bar)
        self.progress_widget.setVisible(False)
        layout.addWidget(self.progress_widget)

        # Buttons arranged in two clean rows to prevent clipping at compact widths
        links_row = QHBoxLayout()
        links_row.setSpacing(8)

        self.recheck_btn = QPushButton("Check Again")
        apply_button_icon(self.recheck_btn, UiIcon.REFRESH, size=13)
        self.recheck_btn.clicked.connect(self.start_check)
        links_row.addWidget(self.recheck_btn)

        self.github_btn = QPushButton("Open on GitHub")
        apply_button_icon(self.github_btn, UiIcon.EXTERNAL_LINK, size=13)
        self.github_btn.clicked.connect(self._open_release_page)
        links_row.addWidget(self.github_btn)

        links_row.addStretch()

        self.skip_btn = QPushButton("Skip Version")
        self.skip_btn.setToolTip("Hide startup notifications for this release version")
        self.skip_btn.clicked.connect(self._on_skip_version)
        self.skip_btn.setVisible(False)
        links_row.addWidget(self.skip_btn)
        layout.addLayout(links_row)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        actions_row.addStretch()

        self.install_btn = QPushButton("Download and Install")
        self.install_btn.setObjectName("PrimaryBtn")
        apply_button_icon(self.install_btn, UiIcon.DOWNLOAD, size=13)
        self.install_btn.clicked.connect(self._on_install_or_cancel)
        self.install_btn.setEnabled(False)
        actions_row.addWidget(self.install_btn)

        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.close)
        actions_row.addWidget(self.close_btn)
        layout.addLayout(actions_row)

        main_layout.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        min_w: int = max(580, self.minimumSizeHint().width())
        self.setMinimumSize(min_w, 420)
        self.resize(max(640, min_w), 520)
        self._reposition_grip()

    def _apply_release_notes_stylesheet(self) -> None:
        p = get_active_palette()
        doc = self.notes_browser.document()
        doc.setDocumentMargin(10)
        doc.setDefaultStyleSheet(
            f"""
            h1 {{
                font-size: 16px;
                font-weight: bold;
                margin-top: 14px;
                margin-bottom: 6px;
            }}
            h2 {{
                font-size: 14px;
                font-weight: bold;
                margin-top: 12px;
                margin-bottom: 5px;
            }}
            h3, h4 {{
                font-size: 13px;
                font-weight: bold;
                margin-top: 10px;
                margin-bottom: 4px;
            }}
            p {{
                margin-top: 4px;
                margin-bottom: 8px;
            }}
            ul, ol {{
                margin-top: 4px;
                margin-bottom: 8px;
                margin-left: 16px;
            }}
            li {{
                margin-top: 2px;
                margin-bottom: 3px;
            }}
            code {{
                background-color: {p.input_bg};
                padding: 1px 4px;
            }}
            table {{
                border-collapse: collapse;
                margin-top: 8px;
                margin-bottom: 10px;
            }}
            th, td {{
                border: 1px solid {p.input_border};
                padding: 4px 8px;
            }}
            a {{
                color: {p.accent};
            }}
            """
        )

    def _reposition_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _set_idle_state(self) -> None:
        cur_ver: str = get_app_version()
        self.status_icon_lbl.setPixmap(get_themed_pixmap(UiIcon.UPDATE, size=22))
        self.status_title_lbl.setText(f"PyToNingans v{cur_ver}")
        self.status_detail_lbl.setText(
            "Click Check Again to check GitHub for stable releases."
        )

    def prepare_for_show(
        self,
        result: Optional[UpdateCheckResult] = None,
        *,
        auto_check: bool = False,
    ) -> None:
        """Applies a cached check result or triggers a fresh check when shown."""
        if result is not None:
            self.apply_check_result(result)
            return
        if auto_check and self._check_worker is None and self._download_worker is None:
            self.start_check()

    def start_check(self) -> None:
        """Starts an asynchronous check against the latest stable GitHub release."""
        if self._check_worker is not None or self._download_worker is not None:
            return
        self.status_icon_lbl.setPixmap(get_themed_pixmap(UiIcon.REFRESH, size=22))
        self.status_title_lbl.setText("Checking for updates...")
        self.status_detail_lbl.setText("Contacting GitHub Releases (stable only)...")
        self.recheck_btn.setEnabled(False)
        self.install_btn.setEnabled(False)
        self.skip_btn.setVisible(False)

        worker = UpdateCheckWorker(current_version=get_app_version())
        self._check_worker = worker
        worker.check_completed.connect(self._on_check_completed)
        worker.finished.connect(self._on_check_finished)
        track_worker(worker)
        worker.start()

    def _on_check_finished(self) -> None:
        self._check_worker = None
        if self._alive and isValid(self):
            self.recheck_btn.setEnabled(self._download_worker is None)

    def _on_check_completed(self, result: object) -> None:
        if not self._alive or not isValid(self):
            return
        if isinstance(result, UpdateCheckResult):
            self.apply_check_result(result)

    def apply_check_result(self, result: UpdateCheckResult) -> None:
        """Updates dialog status, release notes, and action buttons for `result`."""
        self._current_result = result
        status: UpdateCheckStatus = result.status

        if status == UpdateCheckStatus.UPDATE_AVAILABLE:
            self.status_icon_lbl.setPixmap(
                get_themed_pixmap(UiIcon.UPDATE, size=22, color="#60a5fa")
            )
            self.status_title_lbl.setText(
                f"Update Available: v{result.latest_version}"
            )
            detail_pills: list[tuple[str, PillTone]] = [
                (f"Current: v{result.current_version}", PillTone.NEUTRAL)
            ]
            if result.published_at:
                detail_pills.append(
                    (f"Published: {result.published_at[:10]}", PillTone.MUTED)
                )
            if result.installer_asset is not None:
                size_txt: str = formatted_size(result.installer_asset.size_bytes)
                detail_pills.append(
                    (f"{result.installer_asset.name} ({size_txt})", PillTone.INFO)
                )
            else:
                detail_pills.append(
                    ("No matching installer asset", PillTone.WARNING)
                )
            self.status_detail_lbl.hide()
            self.status_detail_pills.set_pills(detail_pills)
            self.install_btn.setEnabled(result.installer_asset is not None)
            self.skip_btn.setVisible(True)
        elif status == UpdateCheckStatus.UP_TO_DATE:
            self.status_detail_pills.clear()
            self.status_detail_lbl.show()
            self.status_icon_lbl.setPixmap(
                get_themed_pixmap(UiIcon.CHECK, size=22, color="#4ade80")
            )
            self.status_title_lbl.setText(
                f"You are up to date (v{result.current_version})"
            )
            self.status_detail_lbl.setText(
                f"Latest stable release on GitHub: v{result.latest_version}"
            )
            self.install_btn.setEnabled(False)
            self.skip_btn.setVisible(False)
        else:
            self.status_detail_pills.clear()
            self.status_detail_lbl.show()
            self.status_icon_lbl.setPixmap(
                get_themed_pixmap(UiIcon.WARNING, size=22, color="#fbbf24")
            )
            headline: str = (
                "No Stable Release Found"
                if status == UpdateCheckStatus.NO_RELEASE
                else "Update Check Failed"
            )
            self.status_title_lbl.setText(headline)
            self.status_detail_lbl.setText(result.message)
            self.install_btn.setEnabled(False)
            self.skip_btn.setVisible(False)

        self._apply_release_notes_stylesheet()
        if result.release_notes:
            self.notes_browser.setMarkdown(result.release_notes)
        else:
            self.notes_browser.setPlainText(
                "No release notes provided for this release."
            )

    def _on_install_or_cancel(self) -> None:
        if self._download_worker is not None:
            self._download_worker.cancel()
            self.progress_lbl.setText("Cancelling download...")
            self.install_btn.setEnabled(False)
            return

        if (
            self._current_result is None or
            self._current_result.installer_asset is None
        ):
            return

        asset = self._current_result.installer_asset
        dest_dir: Path = get_updates_cache_directory()
        self.progress_bar.setRange(0, 100 if asset.size_bytes > 0 else 0)
        self.progress_bar.setValue(0)
        self.progress_lbl.setText(f"Downloading {asset.name}...")
        self.progress_widget.setVisible(True)
        self.recheck_btn.setEnabled(False)
        self.skip_btn.setEnabled(False)
        self.install_btn.setText("Cancel")
        apply_button_icon(self.install_btn, UiIcon.CROSS, size=13)

        worker = UpdateDownloadWorker(asset, dest_dir)
        self._download_worker = worker
        worker.progress_changed.connect(self._on_download_progress)
        worker.download_completed.connect(self._on_download_completed)
        worker.finished.connect(self._on_download_finished)
        track_worker(worker)
        worker.start()

    def _on_download_progress(self, downloaded: int, total: int) -> None:
        if not self._alive or not isValid(self):
            return
        if total > 0:
            pct: int = min(100, int((downloaded / total) * 100))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.progress_lbl.setText(
                f"Downloading... {formatted_size(downloaded)} / {formatted_size(total)}"
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_lbl.setText(
                f"Downloading... {formatted_size(downloaded)}"
            )

    def _on_download_finished(self) -> None:
        self._download_worker = None
        if not self._alive or not isValid(self):
            return
        self.recheck_btn.setEnabled(True)
        self.skip_btn.setEnabled(True)
        self.install_btn.setText("Download and Install")
        apply_button_icon(self.install_btn, UiIcon.DOWNLOAD, size=13)
        has_asset: bool = (
            self._current_result is not None and
            self._current_result.status == UpdateCheckStatus.UPDATE_AVAILABLE and
            self._current_result.installer_asset is not None
        )
        self.install_btn.setEnabled(has_asset)

    def _on_download_completed(self, result: object) -> None:
        if not self._alive or not isValid(self):
            return
        if not isinstance(result, UpdateDownloadResult):
            return
        if not result.success or result.installer_path is None:
            self.progress_widget.setVisible(False)
            if "cancelled" not in result.message.lower():
                QMessageBox.warning(self, "Download Failed", result.message)
            return

        installer_path: Path = result.installer_path
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.progress_lbl.setText(f"Ready: {installer_path.name}")

        if not is_compiled():
            reply = QMessageBox.question(
                self,
                "Installer Downloaded",
                f"Saved installer to:\n{installer_path}\n\n"
                "Launch the Inno Setup wizard now? (Your source session will stay open.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                ok, msg = launch_installer(installer_path)
                if not ok:
                    QMessageBox.warning(self, "Launch Failed", msg)
            else:
                QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(installer_path.parent))
                )
            return

        ok, msg = launch_installer(installer_path)
        if not ok:
            QMessageBox.warning(self, "Launch Failed", msg)
            return
        from ...utils import request_application_quit

        QTimer.singleShot(250, request_application_quit)

    def _on_skip_version(self) -> None:
        if self._current_result is None or not self._current_result.latest_version:
            return
        skipped_ver: str = self._current_result.latest_version
        SettingsManager.get().update_settings(skipped_update_version=skipped_ver)
        self.version_skipped.emit(skipped_ver)
        self.close()

    def _open_release_page(self) -> None:
        url: str = (
            self._current_result.release_url
            if self._current_result is not None and self._current_result.release_url
            else RELEASES_PAGE_URL
        )
        QDesktopServices.openUrl(QUrl(url))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._reposition_grip()

    def force_close(self) -> None:
        """Cancels active download if any and destroys the cached dialog."""
        self._force_close = True
        if self._download_worker is not None:
            self._download_worker.cancel()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_close:
            if self._download_worker is not None:
                self._download_worker.cancel()
            self.hide()
            event.ignore()
            return
        self._alive = False
        super().closeEvent(event)
