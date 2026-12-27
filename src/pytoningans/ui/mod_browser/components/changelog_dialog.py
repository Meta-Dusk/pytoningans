"""Scrollable release history / changelog dialog for community mods and packs."""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ....utils import AvatarLabel, get_main_icon
from ...mod_editor.components import CustomSizeGrip
from ...theme import get_active_palette
from ...title_bar import CustomTitleBar

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from ...theme import ThemePalette
    from ..models import CommunityModItem, ModRelease


class ChangelogDialog(QDialog):
    """Scrollable dialog displaying release history and notes for a mod or pack."""

    def __init__(
        self,
        mod_item: CommunityModItem,
        parent: Optional[QWidget] = None,
        *,
        on_creator_clicked: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.mod_item: CommunityModItem = mod_item
        self._on_creator_clicked_cb: Optional[Callable[[], None]] = on_creator_clicked

        self.setWindowTitle(f"{mod_item.name} - Changelog")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(580, 480)
        self.setMinimumSize(460, 360)

        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, f"{self.mod_item.name} - Changelog")
        root.addWidget(self.title_bar)

        body = QWidget(self)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 12)
        body_layout.setSpacing(10)

        body_layout.addWidget(self._build_summary_card(body))

        self.scroll_area = QScrollArea(body)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        list_container = QWidget(self.scroll_area)
        list_layout = QVBoxLayout(list_container)
        list_layout.setContentsMargins(0, 2, 4, 2)
        list_layout.setSpacing(8)
        list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        if self.mod_item.releases:
            for idx, release in enumerate(self.mod_item.releases):
                list_layout.addWidget(
                    self._build_release_card(release, idx=idx, parent=list_container)
                )
        else:
            empty_lbl = QLabel("No release history available.", list_container)
            empty_lbl.setObjectName("HelperText")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setContentsMargins(0, 24, 0, 24)
            list_layout.addWidget(empty_lbl)

        list_layout.addStretch()
        self.scroll_area.setWidget(list_container)
        body_layout.addWidget(self.scroll_area, stretch=1)

        footer = QHBoxLayout()
        footer.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        body_layout.addLayout(footer)

        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()

    def _build_summary_card(self, parent: QWidget) -> QFrame:
        p: ThemePalette = get_active_palette()
        card = QFrame(parent)
        card.setObjectName("ActionRow")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        name_lbl = QLabel(self.mod_item.name, card)
        name_lbl.setTextFormat(Qt.TextFormat.PlainText)
        name_lbl.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {p.text_base};"
        )
        name_lbl.setWordWrap(True)
        title_row.addWidget(name_lbl, stretch=1)

        ver_pill = QLabel(f"v{self.mod_item.version}", card)
        ver_pill.setObjectName("PillVersion")
        ver_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        title_row.addWidget(ver_pill)

        count_lbl = f"{len(self.mod_item.releases)} release(s)"
        count_pill = QLabel(count_lbl, card)
        count_pill.setStyleSheet(
            f"background-color: {p.input_bg}; color: {p.helper_text}; "
            f"border: 1px solid {p.input_border}; border-radius: 4px; "
            "padding: 2px 6px; font-size: 10px;"
        )
        count_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        title_row.addWidget(count_pill)
        layout.addLayout(title_row)

        author_row = QHBoxLayout()
        author_row.setSpacing(6)
        author_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        by_lbl = QLabel("by", card)
        by_lbl.setStyleSheet(f"color: {p.helper_text}; font-size: 11px;")
        author_row.addWidget(by_lbl)

        avatar = AvatarLabel(
            size=22,
            parent=card,
            border_color=p.dev_accent if self.mod_item.is_developer else p.accent,
            border_width=1,
            clickable=True,
        )
        avatar.setToolTip(f"View creator profile for '{self.mod_item.author}'")
        avatar.set_avatar(
            self.mod_item.resolved_avatar_url,
            initial=self.mod_item.author[:1],
        )
        avatar.clicked.connect(self._open_creator_profile)
        author_row.addWidget(avatar)

        author_btn = QPushButton(self.mod_item.author.replace("&", "&&"), card)
        author_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        author_btn.setToolTip(f"View creator profile for '{self.mod_item.author}'")
        author_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; padding: 0px; "
            f"color: {p.text_base}; font-size: 11px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {p.link_btn_text}; text-decoration: underline; }}"
        )
        author_btn.clicked.connect(self._open_creator_profile)
        author_row.addWidget(author_btn)
        author_row.addStretch()
        layout.addLayout(author_row)

        return card

    def _open_creator_profile(self) -> None:
        if self._on_creator_clicked_cb is not None:
            self._on_creator_clicked_cb()
            return
        from .creator_profile_dialog import (
            CreatorProfileDialog,
            build_creator_info_from_mod,
        )

        dlg = CreatorProfileDialog(
            build_creator_info_from_mod(self.mod_item),
            show_filter_actions=False,
            parent=self,
        )
        dlg.exec()

    def _build_release_card(
        self, release: ModRelease, *, idx: int, parent: QWidget
    ) -> QFrame:
        p: ThemePalette = get_active_palette()
        card = QFrame(parent)
        card.setObjectName("ActionRow")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(6)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        ver_lbl = QLabel(f"v{release.version}", card)
        ver_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {p.text_base};"
        )
        header.addWidget(ver_lbl)

        if idx == 0:
            latest_badge = QLabel("Latest", card)
            latest_badge.setObjectName("BadgeSuccess")
            latest_badge.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            header.addWidget(latest_badge)

        if (
            self.mod_item.is_installed
            and self.mod_item.installed_version == release.version
        ):
            inst_badge = QLabel("Installed", card)
            inst_badge.setObjectName("BadgeInfo")
            inst_badge.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            header.addWidget(inst_badge)

        header.addStretch()

        app_pill = QLabel(f"App v{release.target_app_version}", card)
        app_pill.setStyleSheet(
            f"background-color: {p.input_bg}; color: {p.helper_text}; "
            f"border: 1px solid {p.input_border}; border-radius: 4px; "
            "padding: 1px 6px; font-size: 10px;"
        )
        app_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        header.addWidget(app_pill)

        date_lbl = QLabel(release.created_at, card)
        date_lbl.setStyleSheet(f"color: {p.helper_text}; font-size: 11px;")
        header.addWidget(date_lbl)
        layout.addLayout(header)

        notes_text: str = (release.changelog or "").strip()
        notes_lbl = QLabel(
            notes_text if notes_text else "No release notes provided.", card
        )
        notes_lbl.setTextFormat(Qt.TextFormat.PlainText)
        notes_lbl.setWordWrap(True)
        notes_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        notes_lbl.setStyleSheet(
            f"color: {p.text_base if notes_text else p.helper_text}; "
            f"font-size: 12px; {'font-style: italic;' if not notes_text else ''}"
        )
        layout.addWidget(notes_lbl)

        if release.dependencies:
            deps_lbl = QLabel(
                "Requires: " + ", ".join(release.dependencies), card
            )
            deps_lbl.setWordWrap(True)
            deps_lbl.setStyleSheet(f"color: {p.helper_text}; font-size: 10px;")
            layout.addWidget(deps_lbl)

        return card

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()
