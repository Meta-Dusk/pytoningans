"""Data models, item roles, and visual badge constants for the Mod Catalog."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from ...core.api.modpack import ModPackType
from ...core.constants import EntityType

if TYPE_CHECKING:
    from ...core.mod_manager.discovery import ModEntryInfo


STANDALONE_FOLDER_KEY = "__standalone__"

ROLE_KIND = Qt.ItemDataRole.UserRole
ROLE_ENTRY = Qt.ItemDataRole.UserRole + 1
ROLE_MOD_ID = Qt.ItemDataRole.UserRole + 2
ROLE_FOLDER = Qt.ItemDataRole.UserRole + 3

TYPE_COLORS: dict[str, QColor] = {
    EntityType.ENTITY: QColor("#2563eb"),
    EntityType.STRUCTURE: QColor("#7c3aed"),
    EntityType.ITEM: QColor("#d97706"),
}
PACK_TYPE_COLORS: dict[ModPackType, QColor] = {
    ModPackType.CONTENT: QColor("#0891b2"),
    ModPackType.UI: QColor("#0284c7"),
    ModPackType.LIBRARY: QColor("#7c3aed"),
    ModPackType.EXTENSION: QColor("#059669"),
}
PACK_TYPE_SORT_ORDER: dict[ModPackType, int] = {
    ModPackType.CONTENT: 0,
    ModPackType.EXTENSION: 1,
    ModPackType.LIBRARY: 2,
    ModPackType.UI: 3,
}
PACK_BADGE_COLOR = QColor("#0891b2")
NON_ENTITY_BADGE_COLOR = QColor("#334155")
COUNT_BADGE_COLOR = QColor("#475569")
VERSION_BADGE_COLOR = QColor("#059669")
OUTDATED_BADGE_COLOR = QColor("#d97706")
DISABLED_BADGE_COLOR = QColor("#64748b")
MISSING_DEP_BADGE_COLOR = QColor("#dc2626")


@dataclass(slots=True)
class CatalogFolderInfo:
    """Represents a root directory entry (Modpack or Standalone group) in folder view."""

    folder_key: str
    name: str
    is_standalone: bool
    pack_id: Optional[str] = None
    pack_type: ModPackType = ModPackType.CONTENT
    folder_path: Optional[Path] = None
    version: str = ""
    app_version: str = ""
    author: str = ""
    author_id: str = ""
    description: str = ""
    tags: list[str] = field(default_factory=list)
    entries: list[ModEntryInfo] = field(default_factory=list)
    is_outdated: bool = False
    outdated_reason: str = ""
    is_disabled: bool = False
    disabled_by_dependency: bool = False
    dependency_error: str = ""
    dependencies: list[str] = field(default_factory=list)
    optional_dependencies: list[str] = field(default_factory=list)
