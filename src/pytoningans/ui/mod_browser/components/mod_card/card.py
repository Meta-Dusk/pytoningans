"""Main ModCardWidget composing modular header, author, dependency, drawer, and footer."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ....theme import get_active_palette
from ...async_workers import track_worker
from ...thumbnails import (
    ImageUrlCheckResult,
    RemoteThumbnailWorker,
    find_local_mod_banner_path,
    resolve_result_pixmap,
)
from ..changelog_dialog import ChangelogDialog
from .helpers import MAIN_THUMB_SIZE, create_thumbnail_label
from .pack_drawer import add_pack_contents_section
from .sections import (
    build_author_row,
    build_dependencies_section,
    build_footer_row,
    build_header_row,
    build_tags_row,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from pytoningans.core.mod_manager.dependencies import InstalledModVersion
    from ....theme import ThemePalette
    from ...models import CommunityModItem


class ModCardWidget(QFrame):
    """Card widget representing an individual community mod or modpack listing."""

    install_requested = Signal(object)
    uninstall_requested = Signal(object)
    update_requested = Signal(object)
    inspect_requested = Signal(object)
    rate_requested = Signal(object)
    publish_requested = Signal(object)
    unpublish_requested = Signal(object)
    link_account_requested = Signal(object)
    dependency_clicked = Signal(str)
    creator_clicked = Signal(object)

    def __init__(
        self,
        mod_item: CommunityModItem,
        parent: Optional[QWidget] = None,
        *,
        online_mode: bool = False,
        mods_dir: Optional[Path] = None,
        installed_versions: Optional[Mapping[str, InstalledModVersion]] = None,
    ) -> None:
        super().__init__(parent)
        self.mod_item: CommunityModItem = mod_item
        self.online_mode: bool = online_mode
        self.mods_dir: Optional[Path] = mods_dir
        self._installed_versions: Mapping[str, InstalledModVersion] = (
            installed_versions or {}
        )
        self._thumb_worker: Optional[RemoteThumbnailWorker] = None
        self._banner_worker: Optional[RemoteThumbnailWorker] = None
        self._banner_loaded: bool = False
        self._banner_label: Optional[QLabel] = None
        self._banner_local_path: Optional[Path] = None
        self._banner_remote_url: str = ""
        self._contents_expanded: bool = False
        self._contents_toggle_btn: Optional[QPushButton] = None
        self._contents_drawer: Optional[QFrame] = None
        self._setup_ui()

    def _start_remote_thumb(self, url: str, target_label: QLabel) -> None:
        worker = RemoteThumbnailWorker(url, size=MAIN_THUMB_SIZE - 8, parent=None)
        self._thumb_worker = worker
        track_worker(worker)

        def _on_loaded(result: object) -> None:
            if (
                not isValid(self) or
                not isValid(target_label) or
                not isinstance(result, ImageUrlCheckResult)
            ):
                return
            pix: Optional[QPixmap] = resolve_result_pixmap(
                url, MAIN_THUMB_SIZE - 8, result
            )
            if pix is not None and not pix.isNull():
                target_label.setPixmap(pix)

        def _on_finished() -> None:
            if isValid(self) and self._thumb_worker is worker:
                self._thumb_worker = None

        worker.result_ready.connect(_on_loaded)
        worker.finished.connect(_on_finished)
        worker.start()

    def _setup_ui(self) -> None:
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("ModCardWidget")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)
        top_row.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.thumb_label = create_thumbnail_label(
            self,
            self.mod_item,
            self.mods_dir,
            on_remote_url=self._start_remote_thumb,
        )
        top_row.addWidget(self.thumb_label)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(4)
        info_col.addLayout(build_header_row(self))
        info_col.addLayout(build_author_row(self))

        p: ThemePalette = get_active_palette()
        desc_label = QLabel(self.mod_item.description)
        desc_label.setTextFormat(Qt.TextFormat.PlainText)
        desc_label.setWordWrap(True)
        desc_label.setStyleSheet(
            f"color: {p.text_base}; font-size: 12px; margin-top: 2px;"
        )
        info_col.addWidget(desc_label)

        if self.mod_item.tags:
            info_col.addLayout(build_tags_row(self))

        if self.mod_item.dependencies or self.mod_item.optional_dependencies:
            info_col.addLayout(build_dependencies_section(self))

        top_row.addLayout(info_col, stretch=1)
        layout.addLayout(top_row)

        if self.mods_dir is not None and (
            self.mod_item.is_local_only or self.mod_item.is_installed
        ):
            self._banner_local_path = find_local_mod_banner_path(
                self.mods_dir / self.mod_item.id
            )
        self._banner_remote_url = (self.mod_item.preview_image_path or "").strip()
        has_banner: bool = (
            self._banner_local_path is not None or bool(self._banner_remote_url)
        )
        if (self.mod_item.is_pack and self.mod_item.contained_entities) or has_banner:
            add_pack_contents_section(self, layout)

        layout.addLayout(build_footer_row(self))

    def _show_changelog(self) -> None:
        dlg = ChangelogDialog(
            self.mod_item,
            parent=self.window(),
            on_creator_clicked=lambda: self.creator_clicked.emit(self.mod_item),
        )
        dlg.exec()
