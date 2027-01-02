"""Built-in offline-first Help Guide and Documentation Viewer dialog."""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.discord_rpc import DiscordRPCManager
from ...core.docs_manager import (
    DOCS_SITE_URL,
    DocsDownloadResult,
    OfflineDocsStatus,
    delete_offline_docs,
    download_offline_docs,
    resolve_offline_docs_status,
)
from ...core.settings import SettingsManager
from ...utils import formatted_size, get_main_icon, track_worker
from ..mod_editor.components import CustomSizeGrip
from ..theme import UiIcon, apply_button_icon, get_active_palette
from ..title_bar import CustomTitleBar
from ..tutorial import TutorialManager
from .docs_catalog import (
    build_help_catalog,
    filter_help_topics,
    read_topic_markdown,
    resolve_relative_doc_topic,
)
from .markdown_render import render_markdown_to_html

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QCloseEvent, QHideEvent, QResizeEvent, QScreen, QShowEvent, QFont
    from pathlib import Path
    from .builtin_guides import HelpTopic
    from ..theme import ThemePalette


class DocsDownloadWorker(QThread):
    """Detached worker downloading and extracting the offline docs bundle."""

    progress_changed = Signal(int, int)
    download_finished = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        result = download_offline_docs(
            on_progress=lambda cur, total: self.progress_changed.emit(cur, total),
            cancel_event=self._cancel_event,
        )
        self.download_finished.emit(result)


class HelpDialog(QDialog):
    """Offline-first Help Guide and Documentation Viewer with optional download."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Help and Documentation")
        self.setWindowIcon(get_main_icon())
        self._force_close: bool = False
        self._status: OfflineDocsStatus = resolve_offline_docs_status()
        self._all_topics: list[HelpTopic] = []
        self._visible_topics: list[HelpTopic] = []
        self._content_cache: dict[str, str] = {}
        self._current_topic: Optional[HelpTopic] = None
        self._download_worker: Optional[DocsDownloadWorker] = None

        self._setup_ui()
        self._reload_catalog(preserve_topic_id="builtin:quickstart")
        self._center_window()
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self.refresh_theme)
        )

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(780, 520)
        self.resize(1040, 680)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, "Help and Documentation", can_minimize=True, can_maximize=True
        )
        main_layout.addWidget(self.title_bar)

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(14, 12, 14, 12)
        content_layout.setSpacing(10)

        # Top toolbar: search + Open Online Docs
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.search_input = QLineEdit(content)
        self.search_input.setPlaceholderText("Search help topics and offline docs...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        top_row.addWidget(self.search_input, stretch=1)

        self.open_online_btn = QPushButton("Open Online Docs", content)
        self.open_online_btn.setToolTip(
            "Open the current topic on GitHub Pages in your web browser"
        )
        apply_button_icon(self.open_online_btn, UiIcon.EXTERNAL_LINK, size=13)
        self.open_online_btn.clicked.connect(self._on_open_online_clicked)
        top_row.addWidget(self.open_online_btn)

        self.tours_btn = QPushButton("Interactive Tours")
        self.tours_btn.setToolTip(
            "Launch guided interactive tours for any PyToNingans window"
        )
        apply_button_icon(self.tours_btn, UiIcon.COMPASS, size=13)
        self.tours_btn.clicked.connect(self._show_tours_menu)
        top_row.addWidget(self.tours_btn)
        content_layout.addLayout(top_row)

        # Compact Offline Docs status strip
        status_frame = QFrame(content)
        status_frame.setObjectName("ActionRow")
        status_layout = QHBoxLayout(status_frame)
        status_layout.setContentsMargins(10, 6, 8, 6)
        status_layout.setSpacing(8)

        self.docs_status_lbl = QLabel("", status_frame)
        self.docs_status_lbl.setWordWrap(True)
        status_layout.addWidget(self.docs_status_lbl, stretch=1)

        self.download_progress = QProgressBar(status_frame)
        self.download_progress.setRange(0, 100)
        self.download_progress.setFixedWidth(130)
        self.download_progress.setFixedHeight(10)
        self.download_progress.setTextVisible(False)
        self.download_progress.hide()
        status_layout.addWidget(self.download_progress)

        self.cancel_download_btn = QPushButton("Cancel", status_frame)
        self.cancel_download_btn.setObjectName("RowBtn")
        self.cancel_download_btn.clicked.connect(self._on_cancel_download)
        self.cancel_download_btn.hide()
        status_layout.addWidget(self.cancel_download_btn)

        self.download_docs_btn = QPushButton("Download Offline Docs", status_frame)
        self.download_docs_btn.setObjectName("RowBtn")
        apply_button_icon(self.download_docs_btn, UiIcon.DOWNLOAD, size=12)
        self.download_docs_btn.clicked.connect(self._on_download_clicked)
        status_layout.addWidget(self.download_docs_btn)

        self.delete_docs_btn = QPushButton("Delete Offline Docs", status_frame)
        self.delete_docs_btn.setObjectName("DangerBtn")
        apply_button_icon(self.delete_docs_btn, UiIcon.TRASH, size=12)
        self.delete_docs_btn.clicked.connect(self._on_delete_clicked)
        status_layout.addWidget(self.delete_docs_btn)

        content_layout.addWidget(status_frame)

        # Main splitter: Left topic tree | Right rendered viewer
        self.splitter = QSplitter(Qt.Orientation.Horizontal, content)
        self.splitter.setObjectName("EditorSplitter")

        self.topic_tree = QTreeWidget(self.splitter)
        self.topic_tree.setHeaderHidden(True)
        self.topic_tree.setMinimumWidth(210)
        self.topic_tree.currentItemChanged.connect(self._on_tree_item_changed)

        viewer_panel = QWidget(self.splitter)
        viewer_layout = QVBoxLayout(viewer_panel)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(2, 0, 2, 0)
        header_row.setSpacing(8)
        self.topic_title_lbl = QLabel("Welcome and Quickstart", viewer_panel)
        self.topic_title_lbl.setObjectName("SectionHeader")
        header_row.addWidget(self.topic_title_lbl, stretch=1)

        self.topic_source_lbl = QLabel("Quick Help", viewer_panel)
        self.topic_source_lbl.setObjectName("HelperText")
        header_row.addWidget(self.topic_source_lbl)
        viewer_layout.addLayout(header_row)

        self.doc_browser = QTextBrowser(viewer_panel)
        self.doc_browser.setObjectName("HelpDocBrowser")
        self.doc_browser.setOpenExternalLinks(False)
        self.doc_browser.anchorClicked.connect(self._on_anchor_clicked)
        viewer_layout.addWidget(self.doc_browser, stretch=1)

        self.splitter.addWidget(self.topic_tree)
        self.splitter.addWidget(viewer_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([255, 745])
        self.splitter.setChildrenCollapsible(False)
        content_layout.addWidget(self.splitter, stretch=1)

        footer_row = QHBoxLayout()
        footer_hint = QLabel(
            f"Online docs: {DOCS_SITE_URL}",
            content,
        )
        footer_hint.setObjectName("HelperText")
        footer_row.addWidget(footer_hint, stretch=1)

        self.close_btn = QPushButton("Close", content)
        self.close_btn.clicked.connect(self.close)
        footer_row.addWidget(self.close_btn)
        content_layout.addLayout(footer_row)

        main_layout.addWidget(content, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def _center_window(self) -> None:
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom: QRect = self.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        self.move(geom.topLeft())

    def _update_status_strip(self) -> None:
        st = self._status
        size_text: str = formatted_size(st.total_bytes) if st.total_bytes > 0 else "0 B"
        if st.source == "user":
            self.docs_status_lbl.setText(
                f"Offline Docs Installed ({st.file_count} files, {size_text})"
            )
            self.download_docs_btn.setText("Update Offline Docs")
            self.download_docs_btn.setToolTip(
                "Download the latest stable documentation bundle from GitHub"
            )
            self.delete_docs_btn.setVisible(True)
            self.delete_docs_btn.setEnabled(self._download_worker is None)
        elif st.source == "workspace":
            self.docs_status_lbl.setText(
                f"Workspace Docs (Dev: {st.file_count} files, {size_text})"
            )
            self.download_docs_btn.setText("Download Offline Docs")
            self.download_docs_btn.setToolTip(
                "Download a copy into Documents/PyToNingans/docs"
            )
            self.delete_docs_btn.setVisible(False)
        elif st.source == "bundled":
            self.docs_status_lbl.setText(
                f"Bundled Offline Docs ({st.file_count} files, {size_text})"
            )
            self.download_docs_btn.setText("Update Offline Docs")
            self.delete_docs_btn.setVisible(False)
        else:
            self.docs_status_lbl.setText(
                "Offline Docs Not Installed (Quick Help Active)"
            )
            self.download_docs_btn.setText("Download Offline Docs")
            self.download_docs_btn.setToolTip(
                "Requires an internet/Wi-Fi connection to download docs from GitHub"
            )
            self.delete_docs_btn.setVisible(False)

        self.download_docs_btn.setEnabled(self._download_worker is None)

    def _reload_catalog(self, *, preserve_topic_id: Optional[str] = None) -> None:
        self._status = resolve_offline_docs_status()
        self._content_cache.clear()
        self._all_topics = build_help_catalog(self._status)
        self._update_status_strip()
        self._apply_filter(preserve_topic_id=preserve_topic_id)

    def _apply_filter(self, *, preserve_topic_id: Optional[str] = None) -> None:
        query: str = self.search_input.text()
        self._visible_topics = filter_help_topics(
            self._all_topics, query, content_cache=self._content_cache
        )
        target_id: Optional[str] = (
            preserve_topic_id if preserve_topic_id is not None
            else (
                self._current_topic.topic_id
                if self._current_topic is not None else None
            )
        )

        self.topic_tree.blockSignals(True)
        self.topic_tree.clear()

        groups: dict[str, QTreeWidgetItem] = {}
        item_to_select: Optional[QTreeWidgetItem] = None
        first_item: Optional[QTreeWidgetItem] = None

        for topic in self._visible_topics:
            group_item = groups.get(topic.category)
            if group_item is None:
                group_item = QTreeWidgetItem([topic.category])
                font: QFont = group_item.font(0)
                font.setBold(True)
                group_item.setFont(0, font)
                group_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.topic_tree.addTopLevelItem(group_item)
                groups[topic.category] = group_item

            leaf = QTreeWidgetItem([topic.title])
            leaf.setData(0, Qt.ItemDataRole.UserRole, topic.topic_id)
            group_item.addChild(leaf)
            if first_item is None:
                first_item = leaf
            if target_id and topic.topic_id == target_id:
                item_to_select = leaf

        for category, group_item in groups.items():
            group_item.setExpanded(bool(query.strip()) or category == "Quick Help")

        self.topic_tree.blockSignals(False)

        chosen: Optional[QTreeWidgetItem] = item_to_select or first_item
        if chosen is not None:
            self.topic_tree.setCurrentItem(chosen)
            parent_item: Optional[QTreeWidgetItem] = chosen.parent()
            if parent_item is not None:
                parent_item.setExpanded(True)
        else:
            self._current_topic = None
            self.topic_title_lbl.setText("No matching topics")
            self.topic_source_lbl.setText("")
            pal: ThemePalette = get_active_palette()
            self.doc_browser.setHtml(
                render_markdown_to_html(
                    "No help topics matched your search. Try a different keyword.",
                    pal,
                    online_url=DOCS_SITE_URL,
                )
            )

    def _find_topic_by_id(self, topic_id: str) -> Optional[HelpTopic]:
        for topic in self._all_topics:
            if topic.topic_id == topic_id:
                return topic
        return None

    def _render_topic(self, topic: HelpTopic) -> None:
        self._current_topic = topic
        self.topic_title_lbl.setText(topic.title)
        self.topic_source_lbl.setText(
            "Quick Help" if topic.source == "builtin" else f"Offline Doc · {topic.category}"
        )
        md_text: str = read_topic_markdown(topic)
        base_dir: Optional[Path] = (
            topic.file_path.parent if topic.file_path is not None else None
        )
        pal: ThemePalette = get_active_palette()
        self.doc_browser.setHtml(
            render_markdown_to_html(
                md_text,
                pal,
                base_dir=base_dir,
                online_url=topic.online_url,
            )
        )

    def select_topic(self, topic_id: str) -> bool:
        """Selects and renders a topic by ID, clearing the filter if necessary."""
        if self._find_topic_by_id(topic_id) is None:
            return False
        if not any(t.topic_id == topic_id for t in self._visible_topics):
            self.search_input.blockSignals(True)
            self.search_input.clear()
            self.search_input.blockSignals(False)
            self._apply_filter(preserve_topic_id=topic_id)
            return True
        for i in range(self.topic_tree.topLevelItemCount()):
            group: Optional[QTreeWidgetItem] = self.topic_tree.topLevelItem(i)
            if group is None:
                continue
            for j in range(group.childCount()):
                child: Optional[QTreeWidgetItem] = group.child(j)
                if child is None:
                    continue
                if child.data(0, Qt.ItemDataRole.UserRole) == topic_id:
                    group.setExpanded(True)
                    self.topic_tree.setCurrentItem(child)
                    return True
        return False

    def _on_search_changed(self, _text: str) -> None:
        self._apply_filter()

    def _on_tree_item_changed(
        self,
        current: Optional[QTreeWidgetItem],
        _previous: Optional[QTreeWidgetItem],
    ) -> None:
        if current is None:
            return
        topic_id = current.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(topic_id, str) or not topic_id:
            return
        topic: Optional[HelpTopic] = self._find_topic_by_id(topic_id)
        if topic is not None:
            self._render_topic(topic)

    def _on_anchor_clicked(self, url: QUrl) -> None:
        raw: str = url.toString()
        scheme: str = url.scheme().lower()
        if scheme in ("http", "https"):
            QDesktopServices.openUrl(url)
            return
        if self._current_topic is not None:
            target: Optional[HelpTopic] = resolve_relative_doc_topic(
                self._current_topic, raw, self._all_topics
            )
            if target is not None:
                self.select_topic(target.topic_id)
                return
        if raw.startswith("#"):
            self.doc_browser.scrollToAnchor(raw[1:])

    def _show_tours_menu(self) -> None:
        menu = TutorialManager.get().build_tours_menu(self.tours_btn)
        menu.exec(
            self.tours_btn.mapToGlobal(self.tours_btn.rect().bottomLeft())
        )

    def _on_open_online_clicked(self) -> None:
        target_url: str = (
            self._current_topic.online_url
            if self._current_topic is not None
            else DOCS_SITE_URL
        )
        QDesktopServices.openUrl(QUrl(target_url))

    def _on_download_clicked(self) -> None:
        if self._download_worker is not None:
            return
        self.download_docs_btn.setEnabled(False)
        self.delete_docs_btn.setEnabled(False)
        self.download_progress.setRange(0, 0)
        self.download_progress.show()
        self.cancel_download_btn.show()
        self.docs_status_lbl.setText("Connecting to GitHub...")

        worker = DocsDownloadWorker(self)
        self._download_worker = worker
        worker.progress_changed.connect(self._on_download_progress)
        worker.download_finished.connect(self._on_download_finished)
        worker.finished.connect(self._on_download_worker_done)
        track_worker(worker)
        worker.start()

    def _on_cancel_download(self) -> None:
        if self._download_worker is not None:
            self._download_worker.cancel()
            self.docs_status_lbl.setText("Cancelling download...")

    def _on_download_progress(self, current: int, total: int) -> None:
        if not isValid(self):
            return
        if total > 0:
            pct: int = max(0, min(100, int((current / total) * 100)))
            self.download_progress.setRange(0, 100)
            self.download_progress.setValue(pct)
            self.docs_status_lbl.setText(
                "Downloading offline docs... "
                f"{formatted_size(current)} / {formatted_size(total)}"
            )
        else:
            self.download_progress.setRange(0, 0)
            self.docs_status_lbl.setText(
                f"Downloading offline docs... {formatted_size(current)}"
            )

    def _on_download_finished(self, result_obj: object) -> None:
        if not isValid(self) or not isinstance(result_obj, DocsDownloadResult):
            return
        self.download_progress.hide()
        self.cancel_download_btn.hide()
        if result_obj.success:
            self._download_worker = None
            keep_id: str = (
                self._current_topic.topic_id
                if self._current_topic is not None
                else "builtin:quickstart"
            )
            self._reload_catalog(preserve_topic_id=keep_id)
            QMessageBox.information(self, "Offline Docs Ready", result_obj.message)
        else:
            self._download_worker = None
            self._update_status_strip()
            QMessageBox.warning(self, "Offline Docs Download", result_obj.message)

    def _on_download_worker_done(self) -> None:
        if not isValid(self):
            return
        self._download_worker = None
        self.download_progress.hide()
        self.cancel_download_btn.hide()
        self._update_status_strip()

    def _on_delete_clicked(self) -> None:
        if not self._status.can_delete:
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Delete Offline Docs",
            "Remove the downloaded offline documentation from "
            "Documents/PyToNingans/docs?\n\n"
            "Quick Help guides will still remain available inside the app.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        ok, msg, freed = delete_offline_docs()
        if ok:
            self._reload_catalog(preserve_topic_id="builtin:quickstart")
            QMessageBox.information(
                self,
                "Offline Docs Removed",
                f"{msg}\nFreed: {formatted_size(freed)}.",
            )
        else:
            QMessageBox.warning(self, "Delete Offline Docs", msg)

    def refresh_theme(self) -> None:
        """Re-renders the active document HTML to match the newly applied theme."""
        if self._current_topic is not None:
            self._render_topic(self._current_topic)

    def prepare_for_show(self, *, topic_id: Optional[str] = None) -> None:
        """Refreshes offline docs status and optionally jumps to `topic_id`."""
        desired: str = (
            topic_id
            if topic_id is not None
            else (
                self._current_topic.topic_id
                if self._current_topic is not None
                else "builtin:quickstart"
            )
        )
        self._reload_catalog(preserve_topic_id=desired)
        if topic_id:
            self.select_topic(topic_id)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _disconnect_settings(self) -> None:
        conn: Optional[QMetaObject.Connection] = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def force_close(self) -> None:
        """Permanently closes the dialog and cancels any active download."""
        self._force_close = True
        self._disconnect_settings()
        if self._download_worker is not None:
            self._download_worker.cancel()
        self.close()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        DiscordRPCManager.get().push_context(
            "help_docs",
            details="Reading Help & Docs",
            state="Offline Documentation",
            widget=self,
        )

    def hideEvent(self, event: QHideEvent) -> None:
        DiscordRPCManager.get().pop_context("help_docs")
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        DiscordRPCManager.get().pop_context("help_docs")
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        self._disconnect_settings()
        if self._download_worker is not None:
            self._download_worker.cancel()
        super().closeEvent(event)
