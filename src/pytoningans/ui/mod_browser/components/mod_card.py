"""
PyToNingans Mod Browser - Mod Card Component
============================================
Visual card widget rendering community mod details, thumbnails, ratings,
download stats, tags, collapsible sorted pack contents with sub-mod previews,
outdated badges, update buttons, and one-click actions.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.constants import EntityType, VerificationStatus
from pytoningans.core.mod_manager.dependencies import (
    DependencyCheckItem,
    DependencyStatus,
    InstalledModVersion,
    evaluate_dependencies,
)
from ...mod_browser.auth import AuthManager
from ...theme import (
    IconLabel,
    UiIcon,
    apply_button_icon,
    get_active_palette,
    get_themed_pixmap,
    render_glyph_pixmap,
)
from ..async_workers import track_worker
from ..github_hosting import default_github_icon_url
from ..thumbnails import (
    ImageUrlCheckResult,
    RemoteThumbnailWorker,
    load_local_mod_thumbnail,
    resolve_pack_submod_previews,
    resolve_result_pixmap,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from ...theme import ThemePalette
    from ..models import CommunityModItem
    from ...mod_browser.auth import UserProfile
    from ..thumbnails import PackSubModPreview


_MAIN_THUMB_SIZE: int = 64
_SUB_THUMB_SIZE: int = 28
_GROUP_ORDER: tuple[tuple[str, str], ...] = (
    (EntityType.ENTITY, "Entities"),
    (EntityType.ITEM, "Items"),
    (EntityType.STRUCTURE, "Structures"),
    ("other", "Included"),
)
_GROUP_COLORS: dict[str, str] = {
    EntityType.ENTITY: "#a6e3a1",
    EntityType.ITEM: "#f9e2af",
    EntityType.STRUCTURE: "#89dceb",
    "other": "#cba6f7",
}


def _fallback_icon_for_type(entity_type: str, *, is_pack: bool = False) -> UiIcon:
    if is_pack:
        return UiIcon.PACK
    if entity_type == EntityType.STRUCTURE:
        return UiIcon.FOLDER
    if entity_type == EntityType.ITEM:
        return UiIcon.STAR
    return UiIcon.DOT


def _group_label_color(entity_type: str) -> str:
    return _GROUP_COLORS.get(entity_type, "#cba6f7")


def _summarize_submods(previews: list[PackSubModPreview]) -> str:
    counts: dict[str, int] = {}
    for p in previews:
        key = str(p.entity_type).lower()
        counts[key] = counts.get(key, 0) + 1
    parts: list[str] = []
    labels: tuple[tuple[str, str, str], ...] = (
        (EntityType.ENTITY, "Entity", "Entities"),
        (EntityType.ITEM, "Item", "Items"),
        (EntityType.STRUCTURE, "Structure", "Structures"),
    )
    for key, singular, plural in labels:
        n = counts.get(key, 0)
        if n > 0:
            parts.append(f"{n} {singular if n == 1 else plural}")
    return ", ".join(parts)

# TODO: Refactor ModCardWidget into modules
class ModCardWidget(QFrame):
    """Card widget representing an individual community mod or modpack listing."""

    install_requested = Signal(object)
    uninstall_requested = Signal(object)
    update_requested = Signal(object)
    inspect_requested = Signal(object)
    rate_requested = Signal(object)
    publish_requested = Signal(object)
    unpublish_requested = Signal(object)
    dependency_clicked = Signal(str)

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
        self._contents_expanded: bool = False
        self._contents_toggle_btn: Optional[QPushButton] = None
        self._contents_drawer: Optional[QFrame] = None
        self._setup_ui()

    def _is_owner(self) -> bool:
        user: Optional[UserProfile] = AuthManager.get().current_user
        if user is None or not user.id or user.id.startswith("local_"):
            return False
        return self.mod_item.author_id == user.id

    def _get_verifier_name(self) -> str:
        if self.mod_item.verified_by is not None:
            name: Optional[str] = AuthManager.get().get_user_name_by_uuid(
                self.mod_item.verified_by, fetch_remote=False
            )
            return name or f"User {self.mod_item.verified_by[:8]}"
        return "Unknown"

    def _get_verification_badge(self) -> IconLabel:
        match self.mod_item.verification_status:
            case VerificationStatus.APPROVED:
                badge = IconLabel(
                    "Verified",
                    icon_name=UiIcon.CHECK,
                    icon_size=11,
                    icon_color="#10b981",
                    spacing=4,
                )
                badge.setObjectName("BadgeSuccess")
                verified_at = (
                    self.mod_item.verified_at[:10]
                    if self.mod_item.verified_at is not None
                    else "Unknown"
                )
                badge.setToolTip(
                    f"Verified by: {self._get_verifier_name()}\n"
                    f"Verified at: {verified_at}"
                )
            case VerificationStatus.REJECTED:
                badge = IconLabel(
                    "Rejected",
                    icon_name=UiIcon.CROSS,
                    icon_size=11,
                    icon_color="#fbbf24",
                    spacing=4,
                )
                badge.setObjectName("BadgeWarning")
                badge.setToolTip(
                    f"Rejected by: {self._get_verifier_name()}\n"
                    "Reason: Community review did not approve this mod."
                )
            case VerificationStatus.PENDING:
                badge = IconLabel(
                    "Pending",
                    icon_name=UiIcon.PENDING,
                    icon_size=11,
                    icon_color="#38bdf8",
                    spacing=4,
                )
                badge.setObjectName("BadgeInfo")
                badge.setToolTip("Pending verification by an admin.")
        return badge

    def _create_thumbnail_label(self) -> QLabel:
        thumb = QLabel(self)
        thumb.setFixedSize(_MAIN_THUMB_SIZE, _MAIN_THUMB_SIZE)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        p: ThemePalette = get_active_palette()
        thumb.setStyleSheet(
            f"background-color: {p.input_bg}; border: 1px solid {p.input_border}; "
            "border-radius: 8px;"
        )
        local_pix: Optional[QPixmap] = None
        if self.mods_dir is not None and (
            self.mod_item.is_local_only or self.mod_item.is_installed
        ):
            pix: QPixmap = load_local_mod_thumbnail(
                self.mods_dir / self.mod_item.id, size=_MAIN_THUMB_SIZE - 8
            )
            if not pix.isNull():
                local_pix = pix

        if local_pix is not None:
            thumb.setPixmap(local_pix)
            return thumb

        fallback_icon: UiIcon = _fallback_icon_for_type(
            str(self.mod_item.entity_type).lower(), is_pack=self.mod_item.is_pack
        )
        thumb.setPixmap(
            render_glyph_pixmap(fallback_icon, size=26, color="#89b4fa")
        )

        icon_url: str = (
            (self.mod_item.icon_url or "").strip()
            or (default_github_icon_url(self.mod_item.repo_url) or "")
        )
        if icon_url:
            self._start_remote_thumb(icon_url, thumb)
        return thumb

    def _start_remote_thumb(self, url: str, target_label: QLabel) -> None:
        worker = RemoteThumbnailWorker(url, size=_MAIN_THUMB_SIZE - 8, parent=None)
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
                url, _MAIN_THUMB_SIZE - 8, result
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

        self.thumb_label = self._create_thumbnail_label()
        top_row.addWidget(self.thumb_label)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(4)
        info_col.addLayout(self._build_header_row())
        info_col.addLayout(self._build_author_row())

        p: ThemePalette = get_active_palette()
        desc_label = QLabel(self.mod_item.description)
        desc_label.setWordWrap(True)
        desc_label.setStyleSheet(
            f"color: {p.text_base}; font-size: 12px; margin-top: 2px;"
        )
        info_col.addWidget(desc_label)

        if self.mod_item.tags:
            info_col.addLayout(self._build_tags_row())

        if self.mod_item.dependencies or self.mod_item.optional_dependencies:
            info_col.addLayout(self._build_dependencies_section())

        top_row.addLayout(info_col, stretch=1)
        layout.addLayout(top_row)

        if self.mod_item.is_pack and self.mod_item.contained_entities:
            self._add_pack_contents_section(layout)

        layout.addLayout(self._build_footer_row())

    def _build_header_row(self) -> QHBoxLayout:
        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)

        type_text = (
            "PACK" if self.mod_item.is_pack else
            str(self.mod_item.entity_type).upper()
        )
        type_badge = QLabel(f" {type_text} ")
        if self.mod_item.is_pack:
            type_badge.setObjectName("BadgePack")
        elif self.mod_item.entity_type == EntityType.STRUCTURE:
            type_badge.setObjectName("BadgeStructure")
        elif self.mod_item.entity_type == EntityType.ITEM:
            type_badge.setObjectName("BadgeItem")
        else:
            type_badge.setObjectName("BadgeEntity")
        header_layout.addWidget(type_badge)

        p: ThemePalette = get_active_palette()
        name_label = QLabel(self.mod_item.name)
        name_label.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {p.text_base};"
        )
        header_layout.addWidget(name_label, stretch=1)

        if self.mod_item.is_outdated:
            reasons_text = "\n• ".join(self.mod_item.outdated_reasons)
            outdated_badge = IconLabel(
                "Outdated",
                icon_name=UiIcon.WARNING,
                icon_size=11,
                icon_color="#fbbf24",
                spacing=4,
            )
            outdated_badge.setToolTip(
                f"Outdated Compatibility Warning:\n• {reasons_text}"
            )
            outdated_badge.setObjectName("BadgeWarning")
            header_layout.addWidget(outdated_badge)

        if self.mod_item.is_local_only:
            local_badge = IconLabel(
                f"Local Creation (v{self.mod_item.version})",
                icon_name=UiIcon.STAR,
                icon_size=11,
                icon_color="#cba6f7",
                spacing=4,
            )
            local_badge.setObjectName("BadgeLocal")
            header_layout.addWidget(local_badge)
        elif self.mod_item.is_installed:
            header_layout.addWidget(self._build_install_status_badge())

        if self.online_mode and not self.mod_item.is_local_only:
            header_layout.addWidget(self._get_verification_badge())
        return header_layout

    def _build_install_status_badge(self) -> IconLabel:
        if self.mod_item.has_update:
            badge = IconLabel(
                f"Update Available (v{self.mod_item.version})",
                icon_name=UiIcon.UPDATE,
                icon_size=11,
                icon_color="#38bdf8",
                spacing=4,
            )
            badge.setToolTip(
                f"Installed: v{self.mod_item.installed_version} -> "
                f"Latest: v{self.mod_item.version}"
            )
            badge.setObjectName("BadgeInfo")
            return badge
        ver_display: str = (
            self.mod_item.installed_version or self.mod_item.version
        )
        badge = IconLabel(
            f"Installed (v{ver_display})",
            icon_name=UiIcon.CHECK,
            icon_size=11,
            icon_color="#10b981",
            spacing=4,
        )
        badge.setObjectName("BadgeSuccess")
        return badge

    def _build_author_row(self) -> QHBoxLayout:
        sub_layout = QHBoxLayout()
        sub_layout.setSpacing(6)

        p: ThemePalette = get_active_palette()
        by_label = QLabel("by")
        by_label.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
        sub_layout.addWidget(by_label)

        author_label = QLabel(self.mod_item.author)
        author_label.setStyleSheet(
            f"color: {p.text_base}; font-size: 12px; font-weight: bold;"
        )
        sub_layout.addWidget(author_label)

        if self.mod_item.is_developer:
            dev_badge = IconLabel(
                "Developer",
                icon_name=UiIcon.STAR,
                icon_size=10,
                icon_color="#cba6f7",
                spacing=4,
            )
            dev_badge.setToolTip("Official PyToNingans Core Developer")
            dev_badge.setStyleSheet(
                "IconLabel { background-color: rgba(203, 166, 247, 0.25); "
                "border: 1px solid #cba6f7; border-radius: 3px; padding: 1px 5px; }"
            )
            dev_badge.set_text_style(
                "color: #cba6f7; font-size: 10px; font-weight: bold;"
            )
            sub_layout.addWidget(dev_badge)
        elif "Verified Creator" in self.mod_item.author_badges:
            verified_badge = IconLabel(
                "Verified",
                icon_name=UiIcon.CHECK,
                icon_size=10,
                icon_color="#89dceb",
                spacing=4,
            )
            verified_badge.setToolTip("Verified Community Creator")
            verified_badge.setStyleSheet(
                "IconLabel { background-color: rgba(137, 220, 235, 0.2); "
                "border: 1px solid #89dceb; border-radius: 3px; padding: 1px 5px; }"
            )
            verified_badge.set_text_style(
                "color: #89dceb; font-size: 10px; font-weight: bold;"
            )
            sub_layout.addWidget(verified_badge)

        author_gh: Optional[str] = self.mod_item.author_github
        if author_gh is not None:
            gh_wrap = QWidget()
            gh_wrap.setStyleSheet("background: transparent; border: none;")
            gh_row = QHBoxLayout(gh_wrap)
            gh_row.setContentsMargins(0, 0, 0, 0)
            gh_row.setSpacing(3)

            gh_link = QLabel(
                f"<a href='https://github.com/{author_gh}' "
                f"style='color: #89b4fa; text-decoration: none;'>{author_gh}</a>"
            )
            gh_link.setOpenExternalLinks(True)
            gh_link.setCursor(Qt.CursorShape.PointingHandCursor)
            gh_link.setToolTip(
                f"View the GitHub profile of '{author_gh}' in your default browser"
            )
            gh_link.setStyleSheet("font-size: 11px;")
            gh_row.addWidget(gh_link)

            gh_arrow = QLabel()
            gh_arrow.setPixmap(
                get_themed_pixmap(UiIcon.EXTERNAL_LINK, size=10, color="#89b4fa")
            )
            gh_arrow.setToolTip(
                f"View the GitHub profile of '{author_gh}' in your default browser"
            )
            gh_arrow.setStyleSheet("background: transparent; border: none;")
            gh_row.addWidget(gh_arrow)

            sub_layout.addWidget(gh_wrap)

        sub_type: str = " • Local Draft" if self.mod_item.is_local_only else ""
        meta_label = QLabel(
            f"• v{self.mod_item.version} • {self.mod_item.formatted_size}{sub_type}"
        )
        meta_label.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
        sub_layout.addWidget(meta_label)
        sub_layout.addStretch()
        return sub_layout

    def _build_tags_row(self) -> QHBoxLayout:
        tags_layout = QHBoxLayout()
        tags_layout.setSpacing(5)
        p: ThemePalette = get_active_palette()
        for tag in self.mod_item.tags[:6]:
            chip = QLabel(f"#{tag}")
            chip.setStyleSheet(
                f"background-color: {p.action_row_bg}; color: {p.helper_text}; "
                f"border: 1px solid {p.action_row_border}; border-radius: 4px; "
                "padding: 1px 6px; font-size: 10px;"
            )
            tags_layout.addWidget(chip)
        tags_layout.addStretch()
        return tags_layout

    def _create_dependency_pill(
        self, item: DependencyCheckItem, *, is_optional: bool
    ) -> QPushButton:
        if item.status == DependencyStatus.SATISFIED:
            color_hex = "#10b981"
            bg_rgba = "rgba(16, 185, 129, 0.16)"
            icon = UiIcon.CHECK
        elif is_optional:
            color_hex = "#89b4fa" if item.status == DependencyStatus.MISSING else "#fbbf24"
            bg_rgba = (
                "rgba(137, 180, 250, 0.14)"
                if item.status == DependencyStatus.MISSING
                else "rgba(251, 191, 36, 0.16)"
            )
            icon = UiIcon.DOT
        elif item.status == DependencyStatus.VERSION_MISMATCH:
            color_hex = "#fb923c"
            bg_rgba = "rgba(251, 146, 60, 0.16)"
            icon = UiIcon.WARNING
        elif item.status == DependencyStatus.DISABLED:
            color_hex = "#fbbf24"
            bg_rgba = "rgba(251, 191, 36, 0.16)"
            icon = UiIcon.WARNING
        else:
            color_hex = "#f87171"
            bg_rgba = "rgba(248, 113, 113, 0.16)"
            icon = UiIcon.CROSS

        pill = QPushButton(item.spec.formatted, self)
        pill.setCursor(Qt.CursorShape.PointingHandCursor)
        pill.setIcon(render_glyph_pixmap(icon, size=10, color=color_hex))
        pill.setStyleSheet(
            f"QPushButton {{ background-color: {bg_rgba}; color: {color_hex}; "
            f"border: 1px solid {color_hex}; border-radius: 4px; "
            "padding: 1px 6px; font-size: 10px; font-weight: bold; }"
            f"QPushButton:hover {{ background-color: {color_hex}; color: #11111b; }}"
        )
        kind_text: str = "Optional" if is_optional else "Required"
        pill.setToolTip(
            f"{kind_text}: {item.spec.formatted}\n{item.reason}\n"
            "Click to search for this mod in the catalog."
        )
        target_id: str = item.spec.mod_id or item.spec.raw
        pill.clicked.connect(
            lambda _checked=False, mid=target_id: self.dependency_clicked.emit(mid)
        )
        return pill

    def _build_dependencies_section(self) -> QVBoxLayout:
        sec_layout = QVBoxLayout()
        sec_layout.setContentsMargins(0, 2, 0, 0)
        sec_layout.setSpacing(4)

        report = evaluate_dependencies(
            self.mod_item.dependencies,
            self.mod_item.optional_dependencies,
            self._installed_versions,
            check_enabled=True,
        )
        p: ThemePalette = get_active_palette()
        max_cols: int = 3

        for label_text, items, is_opt in (
            ("Required:", report.required, False),
            ("Optional:", report.optional, True),
        ):
            if not items:
                continue
            row_layout = QHBoxLayout()
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)

            heading = QLabel(label_text, self)
            heading.setStyleSheet(
                f"color: {p.helper_text}; font-size: 10px; font-weight: bold;"
            )
            heading.setAlignment(
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
            )
            row_layout.addWidget(heading)

            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(5)
            grid.setVerticalSpacing(4)
            for idx, dep_item in enumerate(items):
                pill = self._create_dependency_pill(dep_item, is_optional=is_opt)
                grid.addWidget(pill, idx // max_cols, idx % max_cols)
            row_layout.addLayout(grid)
            row_layout.addStretch()
            sec_layout.addLayout(row_layout)

        return sec_layout

    def _add_pack_contents_section(self, parent_layout: QVBoxLayout) -> None:
        previews: list[PackSubModPreview] = resolve_pack_submod_previews(
            self.mod_item, self.mods_dir
        )
        if not previews:
            return

        summary: str = _summarize_submods(previews)
        base_label: str = f"View Contents ({len(previews)})"
        if summary:
            base_label = f"{base_label}  •  {summary}"

        p: ThemePalette = get_active_palette()
        toggle_btn = QPushButton(base_label, self)
        toggle_btn.setStyleSheet(
            f"QPushButton {{ text-align: left; background-color: {p.input_bg}; "
            f"color: {p.accent}; border: 1px solid {p.input_border}; border-radius: 5px; "
            "padding: 4px 10px; font-size: 11px; }"
            f"QPushButton:hover {{ background-color: {p.btn_hover_bg}; }}"
        )
        toggle_btn.setIcon(
            render_glyph_pixmap(UiIcon.CHEVRON_RIGHT, size=12, color=p.accent)
        )
        toggle_btn.clicked.connect(lambda: self._toggle_pack_contents(previews))
        self._contents_toggle_btn = toggle_btn
        parent_layout.addWidget(toggle_btn)

        drawer = QFrame(self)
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

        for key, heading in _GROUP_ORDER:
            items: Optional[list[PackSubModPreview]] = grouped.get(key)
            if not items:
                continue
            header = QLabel(f"{heading} ({len(items)})", drawer)
            header.setStyleSheet(
                f"color: {_group_label_color(key)}; font-size: 11px; "
                "font-weight: bold; border: none;"
            )
            drawer_layout.addWidget(header)

            grid = QGridLayout()
            grid.setSpacing(6)
            cols: int = 3
            for idx, item in enumerate(items):
                tile = self._build_submod_tile(item, drawer)
                grid.addWidget(tile, idx // cols, idx % cols)
            drawer_layout.addLayout(grid)

        drawer.setVisible(False)
        self._contents_drawer = drawer
        parent_layout.addWidget(drawer)

    def _build_submod_tile(
        self, preview: PackSubModPreview, parent: QWidget
    ) -> QFrame:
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
        icon_lbl.setFixedSize(_SUB_THUMB_SIZE, _SUB_THUMB_SIZE)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        pix: Optional[QPixmap] = (
            load_local_mod_thumbnail(preview.folder_path, size=_SUB_THUMB_SIZE)
            if preview.folder_path is not None
            else None
        )
        if pix is not None and not pix.isNull():
            icon_lbl.setPixmap(pix)
        else:
            fallback = _fallback_icon_for_type(str(preview.entity_type).lower())
            icon_lbl.setPixmap(
                render_glyph_pixmap(
                    fallback,
                    size=14,
                    color=_group_label_color(str(preview.entity_type).lower()),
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

    def _toggle_pack_contents(self, previews: list[PackSubModPreview]) -> None:
        if self._contents_drawer is None or self._contents_toggle_btn is None:
            return
        self._contents_expanded = not self._contents_expanded
        self._contents_drawer.setVisible(self._contents_expanded)
        summary: str = _summarize_submods(previews)
        action: str = "Hide Contents" if self._contents_expanded else "View Contents"
        label: str = f"{action} ({len(previews)})"
        if summary:
            label = f"{label}  •  {summary}"
        icon: UiIcon = (
            UiIcon.CHEVRON_DOWN if self._contents_expanded else UiIcon.CHEVRON_RIGHT
        )
        self._contents_toggle_btn.setText(label)
        self._contents_toggle_btn.setIcon(
            render_glyph_pixmap(icon, size=12, color="#89dceb")
        )

    def _build_footer_row(self) -> QHBoxLayout:
        footer_layout = QHBoxLayout()
        footer_layout.setSpacing(10)

        if self.mod_item.is_local_only:
            draft_lbl = QLabel("Local Workspace")
            draft_lbl.setStyleSheet(
                "color: #cba6f7; font-size: 11px; font-style: italic;"
            )
            footer_layout.addWidget(draft_lbl)
            footer_layout.addStretch()

            inspect_btn = QPushButton("Inspect")
            inspect_btn.setToolTip(
                "View files and run AST security audit on this local mod"
            )
            inspect_btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            inspect_btn.clicked.connect(
                lambda: self.inspect_requested.emit(self.mod_item)
            )
            footer_layout.addWidget(inspect_btn)

            pub_btn = QPushButton("Publish to Community", self)
            pub_btn.setObjectName("SuccessBtn")
            pub_btn.setToolTip(
                f"Package and publish '{self.mod_item.name}' to the community catalog"
            )
            pub_btn.setStyleSheet(
                "padding: 4px 12px; font-size: 11px; font-weight: bold;"
            )
            pub_btn.clicked.connect(
                lambda: self.publish_requested.emit(self.mod_item)
            )
            footer_layout.addWidget(pub_btn)
            pub_btn.setVisible(self.online_mode)
            return footer_layout

        rating_lbl = IconLabel(
            self.mod_item.formatted_rating,
            icon_name=UiIcon.STAR,
            icon_size=12,
            icon_color="#f9e2af",
            spacing=4,
        )
        rating_lbl.set_text_style(
            "color: #f9e2af; font-weight: bold; font-size: 12px;"
        )
        footer_layout.addWidget(rating_lbl)

        p: ThemePalette = get_active_palette()
        dl_lbl = IconLabel(
            str(self.mod_item.downloads),
            icon_name=UiIcon.DOWNLOAD,
            icon_size=12,
            icon_color=p.helper_text,
            spacing=4,
        )
        dl_lbl.set_text_style(f"color: {p.helper_text}; font-size: 12px;")
        footer_layout.addWidget(dl_lbl)
        footer_layout.addStretch()

        if self.mod_item.releases:
            changelog_btn = QPushButton("Changelog")
            changelog_btn.setToolTip("View version history and release notes")
            changelog_btn.setStyleSheet(
                f"padding: 4px 8px; font-size: 11px; color: {p.helper_text};"
            )
            changelog_btn.clicked.connect(self._show_changelog)
            footer_layout.addWidget(changelog_btn)

        rate_btn = QPushButton("Rate", self)
        rate_btn.setToolTip(
            f"Submit a rating (1.0-10.0) for {self.mod_item.name}"
        )
        rate_btn.setStyleSheet("padding: 4px 8px; font-size: 11px;")
        rate_btn.clicked.connect(lambda: self.rate_requested.emit(self.mod_item))
        footer_layout.addWidget(rate_btn)
        rate_btn.setVisible(self.online_mode)

        repo_url: str = (self.mod_item.repo_url or "").strip()
        if repo_url.startswith("https://github.com/"):
            gh_btn = QPushButton("GitHub")
            apply_button_icon(gh_btn, UiIcon.EXTERNAL_LINK, size=11)
            gh_btn.setToolTip("Open source repository on GitHub")
            gh_btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            gh_btn.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl(repo_url))
            )
            footer_layout.addWidget(gh_btn)

        if self.mod_item.is_installed:
            inspect_btn = QPushButton("Inspect")
            inspect_btn.setToolTip(
                "View local files, source code, and run AST security audit"
            )
            inspect_btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            inspect_btn.clicked.connect(
                lambda: self.inspect_requested.emit(self.mod_item)
            )
            footer_layout.addWidget(inspect_btn)

        if self.mod_item.is_installed:
            if self.mod_item.has_update:
                update_btn = QPushButton(f"Update (v{self.mod_item.version})")
                update_btn.setToolTip(
                    f"Upgrade to version {self.mod_item.version}"
                )
                update_btn.setObjectName("InfoBtn")
                update_btn.clicked.connect(
                    lambda: self.update_requested.emit(self.mod_item)
                )
                footer_layout.addWidget(update_btn)

            uninstall_btn = QPushButton("Uninstall")
            uninstall_btn.setObjectName("DangerBtn")
            uninstall_btn.clicked.connect(
                lambda: self.uninstall_requested.emit(self.mod_item)
            )
            footer_layout.addWidget(uninstall_btn)
        else:
            install_btn = QPushButton("Install")
            install_btn.setObjectName("SuccessBtn")
            install_btn.clicked.connect(
                lambda: self.install_requested.emit(self.mod_item)
            )
            footer_layout.addWidget(install_btn)

        if self._is_owner():
            unpub_btn = QPushButton("Unpublish")
            unpub_btn.setObjectName("DangerBtn")
            unpub_btn.setToolTip(
                f"Remove '{self.mod_item.name}' from the community catalog"
            )
            unpub_btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            unpub_btn.clicked.connect(
                lambda: self.unpublish_requested.emit(self.mod_item)
            )
            footer_layout.addWidget(unpub_btn)

        return footer_layout

    def _show_changelog(self) -> None:
        lines: list[str] = [f"<b>Release History for {self.mod_item.name}</b><br>"]
        for r in self.mod_item.releases:
            lines.append(
                f"<b>Version {r.version}</b> ({r.created_at}):<br>• {r.changelog}<br>"
            )
        QMessageBox.information(
            self, f"{self.mod_item.name} - Changelog", "<br>".join(lines)
        )
