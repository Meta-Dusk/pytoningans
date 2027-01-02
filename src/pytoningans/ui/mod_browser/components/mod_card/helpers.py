"""Shared constants, thumbnail loaders, and status badges for ModCardWidget."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from pytoningans.core.constants import EntityType, VerificationStatus
from ...auth import AuthManager
from ....theme import (
    IconLabel,
    UiIcon,
    get_active_palette,
    pack_type_icon,
    render_glyph_pixmap,
)
from ...github_hosting import default_github_icon_url
from ...thumbnails import load_local_mod_thumbnail

if TYPE_CHECKING:
    from collections.abc import Callable
    from PySide6.QtGui import QPixmap
    from ....theme import ThemePalette
    from ...auth import UserProfile
    from ...models import CommunityModItem
    from ...thumbnails import PackSubModPreview

MAIN_THUMB_SIZE: int = 64
SUB_THUMB_SIZE: int = 28
GROUP_ORDER: tuple[tuple[str, str], ...] = (
    (EntityType.ENTITY, "Entities"),
    (EntityType.ITEM, "Items"),
    (EntityType.STRUCTURE, "Structures"),
    ("other", "Included"),
)
GROUP_COLORS: dict[str, str] = {
    EntityType.ENTITY: "#a6e3a1",
    EntityType.ITEM: "#f9e2af",
    EntityType.STRUCTURE: "#89dceb",
    "other": "#cba6f7",
}


_NON_CONTENT_THUMB_COLORS: dict[str, str] = {
    "ui_pack": "#38bdf8",
    "library": "#a78bfa",
    "extension": "#34d399",
}


def fallback_icon_for_type(entity_type: str, *, is_pack: bool = False) -> UiIcon:
    """Returns the fallback `UiIcon` glyph for a mod/pack type."""
    if is_pack:
        return pack_type_icon(entity_type)
    if entity_type == EntityType.STRUCTURE:
        return UiIcon.FOLDER
    if entity_type == EntityType.ITEM:
        return UiIcon.STAR
    return UiIcon.DOT


def group_label_color(entity_type: str) -> str:
    """Returns the theme-appropriate accent hex color for a pack-drawer heading."""
    p: ThemePalette = get_active_palette()
    match entity_type:
        case EntityType.ENTITY:
            return p.group_entity
        case EntityType.ITEM:
            return p.group_item
        case EntityType.STRUCTURE:
            return p.group_structure
        case _:
            return p.group_other


def summarize_submods(previews: list[PackSubModPreview]) -> str:
    """Returns a compact comma-separated count summary of pack sub-mods."""
    counts: dict[str, int] = {}
    for p in previews:
        key: str = str(p.entity_type).lower()
        counts[key] = counts.get(key, 0) + 1
    parts: list[str] = []
    labels: tuple[tuple[str, str, str], ...] = (
        (EntityType.ENTITY, "Entity", "Entities"),
        (EntityType.ITEM, "Item", "Items"),
        (EntityType.STRUCTURE, "Structure", "Structures"),
    )
    for key, singular, plural in labels:
        n: int = counts.get(key, 0)
        if n > 0:
            parts.append(f"{n} {singular if n == 1 else plural}")
    return ", ".join(parts)


def is_mod_owner(mod_item: CommunityModItem) -> bool:
    """Returns True if the currently signed-in cloud user owns `mod_item`."""
    user: Optional[UserProfile] = AuthManager.get().current_user
    if user is None or not user.id or user.id.startswith("local_"):
        return False
    return mod_item.author_id == user.id


def get_verifier_name(mod_item: CommunityModItem) -> str:
    """Resolves a human-readable display name for the admin who verified `mod_item`."""
    if mod_item.verified_by is not None:
        name: Optional[str] = AuthManager.get().get_user_name_by_uuid(
            mod_item.verified_by, fetch_remote=False
        )
        return name or f"User {mod_item.verified_by[:8]}"
    return "Unknown"


def build_verification_badge(mod_item: CommunityModItem) -> IconLabel:
    """Builds the cloud review status badge (`Verified` / `Pending` / `Rejected`)."""
    p: ThemePalette = get_active_palette()
    match mod_item.verification_status:
        case VerificationStatus.APPROVED:
            badge = IconLabel(
                "Verified",
                icon_name=UiIcon.CHECK,
                icon_size=11,
                icon_color_token="success_icon",
                spacing=4,
            )
            badge.setObjectName("BadgeSuccess")
            verified_at = (
                mod_item.verified_at[:10]
                if mod_item.verified_at is not None
                else "Unknown"
            )
            badge.setToolTip(
                f"Verified by: {get_verifier_name(mod_item)}\n"
                f"Verified at: {verified_at}"
            )
        case VerificationStatus.REJECTED:
            badge = IconLabel(
                "Rejected",
                icon_name=UiIcon.CROSS,
                icon_size=11,
                icon_color_token="warning_icon",
                spacing=4,
            )
            badge.setObjectName("BadgeWarning")
            badge.setToolTip(
                f"Rejected by: {get_verifier_name(mod_item)}\n"
                "Reason: Community review did not approve this mod."
            )
        case VerificationStatus.PENDING:
            badge = IconLabel(
                "Pending",
                icon_name=UiIcon.PENDING,
                icon_size=11,
                icon_color=p.info_icon,
                icon_color_token="info_icon",
                spacing=4,
            )
            badge.setObjectName("BadgeInfo")
            badge.setToolTip("Pending verification by an admin.")
    return badge


def build_install_status_badge(mod_item: CommunityModItem) -> IconLabel:
    """Builds the local install/update status badge for an installed mod card."""
    if mod_item.has_update:
        badge = IconLabel(
            f"Update Available (v{mod_item.version})",
            icon_name=UiIcon.UPDATE,
            icon_size=11,
            icon_color_token="info_icon",
            spacing=4,
        )
        badge.setToolTip(
            f"Installed: v{mod_item.installed_version} -> "
            f"Latest: v{mod_item.version}"
        )
        badge.setObjectName("BadgeInfo")
        return badge
    ver_display: str = mod_item.installed_version or mod_item.version
    badge = IconLabel(
        f"Installed (v{ver_display})",
        icon_name=UiIcon.CHECK,
        icon_size=11,
        icon_color_token="success_icon",
        spacing=4,
    )
    badge.setObjectName("BadgeSuccess")
    return badge


def create_thumbnail_label(
    parent: QWidget,
    mod_item: CommunityModItem,
    mods_dir: Optional[Path],
    *,
    on_remote_url: Callable[[str, QLabel], None],
) -> QLabel:
    """Creates the main square thumbnail label with local or async remote loading."""
    thumb = QLabel(parent)
    thumb.setFixedSize(MAIN_THUMB_SIZE, MAIN_THUMB_SIZE)
    thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
    p: ThemePalette = get_active_palette()
    thumb.setStyleSheet(
        f"background-color: {p.input_bg}; border: 1px solid {p.input_border}; "
        "border-radius: 8px;"
    )
    local_pix: Optional[QPixmap] = None
    if mods_dir is not None and (mod_item.is_local_only or mod_item.is_installed):
        pix: QPixmap = load_local_mod_thumbnail(
            mods_dir / mod_item.id, size=MAIN_THUMB_SIZE - 8
        )
        if not pix.isNull():
            local_pix = pix

    if local_pix is not None:
        thumb.setPixmap(local_pix)
        return thumb

    entity_key: str = str(mod_item.entity_type).lower()
    fallback_icon: UiIcon = fallback_icon_for_type(
        entity_key, is_pack=mod_item.is_pack
    )
    fallback_color: str = (
        _NON_CONTENT_THUMB_COLORS.get(entity_key, p.accent)
        if mod_item.is_pack
        else p.accent
    )
    thumb.setPixmap(render_glyph_pixmap(fallback_icon, size=26, color=fallback_color))

    icon_url: str = (
        (mod_item.icon_url or "").strip()
        or (default_github_icon_url(mod_item.repo_url) or "")
    )
    if icon_url:
        on_remote_url(icon_url, thumb)
    return thumb
