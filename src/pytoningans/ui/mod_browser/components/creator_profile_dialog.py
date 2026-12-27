"""Public Creator Profile viewer dialog for mods, packs, and collections."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ....core.validation import sanitize_github_username
from ....utils import AvatarLabel, formatted_size, get_main_icon
from ...mod_editor.components import CustomSizeGrip
from ...theme import IconLabel, UiIcon, apply_button_icon, get_active_palette
from ...title_bar import CustomTitleBar
from ..async_workers import track_worker
from ..auth import AuthManager
from ..models import resolve_author_avatar_source

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from ...theme import ThemePalette
    from ..models import CommunityCollectionItem, CommunityModItem

_ROLE_ITEM_NAME: int = int(Qt.ItemDataRole.UserRole)


@dataclass(frozen=True, slots=True, kw_only=True)
class CreatorProfileInfo:
    """Display metadata for a community creator profile."""

    username: str
    user_id: Optional[str] = None
    avatar_url: Optional[str] = None
    github_username: Optional[str] = None
    badges: tuple[str, ...] = ()
    is_developer: bool = False
    bio: str = ""


def build_creator_info_from_mod(item: CommunityModItem) -> CreatorProfileInfo:
    """Builds a `CreatorProfileInfo` snapshot from a catalog mod/pack."""
    return CreatorProfileInfo(
        username=item.author,
        user_id=item.author_id,
        avatar_url=item.resolved_avatar_url,
        github_username=item.author_github,
        badges=tuple(item.author_badges),
        is_developer=item.is_developer,
    )


def build_creator_info_from_collection(
    col: CommunityCollectionItem,
) -> CreatorProfileInfo:
    """Builds a `CreatorProfileInfo` snapshot from a community collection."""
    return CreatorProfileInfo(
        username=col.author,
        user_id=col.author_id,
        avatar_url=col.resolved_avatar_url,
        github_username=col.author_github,
        badges=tuple(col.author_badges),
        is_developer=col.is_developer,
    )


class _CreatorProfileFetchWorker(QThread):
    """Fetches a creator's public profile from Supabase off the UI thread."""

    profile_loaded = Signal(object)

    def __init__(self, user_id: Optional[str], username: str) -> None:
        super().__init__(None)
        self._user_id: Optional[str] = user_id
        self._username: str = username

    def run(self) -> None:
        try:
            data: Optional[dict[str, Any]] = AuthManager.get().fetch_public_profile(
                user_id=self._user_id,
                username=self._username,
                fetch_remote=True,
            )
        except Exception:
            data = None
        self.profile_loaded.emit(data)


class CreatorProfileDialog(QDialog):
    """Displays a creator's avatar, badges, bio, GitHub link, stats, and creations."""

    filter_author_requested = Signal(str)
    item_selected = Signal(str)

    def __init__(
        self,
        info: CreatorProfileInfo,
        *,
        catalog_items: Sequence[CommunityModItem] = (),
        show_filter_actions: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._info: CreatorProfileInfo = info
        self._github_handle: Optional[str] = sanitize_github_username(
            info.github_username
        )
        self._show_filter_actions: bool = show_filter_actions
        self._matching_items: list[CommunityModItem] = self._filter_creations(
            catalog_items
        )
        self._fetch_worker: Optional[_CreatorProfileFetchWorker] = None

        self.setWindowTitle(f"Creator Profile - {info.username}")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(540, 500)
        self.setMinimumSize(480, 420)

        self._setup_ui()
        self._apply_local_bio_and_fetch()

    def _filter_creations(
        self, catalog_items: Sequence[CommunityModItem]
    ) -> list[CommunityModItem]:
        matched: list[CommunityModItem] = []
        target_id: str = (self._info.user_id or "").strip()
        target_name: str = self._info.username.strip().lower()
        for item in catalog_items:
            if item.is_local_only:
                continue
            if target_id and item.author_id:
                if item.author_id == target_id:
                    matched.append(item)
            elif item.author.strip().lower() == target_name:
                matched.append(item)
        matched.sort(key=lambda m: (m.downloads, m.rating), reverse=True)
        return matched

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, f"Creator Profile - {self._info.username}"
        )
        root.addWidget(self.title_bar)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        layout.addWidget(self._build_header_card(body))
        layout.addWidget(self._build_bio_card(body))
        layout.addLayout(self._build_stats_row(body))

        creations_header = QLabel("Published Creations:", body)
        creations_header.setObjectName("SectionHeader")
        layout.addWidget(creations_header)

        self.creations_list = QListWidget(body)
        self.creations_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.creations_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.creations_list.itemActivated.connect(self._on_creation_activated)
        self._populate_creations_list()
        layout.addWidget(self.creations_list, stretch=1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        if self._show_filter_actions:
            self.filter_btn = QPushButton("Filter by Creator", body)
            self.filter_btn.setObjectName("PrimaryBtn")
            apply_button_icon(
                self.filter_btn,
                UiIcon.FLAT_LIST,
                size=12,
                color_token="primary_btn_text",
            )
            self.filter_btn.clicked.connect(self._on_filter_clicked)
            footer.addWidget(self.filter_btn)
        footer.addStretch()
        close_btn = QPushButton("Close", body)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()

    def _build_header_card(self, parent: QWidget) -> QFrame:
        p: ThemePalette = get_active_palette()
        card = QFrame(parent)
        card.setObjectName("ActionRow")
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(14)

        self.avatar_lbl = AvatarLabel(
            size=64,
            parent=card,
            border_color=p.dev_accent if self._info.is_developer else p.accent,
            border_width=2,
        )
        self.avatar_lbl.set_avatar(
            self._info.avatar_url, initial=self._info.username[:1]
        )
        row.addWidget(self.avatar_lbl)

        info_col = QVBoxLayout()
        info_col.setSpacing(6)

        self.name_lbl = QLabel(self._info.username, card)
        self.name_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.name_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {p.text_base};"
        )
        self.name_lbl.setWordWrap(True)
        info_col.addWidget(self.name_lbl)

        badges_row = QHBoxLayout()
        badges_row.setSpacing(6)

        self.dev_badge = IconLabel(
            "Developer",
            icon_name=UiIcon.STAR,
            icon_size=10,
            icon_color_token="dev_accent",
            spacing=4,
        )
        self.dev_badge.setToolTip("Official PyToNingans Core Developer")
        self.dev_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.dev_badge.setVisible(self._info.is_developer)
        badges_row.addWidget(self.dev_badge)

        self.verified_badge = IconLabel(
            "Verified Creator",
            icon_name=UiIcon.CHECK,
            icon_size=10,
            icon_color_token="verified_accent",
            spacing=4,
        )
        self.verified_badge.setToolTip("Verified Community Creator")
        self.verified_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.verified_badge.setVisible(
            not self._info.is_developer and "Verified Creator" in self._info.badges
        )
        badges_row.addWidget(self.verified_badge)
        badges_row.addStretch()
        info_col.addLayout(badges_row)

        gh_row = QHBoxLayout()
        gh_row.setSpacing(6)
        self.github_btn = QPushButton(card)
        self.github_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_button_icon(
            self.github_btn,
            UiIcon.EXTERNAL_LINK,
            size=12,
            color_token="link_btn_text",
        )
        self.github_btn.clicked.connect(self._on_github_clicked)
        gh_row.addWidget(self.github_btn)
        gh_row.addStretch()
        info_col.addLayout(gh_row)
        self._update_github_button()

        row.addLayout(info_col, stretch=1)
        self._apply_badge_styles()
        return card

    def _build_bio_card(self, parent: QWidget) -> QFrame:
        p: ThemePalette = get_active_palette()
        card = QFrame(parent)
        card.setObjectName("ActionRow")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        heading = QLabel("About", card)
        heading.setObjectName("SectionHeader")
        layout.addWidget(heading)

        self.bio_lbl = QLabel("", card)
        self.bio_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.bio_lbl.setWordWrap(True)
        self.bio_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.bio_lbl.setStyleSheet(f"color: {p.helper_text}; font-size: 12px;")
        layout.addWidget(self.bio_lbl)
        return card

    def _build_stats_row(self, parent: QWidget) -> QHBoxLayout:
        p: ThemePalette = get_active_palette()
        row = QHBoxLayout()
        row.setSpacing(12)

        count: int = len(self._matching_items)
        total_dl: int = sum(m.downloads for m in self._matching_items)
        rated = [m.rating for m in self._matching_items if m.rating_count > 0]
        avg_text: str = f"{sum(rated) / len(rated):.1f}/10" if rated else "N/A"

        self._stat_labels: list[tuple[QLabel, str]] = []
        for text, token in (
            (f"{count} creation(s)", "text_base"),
            (f"{total_dl} download(s)", "helper_text"),
            (f"Avg Rating: {avg_text}", "star_color"),
        ):
            lbl = QLabel(text, parent)
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setStyleSheet(
                f"color: {getattr(p, token)}; font-size: 12px; font-weight: bold;"
            )
            row.addWidget(lbl)
            self._stat_labels.append((lbl, token))
        row.addStretch()
        return row

    def _populate_creations_list(self) -> None:
        self.creations_list.clear()
        if not self._matching_items:
            empty = QListWidgetItem("No published mods or modpacks found in catalog.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.creations_list.addItem(empty)
            return

        for item in self._matching_items:
            kind: str = "PACK" if item.is_pack else "MOD"
            line: str = (
                f"[{kind}] {item.name}  •  v{item.version}  •  "
                f"{formatted_size(item.size_bytes)}  •  {item.downloads} dl"
            )
            lw_item = QListWidgetItem(line)
            lw_item.setData(_ROLE_ITEM_NAME, item.name)
            lw_item.setToolTip(
                f"{item.name} (v{item.version})\n"
                "Double-click to locate in the Mod Browser."
                if self._show_filter_actions
                else f"{item.name} (v{item.version})"
            )
            self.creations_list.addItem(lw_item)

    def _update_github_button(self) -> None:
        if self._github_handle:
            self.github_btn.setText(f"GitHub (@{self._github_handle})")
            self.github_btn.setToolTip(
                f"Open https://github.com/{self._github_handle} in your browser"
            )
            self.github_btn.show()
        else:
            self.github_btn.hide()

    def _set_bio_text(self, bio: str) -> None:
        p: ThemePalette = get_active_palette()
        clean: str = bio.strip()
        if clean:
            self.bio_lbl.setText(clean)
            self.bio_lbl.setStyleSheet(f"color: {p.text_base}; font-size: 12px;")
        else:
            self.bio_lbl.setText("No bio provided.")
            self.bio_lbl.setStyleSheet(
                f"color: {p.helper_text}; font-size: 12px; font-style: italic;"
            )

    def _apply_local_bio_and_fetch(self) -> None:
        auth: AuthManager = AuthManager.get()
        local_profile = auth.fetch_public_profile(
            user_id=self._info.user_id,
            username=self._info.username,
            fetch_remote=False,
        )
        initial_bio: str = self._info.bio or (
            str(local_profile.get("bio") or "") if local_profile else ""
        )
        if local_profile:
            self._merge_profile_fields(local_profile)
        if initial_bio:
            self._set_bio_text(initial_bio)
        elif auth.is_cloud_configured:
            p: ThemePalette = get_active_palette()
            self.bio_lbl.setText("Loading bio...")
            self.bio_lbl.setStyleSheet(
                f"color: {p.helper_text}; font-size: 12px; font-style: italic;"
            )
        else:
            self._set_bio_text("")

        if not auth.is_cloud_configured:
            return

        worker = _CreatorProfileFetchWorker(self._info.user_id, self._info.username)
        self._fetch_worker = worker
        track_worker(worker)
        worker.profile_loaded.connect(self._on_profile_loaded)
        worker.finished.connect(self._on_worker_finished)
        worker.start()

    def _merge_profile_fields(self, profile: dict[str, Any]) -> None:
        raw_gh: Optional[str] = profile.get("github_username")
        if raw_gh and not self._github_handle:
            self._github_handle = sanitize_github_username(str(raw_gh))
            self._update_github_button()
        avatar_src: Optional[str] = resolve_author_avatar_source(
            author_avatar_url=profile.get("avatar_url") or self._info.avatar_url,
            author_github=self._github_handle,
        )
        if avatar_src and avatar_src != self._info.avatar_url:
            self.avatar_lbl.set_avatar(avatar_src, initial=self._info.username[:1])

    def _on_profile_loaded(self, data: object) -> None:
        if not isValid(self):
            return
        if isinstance(data, dict):
            self._merge_profile_fields(data)
            self._set_bio_text(str(data.get("bio") or ""))
        else:
            self._set_bio_text(self._info.bio)

    def _on_worker_finished(self) -> None:
        if isValid(self):
            self._fetch_worker = None

    def _on_github_clicked(self) -> None:
        if self._github_handle:
            QDesktopServices.openUrl(
                QUrl(f"https://github.com/{self._github_handle}")
            )

    def _on_filter_clicked(self) -> None:
        self.filter_author_requested.emit(self._info.username)
        self.accept()

    def _on_creation_activated(self, lw_item: QListWidgetItem) -> None:
        if not self._show_filter_actions:
            return
        name: str = str(lw_item.data(_ROLE_ITEM_NAME) or "")
        if name:
            self.item_selected.emit(name)
            self.accept()

    def _apply_badge_styles(self) -> None:
        p: ThemePalette = get_active_palette()
        self.dev_badge.setStyleSheet(
            f"IconLabel {{ background-color: {p.dev_bg}; "
            f"border: 1px solid {p.dev_accent}; border-radius: 3px; padding: 1px 6px; }}"
        )
        self.dev_badge.set_text_style(
            f"color: {p.dev_accent}; font-size: 10px; font-weight: bold;"
        )
        self.verified_badge.setStyleSheet(
            f"IconLabel {{ background-color: {p.verified_bg}; "
            f"border: 1px solid {p.verified_accent}; border-radius: 3px; padding: 1px 6px; }}"
        )
        self.verified_badge.set_text_style(
            f"color: {p.verified_accent}; font-size: 10px; font-weight: bold;"
        )

    def refresh_theme(self) -> None:
        """Re-applies active palette styles across header, badges, bio, and stats."""
        p: ThemePalette = get_active_palette()
        self.avatar_lbl.set_border_color(
            p.dev_accent if self._info.is_developer else p.accent
        )
        self.name_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {p.text_base};"
        )
        self._apply_badge_styles()
        for lbl, token in self._stat_labels:
            lbl.setStyleSheet(
                f"color: {getattr(p, token)}; font-size: 12px; font-weight: bold;"
            )
        current_bio: str = self.bio_lbl.text()
        if current_bio not in ("No bio provided.", "Loading bio..."):
            self.bio_lbl.setStyleSheet(f"color: {p.text_base}; font-size: 12px;")
        else:
            self.bio_lbl.setStyleSheet(
                f"color: {p.helper_text}; font-size: 12px; font-style: italic;"
            )

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()
