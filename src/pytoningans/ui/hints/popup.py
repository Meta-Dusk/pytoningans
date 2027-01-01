"""Themed frameless popup card displaying structured hints, tips, and shortcuts."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.keybinds import KeybindAction, KeybindManager
from ..theme import (
    PillBadge,
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    format_ui_rich_text,
    get_active_palette,
    get_themed_pixmap,
    resolve_shortcut_pills,
)
from ..ui_animations import mark_no_motion

if TYPE_CHECKING:
    from PySide6.QtGui import QHideEvent, QKeyEvent, QScreen
    from .models import HintSpec
    from ..theme import ThemePalette

_MAX_CARD_WIDTH: int = 340
_BODY_MAX_WIDTH: int = 314
_SCREEN_MARGIN: int = 8


class HintPopup(QWidget):
    """Frameless anchored popover designed specifically for contextual tips and hints."""

    open_help_requested = Signal(str)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        on_hidden: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("HintPopupWindow")
        mark_no_motion(self)

        self._on_hidden: Optional[Callable[[], None]] = on_hidden
        self._current_help_topic: Optional[str] = None
        self._current_spec: Optional[HintSpec] = None
        self._allow_help_link: bool = True
        self._tip_labels: list[QLabel] = []

        self._setup_ui()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName("HintPopupCard")
        self.card.setMinimumWidth(240)
        self.card.setMaximumWidth(_MAX_CARD_WIDTH)
        outer.addWidget(self.card)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(8)

        # Header row: lightbulb icon + title + category pill + close button
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self.header_icon_lbl = QLabel(self.card)
        self.header_icon_lbl.setFixedSize(16, 16)
        self.header_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_row.addWidget(self.header_icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

        self.title_lbl = QLabel("", self.card)
        self.title_lbl.setObjectName("HintPopupTitle")
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.title_lbl.setWordWrap(True)
        header_row.addWidget(self.title_lbl, 1, Qt.AlignmentFlag.AlignVCenter)

        self.category_pill = PillBadge("Tip", PillTone.INFO, parent=self.card)
        header_row.addWidget(self.category_pill, 0, Qt.AlignmentFlag.AlignTop)

        self.close_btn = QPushButton("", self.card)
        self.close_btn.setObjectName("HintPopupCloseBtn")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("Close tip (Esc)")
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        apply_button_icon(
            self.close_btn,
            UiIcon.CROSS,
            size=10,
            color_token="helper_text",
        )
        self.close_btn.clicked.connect(self.hide)
        header_row.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        card_layout.addLayout(header_row)

        # Summary body
        self.body_lbl = QLabel("", self.card)
        self.body_lbl.setObjectName("HintPopupBody")
        self.body_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setMaximumWidth(_BODY_MAX_WIDTH)
        card_layout.addWidget(self.body_lbl)

        # Optional bulleted tips container
        self.tips_container = QWidget(self.card)
        self.tips_container.setObjectName("HintPopupTips")
        self.tips_layout = QVBoxLayout(self.tips_container)
        self.tips_layout.setContentsMargins(2, 0, 0, 0)
        self.tips_layout.setSpacing(3)
        self.tips_container.hide()
        card_layout.addWidget(self.tips_container)

        # Optional shortcuts pills
        self.shortcuts_pills = PillGroupWidget(
            self.card,
            h_spacing=5,
            v_spacing=3,
            hide_when_empty=True,
        )
        card_layout.addWidget(self.shortcuts_pills)

        # Footer divider + dismissal hint + Help & Docs deep link
        self.divider = QFrame(self.card)
        self.divider.setObjectName("HintPopupDivider")
        self.divider.setFrameShape(QFrame.Shape.HLine)
        card_layout.addWidget(self.divider)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 0, 0, 0)
        footer_row.setSpacing(6)

        self.footer_esc_pill = PillBadge("Esc", PillTone.KEYCAP, parent=self.card)
        footer_row.addWidget(self.footer_esc_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self.footer_hint_lbl = QLabel("or click outside", self.card)
        self.footer_hint_lbl.setObjectName("MutedHintLabel")
        footer_row.addWidget(self.footer_hint_lbl, 1, Qt.AlignmentFlag.AlignVCenter)

        self.help_link_btn = QPushButton("Help and Docs", self.card)
        self.help_link_btn.setObjectName("LinkBtn")
        self.help_link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_link_btn.setToolTip("Open the related guide in Help and Documentation")
        apply_button_icon(
            self.help_link_btn,
            UiIcon.EXTERNAL_LINK,
            size=10,
            color_token="link_btn_text",
        )
        self.help_link_btn.clicked.connect(self._on_open_help_clicked)
        self.help_link_btn.hide()
        footer_row.addWidget(self.help_link_btn, 0)
        card_layout.addLayout(footer_row)

        self.refresh_theme()

    def _on_open_help_clicked(self) -> None:
        topic_id: Optional[str] = self._current_help_topic
        self.hide()
        if topic_id:
            self.open_help_requested.emit(topic_id)

    def _rebuild_tips(self, tips: tuple[str, ...]) -> None:
        while self._tip_labels:
            lbl: QLabel = self._tip_labels.pop()
            self.tips_layout.removeWidget(lbl)
            lbl.hide()
            lbl.deleteLater()

        for tip_text in tips:
            lbl = QLabel(
                f"• {format_ui_rich_text(tip_text)}", self.tips_container
            )
            lbl.setObjectName("HintPopupBullet")
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setWordWrap(True)
            lbl.setMaximumWidth(_BODY_MAX_WIDTH - 4)
            self.tips_layout.addWidget(lbl)
            self._tip_labels.append(lbl)

        self.tips_container.setVisible(bool(tips))

    def populate(self, spec: HintSpec, *, allow_help_link: bool = True) -> None:
        """Populates card content from `spec` and resizes cleanly."""
        self._current_spec = spec
        self._allow_help_link = allow_help_link
        self.title_lbl.setText(spec.title)
        self.category_pill.configure(spec.category, PillTone.INFO)
        self.body_lbl.setText(format_ui_rich_text(spec.summary))
        self.body_lbl.setVisible(bool(spec.summary.strip()))
        self._rebuild_tips(spec.tips)

        if spec.shortcuts:
            self.shortcuts_pills.set_pills(resolve_shortcut_pills(spec.shortcuts))
        else:
            self.shortcuts_pills.clear()

        self.footer_hint_lbl.setText("or click outside")
        self._current_help_topic = spec.help_topic
        show_link: bool = bool(allow_help_link and spec.help_topic)
        self.help_link_btn.setVisible(show_link)

        self.card.adjustSize()
        self.adjustSize()

    def _compute_anchor_pos(self, anchor_rect_global: QRect) -> QPoint:
        popup_w: int = max(self.width(), self.sizeHint().width())
        popup_h: int = max(self.height(), self.sizeHint().height())

        center: QPoint = anchor_rect_global.center()
        screen: Optional[QScreen] = (
            QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        )
        bounds: QRect = (
            screen.availableGeometry()
            if screen is not None
            else QRect(0, 0, 1920, 1080)
        )

        # Prefer below the anchor, aligned to its left edge.
        x: int = anchor_rect_global.left()
        y: int = anchor_rect_global.bottom() + 6

        # Flip above if overflowing the bottom edge.
        if y + popup_h > bounds.bottom() - _SCREEN_MARGIN:
            above_y: int = anchor_rect_global.top() - popup_h - 6
            if above_y >= bounds.top() + _SCREEN_MARGIN:
                y = above_y
            else:
                # Try placing beside the anchor (right then left).
                right_x: int = anchor_rect_global.right() + 8
                left_x: int = anchor_rect_global.left() - popup_w - 8
                if right_x + popup_w <= bounds.right() - _SCREEN_MARGIN:
                    x = right_x
                    y = anchor_rect_global.top()
                elif left_x >= bounds.left() + _SCREEN_MARGIN:
                    x = left_x
                    y = anchor_rect_global.top()

        x = max(
            bounds.left() + _SCREEN_MARGIN,
            min(x, bounds.right() - popup_w - _SCREEN_MARGIN),
        )
        y = max(
            bounds.top() + _SCREEN_MARGIN,
            min(y, bounds.bottom() - popup_h - _SCREEN_MARGIN),
        )
        return QPoint(x, y)

    def show_for(
        self,
        spec: HintSpec,
        anchor_rect_global: QRect,
        *,
        allow_help_link: bool = True,
    ) -> None:
        """Populates, positions near `anchor_rect_global`, and displays the popup."""
        self.populate(spec, allow_help_link=allow_help_link)
        target_pos: QPoint = self._compute_anchor_pos(anchor_rect_global)
        self.move(target_pos)
        self.show()
        self.raise_()

    def refresh_theme(self) -> None:
        """Re-tints popup icons to match the currently active palette."""
        if not isValid(self):
            return
        pal: ThemePalette = get_active_palette()
        self.header_icon_lbl.setPixmap(
            get_themed_pixmap(UiIcon.LIGHTBULB, size=15, color=pal.info_icon)
        )
        apply_button_icon(
            self.close_btn,
            UiIcon.CROSS,
            size=10,
            color_token="helper_text",
        )
        apply_button_icon(
            self.help_link_btn,
            UiIcon.EXTERNAL_LINK,
            size=10,
            color_token="link_btn_text",
        )
        self.footer_hint_lbl.setText("or click outside")
        if self._current_spec is not None:
            self.populate(self._current_spec, allow_help_link=self._allow_help_link)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() == Qt.Key.Key_Escape or
            KeybindManager.get().matches_key_event(
                KeybindAction.CONTEXT_HINT, event
            )
        ):
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if self._on_hidden is not None:
            self._on_hidden()
