"""Collapsible pack contents and optional banner preview drawer for ModCardWidget."""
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
from shiboken6 import isValid

from pytoningans.core.constants import EntityType
from ....theme import UiIcon, get_active_palette, render_glyph_pixmap
from ...async_workers import track_worker
from ...thumbnails import (
    ImageUrlCheckResult,
    RemoteThumbnailWorker,
    load_local_mod_banner,
    load_local_mod_thumbnail,
    resolve_pack_submod_previews,
    resolve_result_pixmap,
)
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

_BANNER_MAX_WIDTH: int = 760
_BANNER_MAX_HEIGHT: int = 160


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


def _drawer_toggle_label(
    previews: list[PackSubModPreview],
    *,
    has_banner: bool,
    expanded: bool,
) -> str:
    if not previews and has_banner:
        return "Hide Banner Preview" if expanded else "View Banner Preview"
    summary: str = summarize_submods(previews)
    action: str = "Hide Contents" if expanded else "View Contents"
    label: str = f"{action} ({len(previews)})"
    if summary:
        label = f"{label}  •  {summary}"
    if has_banner:
        label = f"{label}  •  Banner"
    return label


def _load_banner_lazy(card: ModCardWidget) -> None:
    """Loads the drawer's banner preview once on first expand."""
    if card._banner_loaded or card._banner_label is None:
        return
    card._banner_loaded = True
    banner_lbl: QLabel = card._banner_label

    if card._banner_local_path is not None and card.mods_dir is not None:
        pix: QPixmap = load_local_mod_banner(
            card.mods_dir / card.mod_item.id,
            max_width=_BANNER_MAX_WIDTH,
            max_height=_BANNER_MAX_HEIGHT,
        )
        if not pix.isNull():
            banner_lbl.setPixmap(pix)
            banner_lbl.setVisible(True)
            return

    remote_url: str = card._banner_remote_url
    if not remote_url:
        banner_lbl.setVisible(False)
        return

    banner_lbl.setText("Loading banner preview...")
    banner_lbl.setVisible(True)
    worker = RemoteThumbnailWorker(
        remote_url,
        size=_BANNER_MAX_WIDTH,
        max_height=_BANNER_MAX_HEIGHT,
        parent=None,
    )
    card._banner_worker = worker
    track_worker(worker)

    def _on_loaded(result: object) -> None:
        if (
            not isValid(card) or
            not isValid(banner_lbl) or
            not isinstance(result, ImageUrlCheckResult)
        ):
            return
        pix_remote: Optional[QPixmap] = resolve_result_pixmap(
            remote_url,
            _BANNER_MAX_WIDTH,
            result,
            max_height=_BANNER_MAX_HEIGHT,
        )
        if pix_remote is not None and not pix_remote.isNull():
            banner_lbl.setText("")
            banner_lbl.setPixmap(pix_remote)
            banner_lbl.setVisible(True)
        else:
            banner_lbl.setVisible(False)

    def _on_finished() -> None:
        if isValid(card) and card._banner_worker is worker:
            card._banner_worker = None

    worker.result_ready.connect(_on_loaded)
    worker.finished.connect(_on_finished)
    worker.start()


def add_pack_contents_section(
    card: ModCardWidget, parent_layout: QVBoxLayout
) -> None:
    """Adds a collapsible drawer with optional banner preview and pack sub-mod tiles."""
    previews: list[PackSubModPreview] = (
        resolve_pack_submod_previews(card.mod_item, card.mods_dir)
        if card.mod_item.is_pack and card.mod_item.contained_entities
        else []
    )
    has_banner: bool = (
        card._banner_local_path is not None or bool(card._banner_remote_url)
    )
    if not previews and not has_banner:
        return

    p: ThemePalette = get_active_palette()
    base_label: str = _drawer_toggle_label(
        previews, has_banner=has_banner, expanded=False
    )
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
    toggle_btn.clicked.connect(
        lambda: toggle_pack_contents(card, previews, has_banner=has_banner)
    )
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

    if has_banner:
        banner_lbl = QLabel(drawer)
        banner_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner_lbl.setMaximumHeight(_BANNER_MAX_HEIGHT)
        banner_lbl.setStyleSheet(
            f"QLabel {{ background-color: {p.action_row_bg}; "
            f"border: 1px solid {p.action_row_border}; border-radius: 6px; "
            f"color: {p.helper_text}; font-size: 11px; padding: 4px; }}"
        )
        banner_lbl.setVisible(False)
        card._banner_label = banner_lbl
        drawer_layout.addWidget(banner_lbl)

    if previews:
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
    card: ModCardWidget,
    previews: list[PackSubModPreview],
    *,
    has_banner: bool = False,
) -> None:
    """Toggles visibility of the drawer, lazy-loads banner, and updates chevron."""
    if card._contents_drawer is None or card._contents_toggle_btn is None:
        return
    card._contents_expanded = not card._contents_expanded
    card._contents_drawer.setVisible(card._contents_expanded)
    if card._contents_expanded and has_banner:
        _load_banner_lazy(card)

    p: ThemePalette = get_active_palette()
    label: str = _drawer_toggle_label(
        previews, has_banner=has_banner, expanded=card._contents_expanded
    )
    icon: UiIcon = (
        UiIcon.CHEVRON_DOWN if card._contents_expanded else UiIcon.CHEVRON_RIGHT
    )
    card._contents_toggle_btn.setText(label)
    card._contents_toggle_btn.setIcon(
        render_glyph_pixmap(icon, size=12, color=p.accent)
    )
