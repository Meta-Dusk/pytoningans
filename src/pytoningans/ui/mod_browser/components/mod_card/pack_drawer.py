"""Collapsible pack contents drawer and sub-mod preview tiles for ModCardWidget."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.constants import EntityType
from ....theme import UiIcon, get_active_palette, render_glyph_pixmap
from ...thumbnails import load_local_mod_thumbnail, resolve_pack_submod_previews
from .helpers import (
    GROUP_ORDER,
    SUB_THUMB_SIZE,
    fallback_icon_for_type,
    group_label_color,
    summarize_submods,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from ....theme import ThemePalette
    from ...thumbnails import PackSubModPreview
    from .card import ModCardWidget


def build_submod_tile(preview: PackSubModPreview, parent: QWidget) -> QFrame:
    """Builds a compact preview tile representing one sub-mod inside a pack drawer."""
    p: ThemePalette = get_active_palette()
    tile = QFrame(parent)
    tile.setStyleSheet(
        f"QFrame {{ background-color: {p.action_row_bg}; "
        f"border: 1px solid {p.action_row_border}; border-radius: 4px; }}"
    )
    row = QHBoxLayout(tile)
    row.setContentsMargins(5, 4, 6, 4)
    row.setSpacing(6)

    icon_lbl = QLabel(tile)
    icon_lbl.setFixedSize(SUB_THUMB_SIZE, SUB_THUMB_SIZE)
    icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    icon_lbl.setStyleSheet("border: none; background: transparent;")
    pix: Optional[QPixmap] = (
        load_local_mod_thumbnail(preview.folder_path, size=SUB_THUMB_SIZE)
        if preview.folder_path is not None
        else None
    )
    if pix is not None and not pix.isNull():
        icon_lbl.setPixmap(pix)
    else:
        fallback = fallback_icon_for_type(str(preview.entity_type).lower())
        icon_lbl.setPixmap(
            render_glyph_pixmap(
                fallback,
                size=14,
                color=group_label_color(str(preview.entity_type).lower()),
            )
        )
    row.addWidget(icon_lbl)

    name_lbl = QLabel(preview.name, tile)
    name_lbl.setStyleSheet(
        f"color: {p.text_base}; font-size: 11px; border: none;"
    )
    name_lbl.setWordWrap(True)
    row.addWidget(name_lbl, stretch=1)
    return tile


def add_pack_contents_section(
    card: ModCardWidget, parent_layout: QVBoxLayout
) -> None:
    """Adds a collapsible pack contents toggle button and grouped sub-mod drawer."""
    previews: list[PackSubModPreview] = resolve_pack_submod_previews(
        card.mod_item, card.mods_dir
    )
    if not previews:
        return

    summary: str = summarize_submods(previews)
    base_label: str = f"View Contents ({len(previews)})"
    if summary:
        base_label = f"{base_label}  •  {summary}"

    p: ThemePalette = get_active_palette()
    toggle_btn = QPushButton(base_label, card)
    toggle_btn.setStyleSheet(
        f"QPushButton {{ text-align: left; background-color: {p.input_bg}; "
        f"color: {p.accent}; border: 1px solid {p.input_border}; border-radius: 5px; "
        "padding: 4px 10px; font-size: 11px; }"
        f"QPushButton:hover {{ background-color: {p.btn_hover_bg}; }}"
    )
    toggle_btn.setIcon(
        render_glyph_pixmap(UiIcon.CHEVRON_RIGHT, size=12, color=p.accent)
    )
    toggle_btn.clicked.connect(lambda: toggle_pack_contents(card, previews))
    card._contents_toggle_btn = toggle_btn
    parent_layout.addWidget(toggle_btn)

    drawer = QFrame(card)
    drawer.setStyleSheet(
        f"QFrame {{ background-color: {p.input_bg}; border: 1px solid {p.input_border}; "
        "border-radius: 6px; }"
    )
    drawer_layout = QVBoxLayout(drawer)
    drawer_layout.setContentsMargins(10, 8, 10, 8)
    drawer_layout.setSpacing(6)

    grouped: dict[str, list[PackSubModPreview]] = {}
    for preview in previews:
        key: str = str(preview.entity_type).lower()
        if key not in (EntityType.ENTITY, EntityType.ITEM, EntityType.STRUCTURE):
            key = "other"
        grouped.setdefault(key, []).append(preview)

    for key, heading in GROUP_ORDER:
        items: Optional[list[PackSubModPreview]] = grouped.get(key)
        if not items:
            continue
        header = QLabel(f"{heading} ({len(items)})", drawer)
        header.setStyleSheet(
            f"color: {group_label_color(key)}; font-size: 11px; "
            "font-weight: bold; border: none;"
        )
        drawer_layout.addWidget(header)

        grid = QGridLayout()
        grid.setSpacing(6)
        cols: int = 3
        for idx, item in enumerate(items):
            tile = build_submod_tile(item, drawer)
            grid.addWidget(tile, idx // cols, idx % cols)
        drawer_layout.addLayout(grid)

    drawer.setVisible(False)
    card._contents_drawer = drawer
    parent_layout.addWidget(drawer)


def toggle_pack_contents(
    card: ModCardWidget, previews: list[PackSubModPreview]
) -> None:
    """Toggles visibility of the pack contents drawer and updates its chevron label."""
    if card._contents_drawer is None or card._contents_toggle_btn is None:
        return
    card._contents_expanded = not card._contents_expanded
    card._contents_drawer.setVisible(card._contents_expanded)
    summary: str = summarize_submods(previews)
    action: str = "Hide Contents" if card._contents_expanded else "View Contents"
    label: str = f"{action} ({len(previews)})"
    if summary:
        label = f"{label}  •  {summary}"
    icon: UiIcon = (
        UiIcon.CHEVRON_DOWN if card._contents_expanded else UiIcon.CHEVRON_RIGHT
    )
    card._contents_toggle_btn.setText(label)
    card._contents_toggle_btn.setIcon(
        render_glyph_pixmap(icon, size=12, color="#89dceb")
    )
