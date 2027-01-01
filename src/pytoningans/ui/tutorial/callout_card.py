"""Anchored floating tutorial callout card with progress bar and navigation."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ..theme import (
    PillBadge,
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    format_ui_rich_text,
    get_active_palette,
    get_themed_pixmap,
    repolish,
    resolve_shortcut_pills,
)
from ..ui_animations import mark_no_motion
from ..ui_sounds import mark_silent_click

if TYPE_CHECKING:
    from PySide6.QtGui import QKeyEvent, QScreen
    from .models import TourStep
    from ..theme import ThemePalette

_MIN_CARD_WIDTH: int = 330
_MAX_CARD_WIDTH: int = 380
_ANCHOR_GAP: int = 12
_SCREEN_MARGIN: int = 12


class TutorialCalloutCard(QWidget):
    """Floating frameless card explaining the current interactive tutorial step."""

    next_requested = Signal()
    prev_requested = Signal()
    skip_requested = Signal()
    finish_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("TutorialCalloutWindow")
        mark_no_motion(self)
        self._is_last_step: bool = False
        self._active_step_meta: Optional[tuple[str, TourStep, int, int]] = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName("TutorialCard")
        self.card.setMinimumWidth(_MIN_CARD_WIDTH)
        self.card.setMaximumWidth(_MAX_CARD_WIDTH)
        outer.addWidget(self.card)

        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        # Header row: compass icon + tour name + step badge + close button
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self.icon_lbl = QLabel(self.card)
        self.icon_lbl.setFixedSize(16, 16)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_row.addWidget(self.icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        self.tour_name_lbl = QLabel("Interactive Tour", self.card)
        self.tour_name_lbl.setObjectName("TutorialTourName")
        self.tour_name_lbl.setWordWrap(True)
        header_row.addWidget(self.tour_name_lbl, 1, Qt.AlignmentFlag.AlignVCenter)

        self.step_pill = PillBadge("Step 1 / 1", PillTone.INFO, parent=self.card)
        header_row.addWidget(self.step_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self.close_btn = QPushButton("", self.card)
        self.close_btn.setObjectName("HintPopupCloseBtn")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("Close tour (Esc)")
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        apply_button_icon(
            self.close_btn,
            UiIcon.CROSS,
            size=10,
            color_token="helper_text",
        )
        self.close_btn.clicked.connect(self.skip_requested.emit)
        mark_silent_click(self.close_btn)
        header_row.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header_row)

        # Step title & body
        self.title_lbl = QLabel("", self.card)
        self.title_lbl.setObjectName("TutorialStepTitle")
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.title_lbl.setWordWrap(True)
        layout.addWidget(self.title_lbl)

        self.body_lbl = QLabel("", self.card)
        self.body_lbl.setObjectName("TutorialStepBody")
        self.body_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.body_lbl.setWordWrap(True)
        layout.addWidget(self.body_lbl)

        self.tips_pills = PillGroupWidget(
            self.card,
            h_spacing=5,
            v_spacing=3,
            hide_when_empty=True,
        )
        layout.addWidget(self.tips_pills)

        self.progress_bar = QProgressBar(self.card)
        self.progress_bar.setObjectName("TutorialProgressBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        layout.addWidget(self.progress_bar)

        # Footer controls
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 2, 0, 0)
        footer.setSpacing(6)

        self.skip_btn = QPushButton("Skip Tour", self.card)
        self.skip_btn.setObjectName("LinkBtn")
        self.skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_btn.clicked.connect(self.skip_requested.emit)
        mark_silent_click(self.skip_btn)
        footer.addWidget(self.skip_btn)

        footer.addStretch()

        self.back_btn = QPushButton("Back", self.card)
        self.back_btn.setObjectName("RowBtn")
        self.back_btn.clicked.connect(self.prev_requested.emit)
        mark_silent_click(self.back_btn)
        footer.addWidget(self.back_btn)

        self.next_btn = QPushButton("Next", self.card)
        self.next_btn.setObjectName("PrimaryBtn")
        self.next_btn.clicked.connect(self._on_next_clicked)
        mark_silent_click(self.next_btn)
        footer.addWidget(self.next_btn)

        layout.addLayout(footer)
        self.refresh_theme()

    def _on_next_clicked(self) -> None:
        if self._is_last_step:
            self.finish_requested.emit()
        else:
            self.next_requested.emit()

    def set_step(
        self,
        tour_title: str,
        step: TourStep,
        index: int,
        total: int,
    ) -> None:
        safe_total: int = max(1, total)
        safe_idx: int = max(0, min(index, safe_total - 1))
        self._is_last_step = safe_idx >= safe_total - 1
        self._active_step_meta = (tour_title, step, safe_idx, safe_total)

        self.tour_name_lbl.setText(tour_title)
        self.step_pill.configure(f"Step {safe_idx + 1} / {safe_total}", PillTone.INFO)
        self.title_lbl.setText(step.title)
        self.body_lbl.setText(format_ui_rich_text(step.body))

        if step.tips:
            self.tips_pills.set_pills(
                resolve_shortcut_pills(step.tips, default_tone=PillTone.MUTED)
            )
        else:
            self.tips_pills.clear()

        self.progress_bar.setRange(0, safe_total)
        self.progress_bar.setValue(safe_idx + 1)

        self.back_btn.setEnabled(safe_idx > 0)
        if self._is_last_step:
            self.next_btn.setText("Finish")
            if self.next_btn.objectName() != "SuccessBtn":
                self.next_btn.setObjectName("SuccessBtn")
                repolish(self.next_btn)
        else:
            self.next_btn.setText("Next")
            if self.next_btn.objectName() != "PrimaryBtn":
                self.next_btn.setObjectName("PrimaryBtn")
                repolish(self.next_btn)

        self.card.adjustSize()
        self.adjustSize()

    @staticmethod
    def _fits_inside(pos: QPoint, w: int, h: int, bounds: QRect) -> bool:
        return (
            pos.x() >= bounds.left() + _SCREEN_MARGIN and
            pos.y() >= bounds.top() + _SCREEN_MARGIN and
            pos.x() + w <= bounds.right() - _SCREEN_MARGIN and
            pos.y() + h <= bounds.bottom() - _SCREEN_MARGIN
        )

    def anchor_to(
        self,
        window_rect_global: QRect,
        spotlight_rect_global: Optional[QRect],
    ) -> None:
        """Positions the callout cleanly alongside the window or highlighted widget."""
        card_w: int = max(self.width(), self.sizeHint().width(), _MIN_CARD_WIDTH)
        card_h: int = max(self.height(), self.sizeHint().height())

        ref_rect: QRect = spotlight_rect_global or window_rect_global
        screen: Optional[QScreen] = (
            QGuiApplication.screenAt(ref_rect.center())
            or QGuiApplication.primaryScreen()
        )
        bounds: QRect = (
            screen.availableGeometry()
            if screen is not None
            else QRect(0, 0, 1920, 1080)
        )

        # Build prioritized placement candidates avoiding covering the spotlight.
        candidates: list[QPoint] = []
        align_y: int = max(
            bounds.top() + _SCREEN_MARGIN,
            min(
                ref_rect.center().y() - card_h // 2,
                bounds.bottom() - card_h - _SCREEN_MARGIN,
            ),
        )
        # 1. Right of host window
        candidates.append(QPoint(window_rect_global.right() + _ANCHOR_GAP, align_y))
        # 2. Left of host window
        candidates.append(
            QPoint(window_rect_global.left() - card_w - _ANCHOR_GAP, align_y)
        )

        if spotlight_rect_global is not None:
            center_x: int = max(
                bounds.left() + _SCREEN_MARGIN,
                min(
                    spotlight_rect_global.center().x() - card_w // 2,
                    bounds.right() - card_w - _SCREEN_MARGIN,
                ),
            )
            # 3. Below spotlight
            candidates.append(
                QPoint(center_x, spotlight_rect_global.bottom() + _ANCHOR_GAP)
            )
            # 4. Above spotlight
            candidates.append(
                QPoint(center_x, spotlight_rect_global.top() - card_h - _ANCHOR_GAP)
            )
        else:
            # Center inside host window when no specific widget is highlighted.
            candidates.append(
                QPoint(
                    window_rect_global.center().x() - card_w // 2,
                    window_rect_global.center().y() - card_h // 2,
                )
            )

        chosen: Optional[QPoint] = None
        for pos in candidates:
            if self._fits_inside(pos, card_w, card_h, bounds):
                chosen = pos
                break

        if chosen is None:
            # Fallback centered near the bottom of the host window, clamped to screen.
            fallback_x: int = window_rect_global.center().x() - card_w // 2
            fallback_y: int = (
                window_rect_global.bottom() - card_h - 24
                if spotlight_rect_global is None
                or spotlight_rect_global.center().y() < window_rect_global.center().y()
                else window_rect_global.top() + 44
            )
            chosen = QPoint(
                max(
                    bounds.left() + _SCREEN_MARGIN,
                    min(fallback_x, bounds.right() - card_w - _SCREEN_MARGIN),
                ),
                max(
                    bounds.top() + _SCREEN_MARGIN,
                    min(fallback_y, bounds.bottom() - card_h - _SCREEN_MARGIN),
                ),
            )

        self.move(chosen)

    def refresh_theme(self) -> None:
        if not isValid(self):
            return
        pal: ThemePalette = get_active_palette()
        self.icon_lbl.setPixmap(
            get_themed_pixmap(UiIcon.COMPASS, size=15, color=pal.accent)
        )
        apply_button_icon(
            self.close_btn,
            UiIcon.CROSS,
            size=10,
            color_token="helper_text",
        )
        if self._active_step_meta is not None:
            t_title, step_obj, s_idx, s_total = self._active_step_meta
            self.body_lbl.setText(format_ui_rich_text(step_obj.body, pal))
            if step_obj.tips:
                self.tips_pills.set_pills(
                    resolve_shortcut_pills(step_obj.tips, default_tone=PillTone.MUTED)
                )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key: int = event.key()
        if key == Qt.Key.Key_Escape:
            self.skip_requested.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Left and self.back_btn.isEnabled():
            self.prev_requested.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._on_next_clicked()
            event.accept()
            return
        super().keyPressEvent(event)
