from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...core.mod_manager import get_pack_script_path, has_pack_script
from ..mod_catalog import load_folder_preview_pixmap, load_mod_preview_pixmap
from ..theme import IconLabel, UiIcon, get_active_palette, get_themed_pixmap

if TYPE_CHECKING:
    from ...core.mod_manager import ModEntryInfo
    from ..mod_catalog import CatalogFolderInfo
    from ..theme.tokens import ThemePalette


class ModPreviewCard(QFrame):
    """Compact selection preview card displayed in the Mod Manager Hub side panel."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ActionRow")
        self._setup_ui()

    def _setup_ui(self) -> None:
        prev_layout = QVBoxLayout(self)
        prev_layout.setContentsMargins(10, 10, 10, 10)
        prev_layout.setSpacing(6)

        prev_top = QHBoxLayout()
        prev_top.setSpacing(8)
        self.thumb_lbl = QLabel("—")
        self.thumb_lbl.setFixedSize(48, 48)
        self.thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_lbl.setObjectName("ThumbPreviewBox")
        prev_top.addWidget(self.thumb_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        self.name_lbl = QLabel("No selection")
        self.name_lbl.setMinimumWidth(0)
        self.name_lbl.setWordWrap(True)
        self.name_lbl.setStyleSheet("font-weight: bold;")
        self.meta_lbl = QLabel("")
        self.meta_lbl.setMinimumWidth(0)
        self.meta_lbl.setObjectName("HelperText")
        self.meta_lbl.setWordWrap(True)
        text_col.addWidget(self.name_lbl)
        text_col.addWidget(self.meta_lbl)
        prev_top.addLayout(text_col, stretch=1)
        prev_layout.addLayout(prev_top)

        self.warning_lbl = IconLabel(
            "",
            icon_name=UiIcon.WARNING,
            icon_size=13,
            icon_color_token="warning_icon",
        )
        self.warning_lbl.setMinimumWidth(0)
        self.warning_lbl.setWordWrap(True)
        self.warning_lbl.set_text_style(
            f"color: {get_active_palette().badge_warning_text};"
        )
        self.warning_lbl.hide()
        prev_layout.addWidget(self.warning_lbl)

        self.dep_warning_lbl = IconLabel(
            "",
            icon_name=UiIcon.WARNING,
            icon_size=13,
            icon_color_token="danger_icon",
        )
        self.dep_warning_lbl.setMinimumWidth(0)
        self.dep_warning_lbl.setWordWrap(True)
        self.dep_warning_lbl.set_text_style(
            f"color: {get_active_palette().danger_icon};"
        )
        self.dep_warning_lbl.hide()
        prev_layout.addWidget(self.dep_warning_lbl)

        self.detail_lbl = QLabel("")
        self.detail_lbl.setMinimumWidth(0)
        self.detail_lbl.setObjectName("HelperText")
        self.detail_lbl.setWordWrap(True)
        self.detail_lbl.hide()
        prev_layout.addWidget(self.detail_lbl)

    def refresh_theme(self) -> None:
        """Re-applies themed warning colors."""
        p: ThemePalette = get_active_palette()
        self.warning_lbl.set_text_style(f"color: {p.badge_warning_text};")
        self.dep_warning_lbl.set_text_style(f"color: {p.danger_icon};")

    def _set_thumbnail(self, pix: QPixmap, fallback_text: str) -> None:
        if not pix.isNull():
            self.thumb_lbl.setText("")
            self.thumb_lbl.setPixmap(pix)
            return
        self.thumb_lbl.setPixmap(QPixmap())
        self.thumb_lbl.setText(fallback_text)

    def _set_warning(self, message: str) -> None:
        if not message:
            self.warning_lbl.hide()
            self.updateGeometry()
            return
        self.warning_lbl.setText(message)
        self.warning_lbl.show()
        self.updateGeometry()

    def _set_dep_warning(self, message: str) -> None:
        if not message:
            self.dep_warning_lbl.hide()
            self.updateGeometry()
            return
        self.dep_warning_lbl.setText(message)
        self.dep_warning_lbl.show()
        self.updateGeometry()

    def _set_details(self, lines: list[str]) -> None:
        if not lines:
            self.detail_lbl.hide()
            self.updateGeometry()
            return
        self.detail_lbl.setText("\n".join(lines))
        self.detail_lbl.show()
        self.updateGeometry()

    def show_empty(self) -> None:
        """Resets the preview card to its empty state."""
        self._set_thumbnail(QPixmap(), "—")
        self.name_lbl.setText("No selection")
        self.meta_lbl.setText("")
        self._set_warning("")
        self._set_dep_warning("")
        self._set_details([])

    def show_folder(self, folder: CatalogFolderInfo) -> None:
        """Displays metadata and preview thumbnail for a modpack or standalone folder."""
        pix: QPixmap = load_folder_preview_pixmap(folder, size=42)
        if pix.isNull():
            pix = get_themed_pixmap(
                UiIcon.FOLDER if folder.is_standalone else UiIcon.PACK, size=26
            )
        self._set_thumbnail(pix, "")

        self.name_lbl.setText(folder.name)
        count: int = len(folder.entries)
        meta_parts: list[str] = [f"{count} {'mod' if count == 1 else 'mods'}"]
        if folder.version:
            meta_parts.append(f"v{folder.version}")
        if not folder.is_standalone:
            meta_parts.append(f"App v{folder.app_version}" if folder.app_version else "Legacy")
        if folder.author:
            meta_parts.append(f"by {folder.author}")
        self.meta_lbl.setText(" • ".join(meta_parts))

        self._set_warning(folder.outdated_reason if folder.is_outdated else "")
        self._set_dep_warning(
            f"Disabled (missing dependency): {folder.dependency_error}"
            if folder.disabled_by_dependency and folder.dependency_error
            else ""
        )
        details: list[str] = []
        if folder.disabled_by_dependency:
            details.append("Status: Auto-disabled until required dependencies are enabled")
        elif folder.is_disabled:
            details.append("Status: Disabled (excluded on startup)")
        if folder.dependencies:
            details.append("Requires: " + ", ".join(folder.dependencies))
        if folder.optional_dependencies:
            details.append("Optional: " + ", ".join(folder.optional_dependencies))
        if not folder.is_standalone and folder.folder_path is not None:
            script_name: str = get_pack_script_path(folder.folder_path).name
            details.append(
                f"Controller: {script_name}"
                if has_pack_script(folder.folder_path)
                else "Controller: None"
            )
        if folder.description.strip():
            details.append(folder.description.strip())
        if folder.tags:
            details.append("Tags: " + ", ".join(folder.tags[:6]))
        self._set_details(details)

    def show_entry(self, entry: ModEntryInfo) -> None:
        """Displays metadata and preview thumbnail for a selected mod entry."""
        pix: QPixmap = load_mod_preview_pixmap(entry, size=42)
        self._set_thumbnail(pix, "?")

        self.name_lbl.setText(entry.display_name)
        pack_label: str = f'"{entry.pack_name}"' if entry.pack_name else "(Standalone)"
        ver_label: str = (
            f"v{entry.app_version}"
            if entry.app_version
            else f"Legacy (cfg v{entry.config_version})"
        )
        self.meta_lbl.setText(f"{pack_label} {entry.entity_type.capitalize()} • {ver_label}")

        self._set_warning(entry.outdated_reason if entry.is_outdated else "")
        self._set_dep_warning(
            f"Disabled (missing dependency): {entry.dependency_error}"
            if entry.disabled_by_dependency and entry.dependency_error
            else ""
        )
        details: list[str] = []
        if entry.disabled_by_dependency:
            details.append("Status: Auto-disabled until required dependencies are enabled")
        elif entry.disabled_by_pack:
            details.append("Status: Disabled (parent modpack is disabled)")
        elif entry.is_disabled:
            details.append("Status: Disabled")
        if entry.dependencies:
            details.append("Requires: " + ", ".join(entry.dependencies))
        if entry.optional_dependencies:
            details.append("Optional: " + ", ".join(entry.optional_dependencies))
        if entry.tags:
            details.append("Tags: " + ", ".join(entry.tags[:8]))
        self._set_details(details)
