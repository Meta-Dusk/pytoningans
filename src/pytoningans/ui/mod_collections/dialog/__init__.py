"""Dialog for managing, switching, sharing, and installing Mod Collections."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QTabWidget, QVBoxLayout, QWidget

from ....core.mod_manager import ModCollectionManager
from ....utils import get_main_icon
from ...mod_browser.client import ModBrowserClient
from ...mod_editor.components import CustomSizeGrip
from ...title_bar import CustomTitleBar
from ..community_tab import CommunityCollectionsTab
from .base import ModCollectionsDialogBase
from .cloud_sync_mixin import CollectionCloudSyncMixin
from .local_tab_mixin import LocalCollectionsTabMixin

if TYPE_CHECKING:
    from ....core.mod_manager import ModManager
    from ...main_menu import MainMenu


class ModCollectionsDialog(
    LocalCollectionsTabMixin,
    CollectionCloudSyncMixin,
    ModCollectionsDialogBase,
):
    """Curated mod and modpack collections manager with Switch/Additive activation."""

    def __init__(
        self,
        mod_manager: ModManager,
        *,
        main_menu: Optional[MainMenu] = None,
        collection_manager: Optional[ModCollectionManager] = None,
        initial_tab: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Mod Collections")
        self.setWindowIcon(get_main_icon())
        self.mod_manager = mod_manager
        self.main_menu = main_menu
        self.collection_manager = collection_manager or ModCollectionManager()
        self._browser_client = ModBrowserClient(self.mod_manager.mods_dir)
        self._active_worker = None
        self._collections_by_id = {}
        self._reports_by_id = {}

        self._setup_ui()
        self._refresh_collections()
        if initial_tab == 1:
            self.tabs.setCurrentIndex(1)
            self.community_tab.maybe_initial_sync()

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(860, 540)
        self.resize(940, 610)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Mod Collections")
        root.addWidget(self.title_bar)

        self.tabs = QTabWidget(self)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.tabs.addTab(self._build_local_tab(), "My Collections")
        self.community_tab = CommunityCollectionsTab(
            self.mod_manager,
            self.collection_manager,
            self._browser_client,
            parent=self,
        )
        self.community_tab.collection_saved.connect(self._on_community_collection_saved)
        self.tabs.addTab(self.community_tab, "Community Collections")

        root.addWidget(self.tabs, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def _on_tab_changed(self, index: int) -> None:
        if index == 1:
            self.community_tab.refresh_from_cache()
            self.community_tab.maybe_initial_sync()

    def _on_community_collection_saved(
        self, local_col_id: str, install_missing: bool, was_already_saved: bool
    ) -> None:
        self.tabs.setCurrentIndex(0)
        self._refresh_collections(select_id=local_col_id)
        if install_missing:
            self._on_install_missing_clicked()
        elif not was_already_saved:
            QMessageBox.information(
                self,
                "Collection Saved",
                "Saved the community collection to 'My Collections'.",
            )


__all__ = ["ModCollectionsDialog"]
