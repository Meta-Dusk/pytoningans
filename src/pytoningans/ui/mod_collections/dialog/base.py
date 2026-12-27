"""Shared base state, widget declarations, and helpers for ModCollectionsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from PySide6.QtWidgets import (
        QComboBox,
        QFrame,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QPushButton,
        QStackedWidget,
        QTabWidget,
    )

    from ....core.mod_manager import (
        CollectionStatusReport,
        ModCollection,
        ModCollectionManager,
        ModManager,
    )
    from ....utils import AvatarLabel
    from ...main_menu import MainMenu
    from ...mod_browser.async_workers import (
        BatchModInstallWorker,
        CatalogSyncWorker,
        CollectionPublishWorker,
    )
    from ...mod_browser.client import ModBrowserClient
    from ...mod_editor.components import CustomSizeGrip
    from ...theme import IconLabel
    from ...title_bar import CustomTitleBar
    from ..community_tab import CommunityCollectionsTab
    from . import ModCollectionsDialog

ROLE_COL_ID: int = int(Qt.ItemDataRole.UserRole)


class ModCollectionsDialogBase(QDialog):
    """Base QDialog declaring shared state and layout helpers for collections."""

    collections_applied = Signal()

    mod_manager: ModManager
    main_menu: Optional[MainMenu]
    collection_manager: ModCollectionManager
    _browser_client: ModBrowserClient
    _active_worker: Optional[
        CatalogSyncWorker | BatchModInstallWorker | CollectionPublishWorker
    ]
    _collections_by_id: dict[str, ModCollection]
    _reports_by_id: dict[str, CollectionStatusReport]

    title_bar: CustomTitleBar
    tabs: QTabWidget
    community_tab: CommunityCollectionsTab
    collections_list: QListWidget
    new_btn: QPushButton
    snapshot_btn: QPushButton
    import_btn: QPushButton
    right_stack: QStackedWidget

    detail_name_lbl: QLabel
    status_pill: QLabel
    detail_meta_lbl: QLabel
    detail_by_lbl: QLabel
    detail_avatar: AvatarLabel
    detail_author_lbl: QPushButton
    detail_desc_lbl: QLabel

    missing_frame: QFrame
    missing_lbl: IconLabel
    install_missing_btn: QPushButton
    install_status_lbl: QLabel

    detail_items_list: QListWidget
    mode_combo: QComboBox
    activate_btn: QPushButton

    edit_btn: QPushButton
    export_btn: QPushButton
    dup_btn: QPushButton
    publish_btn: QPushButton
    del_btn: QPushButton
    grip: CustomSizeGrip

    def _dlg(self) -> ModCollectionsDialog:
        """Returns `self` typed as the composed `ModCollectionsDialog`."""
        return cast("ModCollectionsDialog", self)

    def _current_collection_id(self) -> Optional[str]:
        item: QListWidgetItem = self.collections_list.currentItem()
        if item is None:
            return None
        val = item.data(ROLE_COL_ID)
        return str(val) if val else None

    def _set_install_busy(self, busy: bool, status_text: str = "") -> None:
        self.install_missing_btn.setEnabled(not busy)
        self.activate_btn.setEnabled(not busy)
        if status_text:
            self.install_status_lbl.setText(status_text)
            self.install_status_lbl.show()
        elif not busy:
            self.install_status_lbl.hide()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )
