"""Mod Settings window hosting custom panels registered by active mods and modpacks."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional, cast

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..core.api import BaseModPack, IUIContainer, ModPackType
from ..core.api.modpack import get_pack_type_display
from ..core.custom_ui import CustomUIContainer
from ..core.discord_rpc import DiscordRPCManager
from ..core.mod_manager.discovery import get_available_packs
from ..core.mod_manager.modpack import ModPackRegistry
from .hints import set_window_help_topic
from .mod_editor.components import CustomSizeGrip
from .title_bar import CustomTitleBar
from .theme import PillBadge, PillTone, get_main_icon, pack_type_pill_tone
from .tutorial import TourId, create_titlebar_tour_button

if TYPE_CHECKING:
    from PySide6.QtGui import QCloseEvent, QHideEvent, QResizeEvent, QShowEvent
    from ..core.api import IEntityManager
    from ..core.entity_manager import EntityManager

type ModEntry = tuple[str, str, Callable[[IUIContainer], object], Optional[ModPackType]]


class ModSettingsDialog(QWidget):
    """Frameless window displaying custom settings/actions from mods and modpacks."""

    def __init__(
        self,
        entity_manager: EntityManager,
        parent: Optional[QWidget] = None,
        *,
        defer_initial_refresh: bool = False,
    ) -> None:
        super().__init__(
            parent,
            windowTitle="Mod Settings",
            windowIcon=get_main_icon(),
        )
        self.entity_manager: EntityManager = entity_manager
        self._entries: list[ModEntry] = []
        self._force_close: bool = False
        self._setup_ui()
        if not defer_initial_refresh:
            QTimer.singleShot(0, self.refresh_panels)

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.resize(620, 420)
        self.setMinimumSize(460, 300)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Mod Settings")
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.MOD_SETTINGS)
        )
        set_window_help_topic(self, "builtin:mod_manager")
        root.addWidget(self.title_bar)

        body = QWidget(self)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(14, 12, 14, 12)
        body_layout.setSpacing(10)

        header = QHBoxLayout()
        hint = QLabel("Custom settings and actions provided by active mods and modpacks.")
        hint.setObjectName("MutedHintLabel")
        hint.setWordWrap(True)
        header.addWidget(hint, stretch=1)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setObjectName("CompactSecondaryBtn")
        self.refresh_btn.clicked.connect(lambda: self.refresh_panels(rescan=True))
        header.addWidget(self.refresh_btn)
        body_layout.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal, body)
        self.panel_list = QListWidget(splitter)
        self.panel_list.setMinimumWidth(160)
        self.panel_list.currentRowChanged.connect(self._on_panel_selected)

        right_scroll = QScrollArea(splitter)
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        right_wrapper = QWidget(right_scroll)
        right_vbox = QVBoxLayout(right_wrapper)
        right_vbox.setContentsMargins(10, 6, 10, 10)
        right_vbox.setAlignment(Qt.AlignmentFlag.AlignTop)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        self.panel_title_lbl = QLabel("")
        self.panel_title_lbl.setObjectName("SectionHeader")
        self.panel_title_lbl.setWordWrap(True)
        title_row.addWidget(self.panel_title_lbl)

        self.panel_type_badge = PillBadge("", PillTone.PACK, parent=right_wrapper)
        self.panel_type_badge.hide()
        title_row.addWidget(self.panel_type_badge)
        title_row.addStretch()
        right_vbox.addLayout(title_row)

        self.content_container = CustomUIContainer(right_wrapper, spacing=8)
        right_vbox.addWidget(self.content_container.widget)
        right_scroll.setWidget(right_wrapper)

        splitter.addWidget(self.panel_list)
        splitter.addWidget(right_scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([180, 440])
        body_layout.addWidget(splitter, stretch=1)

        root.addWidget(body, stretch=1)
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def _collect_entries(self, *, rescan: bool = False) -> list[ModEntry]:
        entries: list[ModEntry] = []
        seen_ids: set[str] = set()

        ModPackRegistry.set_entity_manager(self.entity_manager)
        if rescan or not ModPackRegistry.get_all_packs():
            get_available_packs(self.entity_manager.mod_manager.mods_dir)

        for panel in self.entity_manager.ui_manager.get_registered_panels():
            pack_obj = ModPackRegistry.get_pack(panel.mod_id)
            p_type: Optional[ModPackType] = (
                pack_obj.pack_type if pack_obj is not None else None
            )
            entries.append((panel.mod_id, panel.title, panel.builder, p_type))
            seen_ids.add(panel.mod_id)

        for pack_id, pack in ModPackRegistry.get_all_packs().items():
            controller = pack.controller
            if controller is None:
                continue
            controller.entity_manager = cast("IEntityManager", self.entity_manager)
            if type(controller).build_settings_ui is BaseModPack.build_settings_ui:
                continue
            if pack_id in seen_ids:
                continue
            entries.append(
                (pack_id, pack.name, controller.build_settings_ui, pack.pack_type)
            )
            seen_ids.add(pack_id)

        return entries

    def refresh_panels(self, *, rescan: bool = False) -> None:
        self._entries = self._collect_entries(rescan=rescan)
        self.panel_list.blockSignals(True)
        self.panel_list.clear()
        for _, title, _, _ in self._entries:
            self.panel_list.addItem(title)
        self.panel_list.blockSignals(False)

        if self._entries:
            self.panel_list.setCurrentRow(0)
            self._on_panel_selected(0)
        else:
            self._on_panel_selected(-1)

    def _on_panel_selected(self, row: int) -> None:
        self.content_container.widget.setUpdatesEnabled(False)
        try:
            self.content_container.clear()
            if not (0 <= row < len(self._entries)):
                self.panel_title_lbl.setText("No Mod Settings Available")
                self.panel_type_badge.hide()
                self.content_container.add_label(
                    "No active mods or modpacks have registered custom settings "
                    "panels yet.\n\n"
                    "Modders can override BaseModPack.build_settings_ui(ui) or call "
                    "world.ui.register_mod_panel(mod_id, title, builder).",
                    color="#94a3b8",
                )
                return

            _, title, builder, p_type = self._entries[row]
            self.panel_title_lbl.setText(title)
            if p_type is not None:
                self.panel_type_badge.configure(
                    get_pack_type_display(p_type),
                    pack_type_pill_tone(p_type),
                )
                self.panel_type_badge.show()
            else:
                self.panel_type_badge.hide()
            if self.isVisible():
                DiscordRPCManager.get().push_context(
                    "mod_settings",
                    details="Mod Settings & Tools",
                    state=f"Configuring {title}",
                    widget=self,
                )
            try:
                builder(self.content_container)
            except Exception as e:
                self.content_container.add_label(
                    f"Error building mod settings panel: {e}",
                    color="#ef4444",
                    bold=True,
                )
        finally:
            self.content_container.widget.setUpdatesEnabled(True)

    def force_close(self) -> None:
        """Performs permanent shutdown of the cached Mod Settings window."""
        self._force_close = True
        self.close()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        cur_title: str = self.panel_title_lbl.text().strip()
        state: str = (
            f"Configuring {cur_title}"
            if cur_title and cur_title != "No Mod Settings Available"
            else "Configuring Mod Panels"
        )
        DiscordRPCManager.get().push_context(
            "mod_settings",
            details="Mod Settings & Tools",
            state=state,
            widget=self,
        )

    def hideEvent(self, event: QHideEvent) -> None:
        DiscordRPCManager.get().pop_context("mod_settings")
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        DiscordRPCManager.get().pop_context("mod_settings")
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        super().closeEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )
