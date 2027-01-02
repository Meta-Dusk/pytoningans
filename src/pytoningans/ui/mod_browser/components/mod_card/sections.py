"""Header, author, tags, dependency pills, and footer sections for ModCardWidget."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from pytoningans.core.constants import EntityType
from pytoningans.core.mod_manager.dependencies import (
    DependencyCheckItem,
    DependencyStatus,
    evaluate_dependencies,
)
from pytoningans.core.validation import classify_mod_size
from pytoningans.utils import AvatarLabel
from ....theme import (
    IconLabel,
    UiIcon,
    apply_button_icon,
    get_active_palette,
    render_glyph_pixmap,
)
from .helpers import (
    build_install_status_badge,
    build_verification_badge,
    is_mod_owner,
)
from ...auth import AuthManager

if TYPE_CHECKING:
    from ....theme import ThemePalette
    from .card import ModCardWidget
    from ...models import CommunityModItem


def build_header_row(card: ModCardWidget) -> QHBoxLayout:
    """Builds the card title row with type, outdated, install, and review badges."""
    header_layout = QHBoxLayout()
    header_layout.setSpacing(8)

    item: CommunityModItem = card.mod_item
    if item.is_pack:
        pack_badge_map: dict[str, tuple[str, str]] = {
            "ui_pack": ("UI PACK", "BadgeUiPack"),
            "library": ("LIBRARY", "BadgeLibrary"),
            "extension": ("EXTENSION", "BadgeExtension"),
        }
        type_text, badge_obj_name = pack_badge_map.get(
            str(item.entity_type).lower(), ("PACK", "BadgePack")
        )
        type_badge = QLabel(f" {type_text} ")
        type_badge.setObjectName(badge_obj_name)
    else:
        type_text = str(item.entity_type).upper()
        type_badge = QLabel(f" {type_text} ")
        if item.entity_type == EntityType.STRUCTURE:
            type_badge.setObjectName("BadgeStructure")
        elif item.entity_type == EntityType.ITEM:
            type_badge.setObjectName("BadgeItem")
        else:
            type_badge.setObjectName("BadgeEntity")
    header_layout.addWidget(type_badge)

    p: ThemePalette = get_active_palette()
    name_label = QLabel(item.name)
    name_label.setTextFormat(Qt.TextFormat.PlainText)
    name_label.setStyleSheet(
        f"font-size: 14px; font-weight: bold; color: {p.text_base};"
    )
    header_layout.addWidget(name_label, stretch=1)

    if item.is_outdated:
        reasons_text: str = "\n• ".join(item.outdated_reasons)
        outdated_badge = IconLabel(
            "Outdated",
            icon_name=UiIcon.WARNING,
            icon_size=11,
            icon_color_token="warning_icon",
            spacing=4,
        )
        outdated_badge.setToolTip(
            f"Outdated Compatibility Warning:\n• {reasons_text}"
        )
        outdated_badge.setObjectName("BadgeWarning")
        header_layout.addWidget(outdated_badge)

    if item.is_local_only:
        local_badge = IconLabel(
            f"Local Creation (v{item.version})",
            icon_name=UiIcon.STAR,
            icon_size=11,
            icon_color_token="dev_accent",
            spacing=4,
        )
        local_badge.setObjectName("BadgeLocal")
        header_layout.addWidget(local_badge)
    elif item.is_installed:
        header_layout.addWidget(build_install_status_badge(item))

    if card.online_mode and not item.is_local_only:
        header_layout.addWidget(build_verification_badge(item))
    return header_layout


def build_author_row(card: ModCardWidget) -> QHBoxLayout:
    """Builds the author attribution row with clickable avatar/name, badge, and size."""
    sub_layout = QHBoxLayout()
    sub_layout.setSpacing(6)
    sub_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

    item = card.mod_item
    p: ThemePalette = get_active_palette()

    by_label = QLabel("by")
    by_label.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
    sub_layout.addWidget(by_label)

    avatar = AvatarLabel(
        size=20,
        parent=card,
        border_color=p.dev_accent if item.is_developer else p.accent,
        border_width=1,
        clickable=True,
    )
    avatar.setToolTip(f"View creator profile for '{item.author}'")
    avatar.set_avatar(item.resolved_avatar_url, initial=item.author[:1])
    avatar.clicked.connect(lambda: card.creator_clicked.emit(item))
    sub_layout.addWidget(avatar)

    author_btn = QPushButton(item.author.replace("&", "&&"), card)
    author_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    author_btn.setToolTip(f"View creator profile for '{item.author}'")
    author_btn.setStyleSheet(
        f"QPushButton {{ background: transparent; border: none; padding: 0px; "
        f"color: {p.text_base}; font-size: 12px; font-weight: bold; }}"
        f"QPushButton:hover {{ color: {p.link_btn_text}; text-decoration: underline; }}"
    )
    author_btn.clicked.connect(lambda: card.creator_clicked.emit(item))
    sub_layout.addWidget(author_btn)

    if item.is_developer:
        dev_badge = IconLabel(
            "Developer",
            icon_name=UiIcon.STAR,
            icon_size=10,
            icon_color_token="dev_accent",
            spacing=4,
        )
        dev_badge.setToolTip("Official PyToNingans Core Developer")
        dev_badge.setStyleSheet(
            f"IconLabel {{ background-color: {p.dev_bg}; "
            f"border: 1px solid {p.dev_accent}; border-radius: 3px; padding: 1px 5px; }}"
        )
        dev_badge.set_text_style(
            f"color: {p.dev_accent}; font-size: 10px; font-weight: bold;"
        )
        sub_layout.addWidget(dev_badge)
    elif "Verified Creator" in item.author_badges:
        verified_badge = IconLabel(
            "Verified",
            icon_name=UiIcon.CHECK,
            icon_size=10,
            icon_color_token="verified_accent",
            spacing=4,
        )
        verified_badge.setToolTip("Verified Community Creator")
        verified_badge.setStyleSheet(
            f"IconLabel {{ background-color: {p.verified_bg}; "
            f"border: 1px solid {p.verified_accent}; border-radius: 3px; padding: 1px 5px; }}"
        )
        verified_badge.set_text_style(
            f"color: {p.verified_accent}; font-size: 10px; font-weight: bold;"
        )
        sub_layout.addWidget(verified_badge)

    ver_label = QLabel(f"• v{item.version} •")
    ver_label.setTextFormat(Qt.TextFormat.PlainText)
    ver_label.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
    sub_layout.addWidget(ver_label)

    size_tier = classify_mod_size(item.size_bytes)
    size_label = QLabel(item.formatted_size)
    size_label.setTextFormat(Qt.TextFormat.PlainText)
    if size_tier == "large":
        size_label.setStyleSheet(
            f"color: {p.danger_icon}; font-size: 12px; font-weight: bold;"
        )
        size_label.setToolTip(
            f"Very large package ({item.formatted_size}) — significantly larger "
            "than typical mods/modpacks."
        )
    elif size_tier == "warn":
        size_label.setStyleSheet(
            f"color: {p.warning_icon}; font-size: 12px; font-weight: bold;"
        )
        size_label.setToolTip(
            f"Large package ({item.formatted_size}). May take longer to download."
        )
    else:
        size_label.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
    sub_layout.addWidget(size_label)

    if item.is_local_only:
        draft_meta = QLabel("• Local Draft")
        draft_meta.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
        sub_layout.addWidget(draft_meta)

    sub_layout.addStretch()
    return sub_layout


def build_tags_row(card: ModCardWidget) -> QHBoxLayout:
    """Builds the horizontal row of tag chips."""
    tags_layout = QHBoxLayout()
    tags_layout.setSpacing(5)
    p: ThemePalette = get_active_palette()
    for tag in card.mod_item.tags[:6]:
        chip = QLabel(f"#{tag}")
        chip.setTextFormat(Qt.TextFormat.PlainText)
        chip.setStyleSheet(
            f"background-color: {p.action_row_bg}; color: {p.helper_text}; "
            f"border: 1px solid {p.action_row_border}; border-radius: 4px; "
            "padding: 1px 6px; font-size: 10px;"
        )
        tags_layout.addWidget(chip)
    tags_layout.addStretch()
    return tags_layout


def create_dependency_pill(
    card: ModCardWidget, item: DependencyCheckItem, *, is_optional: bool
) -> QPushButton:
    """Creates a color-coded clickable dependency pill button."""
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

    pill = QPushButton(item.spec.formatted, card)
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
        lambda _checked=False, mid=target_id: card.dependency_clicked.emit(mid)
    )
    return pill


def build_dependencies_section(card: ModCardWidget) -> QVBoxLayout:
    """Builds the Required / Optional dependency pill grids."""
    sec_layout = QVBoxLayout()
    sec_layout.setContentsMargins(0, 2, 0, 0)
    sec_layout.setSpacing(4)

    report = evaluate_dependencies(
        card.mod_item.dependencies,
        card.mod_item.optional_dependencies,
        card._installed_versions,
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

        heading = QLabel(label_text, card)
        heading.setStyleSheet(
            f"color: {p.helper_text}; font-size: 10px; font-weight: bold;"
        )
        heading.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        row_layout.addWidget(heading)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(4)
        for idx, dep_item in enumerate(items):
            pill = create_dependency_pill(card, dep_item, is_optional=is_opt)
            grid.addWidget(pill, idx // max_cols, idx % max_cols)
        row_layout.addLayout(grid)
        row_layout.addStretch()
        sec_layout.addLayout(row_layout)

    return sec_layout


def _make_card_icon_btn(
    card: ModCardWidget,
    icon: UiIcon,
    tooltip: str,
    *,
    danger: bool = False,
    color: Optional[str] = None,
    color_token: Optional[str] = None,
) -> QPushButton:
    """Creates a compact 28x28 icon-only footer button with a clear tooltip."""
    btn = QPushButton(card)
    btn.setFixedSize(28, 28)
    btn.setObjectName("CardDangerIconBtn" if danger else "CardIconBtn")
    btn.setToolTip(tooltip)
    apply_button_icon(btn, icon, size=13, color=color, color_token=color_token)
    return btn


def build_footer_row(card: ModCardWidget) -> QHBoxLayout:
    """Builds the bottom card bar with stats, icon actions, and primary CTAs."""
    footer_layout = QHBoxLayout()
    footer_layout.setSpacing(6)
    item: CommunityModItem = card.mod_item
    p: ThemePalette = get_active_palette()

    if item.is_local_only:
        draft_lbl = QLabel("Local Workspace")
        draft_lbl.setStyleSheet(
            f"color: {p.dev_accent}; font-size: 11px; font-style: italic;"
        )
        footer_layout.addWidget(draft_lbl)
        footer_layout.addStretch()

        inspect_btn = _make_card_icon_btn(
            card,
            UiIcon.SHIELD,
            "Inspect Local Files and Run AST Security Audit",
        )
        inspect_btn.clicked.connect(lambda: card.inspect_requested.emit(item))
        footer_layout.addWidget(inspect_btn)

        auth_mgr: AuthManager = AuthManager.get()
        signed_user = auth_mgr.current_user
        is_cloud_user: bool = auth_mgr.is_signed_in_account and signed_user is not None
        needs_link: bool = (not item.author_id) or (
            is_cloud_user and
            signed_user is not None and
            (
                item.author_id != signed_user.id or
                item.author != signed_user.username
            )
        )
        if needs_link:
            link_btn = QPushButton("Link Account", card)
            link_btn.setObjectName("CompactSecondaryBtn")
            apply_button_icon(
                link_btn, UiIcon.SHIELD, size=12, color_token="text_base"
            )
            link_btn.setToolTip(
                f"Attach your verified online account to '{item.name}' so its "
                "author profile redirects to your account."
            )
            link_btn.clicked.connect(
                lambda: card.link_account_requested.emit(item)
            )
            footer_layout.addWidget(link_btn)

        pub_btn = QPushButton("Publish", card)
        pub_btn.setObjectName("SuccessBtn")
        apply_button_icon(
            pub_btn, UiIcon.CLOUD, size=12, color_token="success_btn_text"
        )
        pub_btn.setToolTip(f"Publish '{item.name}' to Community")
        pub_btn.setStyleSheet(
            "padding: 4px 12px; font-size: 11px; font-weight: bold;"
        )
        pub_btn.clicked.connect(lambda: card.publish_requested.emit(item))
        footer_layout.addWidget(pub_btn)
        pub_btn.setVisible(card.online_mode)
        return footer_layout

    rating_text: str = (
        "New" if item.rating_count == 0 else f"{item.rating:.1f} ({item.rating_count})"
    )
    rating_lbl = IconLabel(
        rating_text,
        icon_name=UiIcon.STAR,
        icon_size=12,
        icon_color_token="star_color",
        spacing=4,
    )
    rating_lbl.setToolTip(
        "No ratings yet"
        if item.rating_count == 0
        else f"Average rating: {item.rating:.1f}/10.0 ({item.rating_count} vote(s))"
    )
    rating_lbl.set_text_style(
        f"color: {p.star_color}; font-weight: bold; font-size: 12px;"
    )
    footer_layout.addWidget(rating_lbl)

    dl_lbl = IconLabel(
        str(item.downloads),
        icon_name=UiIcon.DOWNLOAD,
        icon_size=12,
        icon_color_token="helper_text",
        spacing=4,
    )
    dl_lbl.setToolTip(f"{item.downloads} download(s)")
    dl_lbl.set_text_style(f"color: {p.helper_text}; font-size: 12px;")
    footer_layout.addWidget(dl_lbl)
    footer_layout.addStretch()

    if item.releases:
        changelog_btn = _make_card_icon_btn(
            card,
            UiIcon.FILE_TEXT,
            f"View Changelog ({len(item.releases)} release(s))",
        )
        changelog_btn.clicked.connect(card._show_changelog)
        footer_layout.addWidget(changelog_btn)

    rate_btn = _make_card_icon_btn(
        card,
        UiIcon.STAR_EMPTY,
        f"Rate '{item.name}' (1.0-10.0)",
    )
    rate_btn.clicked.connect(lambda: card.rate_requested.emit(item))
    footer_layout.addWidget(rate_btn)
    rate_btn.setVisible(card.online_mode)

    repo_url: str = (item.repo_url or "").strip()
    if repo_url.startswith("https://github.com/"):
        gh_btn = _make_card_icon_btn(
            card,
            UiIcon.EXTERNAL_LINK,
            "Open GitHub Repository",
        )
        gh_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(repo_url)))
        footer_layout.addWidget(gh_btn)

    if item.is_installed:
        inspect_btn = _make_card_icon_btn(
            card,
            UiIcon.SHIELD,
            "Inspect Local Files and Run AST Security Audit",
        )
        inspect_btn.clicked.connect(lambda: card.inspect_requested.emit(item))
        footer_layout.addWidget(inspect_btn)

        if item.has_update:
            update_btn = QPushButton("Update", card)
            apply_button_icon(
                update_btn, UiIcon.UPDATE, size=12, color_token="info_btn_text"
            )
            update_btn.setToolTip(f"Update to v{item.version}")
            update_btn.setObjectName("InfoBtn")
            update_btn.clicked.connect(lambda: card.update_requested.emit(item))
            footer_layout.addWidget(update_btn)

        uninstall_btn = _make_card_icon_btn(
            card,
            UiIcon.TRASH,
            f"Uninstall '{item.name}' locally",
            danger=True,
            color_token="danger_icon",
        )
        uninstall_btn.clicked.connect(lambda: card.uninstall_requested.emit(item))
        footer_layout.addWidget(uninstall_btn)
    else:
        install_btn = QPushButton("Install", card)
        apply_button_icon(
            install_btn, UiIcon.DOWNLOAD, size=12, color_token="success_btn_text"
        )
        install_btn.setObjectName("SuccessBtn")
        install_btn.setToolTip(f"Download and install '{item.name}' (v{item.version})")
        install_btn.clicked.connect(lambda: card.install_requested.emit(item))
        footer_layout.addWidget(install_btn)

    if is_mod_owner(item):
        unpub_btn = _make_card_icon_btn(
            card,
            UiIcon.CROSS,
            f"Unpublish '{item.name}' from Community Catalog",
            danger=True,
            color_token="danger_icon",
        )
        unpub_btn.clicked.connect(lambda: card.unpublish_requested.emit(item))
        footer_layout.addWidget(unpub_btn)

    return footer_layout
