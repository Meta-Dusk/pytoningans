"""Global subtle UI micro-animations (button squish and dialog fade-in)."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPropertyAnimation,
    QRect,
    Qt,
    QVariantAnimation,
)
from PySide6.QtWidgets import QApplication, QMenu, QPushButton, QWidget
from shiboken6 import isValid

from ..core.settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent

NO_MOTION_PROPERTY: str = "_pyto_no_motion"


def mark_no_motion(widget: QWidget) -> None:
    """Opts a widget out of global press-squish and fade-in micro-animations."""
    widget.setProperty(NO_MOTION_PROPERTY, True)


def _is_no_motion(widget: QWidget) -> bool:
    return bool(widget.property(NO_MOTION_PROPERTY))


class UiMotionFilter(QObject):
    """Adds subtle button squish and dialog fade-in animations without consuming events."""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._btn_base_rects: dict[int, QRect] = {}
        self._btn_anims: dict[int, QVariantAnimation] = {}
        self._animating_geom: set[int] = set()
        self._fade_anims: dict[int, QPropertyAnimation] = {}

    def _cancel_btn_anim(
        self, btn_id: int, *, restore: bool = False, btn: Optional[QWidget] = None
    ) -> None:
        anim: Optional[QVariantAnimation] = self._btn_anims.pop(btn_id, None)
        if anim is not None and isValid(anim):
            anim.stop()
            anim.deleteLater()
        base: Optional[QRect] = self._btn_base_rects.pop(btn_id, None)
        if restore and base is not None and btn is not None and isValid(btn):
            self._animating_geom.add(btn_id)
            try:
                btn.setGeometry(base)
            finally:
                self._animating_geom.discard(btn_id)

    def _animate_button_rect(
        self,
        btn: QPushButton,
        target: QRect,
        *,
        duration_ms: int,
        curve: QEasingCurve.Type,
        clear_on_finish: bool,
    ) -> None:
        btn_id: int = id(btn)
        old_anim: Optional[QVariantAnimation] = self._btn_anims.pop(btn_id, None)
        if old_anim is not None and isValid(old_anim):
            old_anim.stop()
            old_anim.deleteLater()

        start_rect: QRect = btn.geometry()
        anim = QVariantAnimation(self)
        anim.setStartValue(start_rect)
        anim.setEndValue(target)
        anim.setDuration(duration_ms)
        anim.setEasingCurve(curve)

        def _on_value(raw_rect: object) -> None:
            if not isValid(btn) or not isinstance(raw_rect, QRect):
                return
            self._animating_geom.add(btn_id)
            try:
                btn.setGeometry(raw_rect)
            finally:
                self._animating_geom.discard(btn_id)

        def _on_finished() -> None:
            if self._btn_anims.get(btn_id) is anim:
                self._btn_anims.pop(btn_id, None)
            if clear_on_finish:
                base: Optional[QRect] = self._btn_base_rects.pop(btn_id, None)
                if base is not None and isValid(btn):
                    self._animating_geom.add(btn_id)
                    try:
                        btn.setGeometry(base)
                    finally:
                        self._animating_geom.discard(btn_id)
            if isValid(anim):
                anim.deleteLater()

        anim.valueChanged.connect(_on_value)
        anim.finished.connect(_on_finished)
        self._btn_anims[btn_id] = anim
        anim.start()

    def _start_fade_in(self, win: QWidget) -> None:
        win_id: int = id(win)
        old: Optional[QVariantAnimation] = self._fade_anims.pop(win_id, None)
        if old is not None and isValid(old):
            old.stop()
            old.deleteLater()

        win.setWindowOpacity(0.0)
        anim = QPropertyAnimation(win, b"windowOpacity", self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(120)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _on_finished() -> None:
            if self._fade_anims.get(win_id) is anim:
                self._fade_anims.pop(win_id, None)
            if isValid(win):
                win.setWindowOpacity(1.0)
            if isValid(anim):
                anim.deleteLater()

        anim.finished.connect(_on_finished)
        self._fade_anims[win_id] = anim
        anim.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            return False
        if not SettingsManager.get().settings.enable_ui_animations:
            return False
        if not isinstance(watched, QWidget) or not isValid(watched):
            return False

        event_type: QEvent.Type = event.type()
        wid: int = id(watched)

        if event_type in (QEvent.Type.Hide, QEvent.Type.Destroy):
            if wid in self._btn_anims or wid in self._btn_base_rects:
                self._cancel_btn_anim(wid, restore=(event_type == QEvent.Type.Hide), btn=watched)
            fade: Optional[QVariantAnimation] = self._fade_anims.pop(wid, None)
            if fade is not None and isValid(fade):
                fade.stop()
                fade.deleteLater()
            return False

        if event_type in (QEvent.Type.Resize, QEvent.Type.Move):
            if wid not in self._animating_geom and (
                wid in self._btn_anims or wid in self._btn_base_rects
            ):
                self._cancel_btn_anim(wid, restore=False)
            return False

        if event_type == QEvent.Type.Show:
            if (
                watched.isWindow() and
                not isinstance(watched, QMenu) and
                watched.metaObject().className() not in (
                    "QToolTipLabel", "StartupLoadingScreen"
                ) and
                not watched.testAttribute(
                    Qt.WidgetAttribute.WA_TranslucentBackground
                ) and
                not _is_no_motion(watched)
            ):
                self._start_fade_in(watched)
            return False

        if (
            not isinstance(watched, QPushButton) or
            not watched.isEnabled() or
            _is_no_motion(watched)
        ):
            return False
        if watched.width() < 28 or watched.height() < 20:
            return False

        if event_type == QEvent.Type.MouseButtonPress:
            mouse_event = cast("QMouseEvent", event)
            if mouse_event.button() != Qt.MouseButton.LeftButton:
                return False
            if wid not in self._btn_base_rects:
                self._btn_base_rects[wid] = QRect(watched.geometry())
            base: Optional[QRect] = self._btn_base_rects[wid]
            squished: QRect = base.adjusted(1, 1, -1, -1)
            self._animate_button_rect(
                watched,
                squished,
                duration_ms=55,
                curve=QEasingCurve.Type.OutQuad,
                clear_on_finish=False,
            )
            return False

        if event_type in (QEvent.Type.MouseButtonRelease, QEvent.Type.Leave):
            base = self._btn_base_rects.get(wid)
            if base is not None:
                self._animate_button_rect(
                    watched,
                    base,
                    duration_ms=120,
                    curve=QEasingCurve.Type.OutBack,
                    clear_on_finish=True,
                )
            return False

        return False


def install_global_ui_motion_filter(app: QApplication) -> UiMotionFilter:
    """Installs the global UI micro-animations filter on the QApplication."""
    motion_filter = UiMotionFilter(app)
    app.installEventFilter(motion_filter)
    return motion_filter
