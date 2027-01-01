"""Interactive tutorial orchestration, window openers, and reusable UI helpers."""
from __future__ import annotations

import weakref
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import QMenu, QPushButton, QWidget
from shiboken6 import isValid

from ...core.audio import AudioManager, SystemSound
from ...core.settings import SettingsManager
from ..hints import HintManager
from ..theme import UiIcon, apply_button_icon, get_themed_icon
from ..tool_tip import CustomToolTipManager
from .callout_card import TutorialCalloutCard
from .models import TourDefinition, TourId, TourStep, WindowOpener
from .spotlight import TutorialSpotlightOverlay
from .tours import ensure_widget_visible, get_tour_definition, list_all_tours

if TYPE_CHECKING:
    from PySide6.QtGui import QAction


class TutorialManager(QObject):
    """Singleton orchestrating spotlight-guided tours across all app windows."""

    tour_started = Signal(str)
    step_changed = Signal(str, int, int)
    tour_finished = Signal(str, bool)

    _instance: Optional[TutorialManager] = None

    def __init__(self) -> None:
        super().__init__()
        self._openers: dict[TourId, WindowOpener] = {}
        self._active_tour: Optional[TourDefinition] = None
        self._target_window_ref: Optional[weakref.ref[QWidget]] = None
        self._overlay: Optional[TutorialSpotlightOverlay] = None
        self._card: Optional[TutorialCalloutCard] = None
        self._current_index: int = 0
        self._syncing_geometry: bool = False

    @classmethod
    def get(cls) -> TutorialManager:
        if cls._instance is None:
            cls._instance = TutorialManager()
        return cls._instance

    @property
    def is_active(self) -> bool:
        return self._active_tour is not None and self._card is not None

    @property
    def active_tour_id(self) -> Optional[TourId]:
        return self._active_tour.tour_id if self._active_tour is not None else None

    @property
    def current_step_index(self) -> int:
        return self._current_index

    @property
    def total_steps(self) -> int:
        return len(self._active_tour.steps) if self._active_tour is not None else 0

    @property
    def _target_window(self) -> Optional[QWidget]:
        if self._target_window_ref is None:
            return None
        win: Optional[QWidget] = self._target_window_ref()
        if win is not None and isValid(win):
            return win
        return None

    def register_window_opener(self, tour_id: TourId, opener: WindowOpener) -> None:
        """Registers a callback that opens/returns the window for `tour_id`."""
        self._openers[tour_id] = opener

    def clear_window_openers(self) -> None:
        self._openers.clear()

    def start_tour(
        self,
        tour_id: TourId,
        target_window: Optional[QWidget] = None,
    ) -> bool:
        """Starts the guided tour `tour_id`, opening the target window if needed."""
        self.stop()
        HintManager.get().hide_popup()
        CustomToolTipManager.get().hide_tip()

        win: Optional[QWidget] = target_window
        if win is None:
            opener: Optional[WindowOpener] = self._openers.get(tour_id)
            if opener is None:
                return False
            win = opener()

        if win is None or not isValid(win):
            return False

        tour: TourDefinition = get_tour_definition(tour_id)
        if not tour.steps:
            return False

        if win.isMinimized():
            win.showNormal()
        if not win.isVisible():
            win.show()
        win.raise_()
        win.activateWindow()

        self._active_tour = tour
        self._target_window_ref = weakref.ref(win)
        self._current_index = 0

        overlay = TutorialSpotlightOverlay(win)
        overlay.show()
        overlay.raise_()
        self._overlay = overlay

        card = TutorialCalloutCard(win)
        card.next_requested.connect(self.next_step)
        card.prev_requested.connect(self.prev_step)
        card.skip_requested.connect(lambda: self.finish_tour(completed=False))
        card.finish_requested.connect(lambda: self.finish_tour(completed=True))
        self._card = card

        win.installEventFilter(self)
        self.tour_started.emit(tour_id.value)
        self._enter_step(0)
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        return True

    def _compute_rects(
        self,
        win: QWidget,
        target: Optional[QWidget],
    ) -> tuple[QRect, Optional[QRect], Optional[QRect]]:
        win_global = QRect(win.mapToGlobal(QPoint(0, 0)), win.size())
        if target is None or not isValid(target) or not target.isVisible():
            return win_global, None, None
        local_tl: QPoint = target.mapTo(win, QPoint(0, 0))
        local_rect = QRect(local_tl, target.size())
        global_tl: QPoint = target.mapToGlobal(QPoint(0, 0))
        global_rect = QRect(global_tl, target.size())
        return win_global, local_rect, global_rect

    def _enter_step(self, index: int) -> None:
        tour: Optional[TourDefinition] = self._active_tour
        win: Optional[QWidget] = self._target_window
        overlay: Optional[TutorialSpotlightOverlay] = self._overlay
        card: Optional[TutorialCalloutCard] = self._card
        if (
            tour is None or
            win is None or
            overlay is None or
            card is None or
            not isValid(overlay) or
            not isValid(card)
        ):
            self.stop()
            return

        total: int = len(tour.steps)
        safe_idx: int = max(0, min(index, total - 1))
        self._current_index = safe_idx
        step: TourStep = tour.steps[safe_idx]

        if step.prepare is not None:
            try:
                step.prepare(win)
            except Exception:
                pass

        target: Optional[QWidget] = None
        try:
            target = step.target_getter(win)
        except Exception:
            target = None

        if target is not None and isValid(target):
            ensure_widget_visible(target)

        overlay.sync_to_parent()
        win_global, local_rect, global_rect = self._compute_rects(win, target)
        overlay.set_spotlight_rect(local_rect)
        overlay.raise_()

        card.set_step(tour.title, step, safe_idx, total)
        card.anchor_to(win_global, global_rect)
        card.show()
        card.raise_()
        card.setFocus()

        self.step_changed.emit(tour.tour_id.value, safe_idx, total)

    def _sync_active_geometry(self) -> None:
        if self._syncing_geometry:
            return
        tour: Optional[TourDefinition] = self._active_tour
        win: Optional[QWidget] = self._target_window
        overlay: Optional[TutorialSpotlightOverlay] = self._overlay
        card: Optional[TutorialCalloutCard] = self._card
        if (
            tour is None or
            win is None or
            overlay is None or
            card is None or
            not isValid(overlay) or
            not isValid(card)
        ):
            return
        self._syncing_geometry = True
        try:
            step: TourStep = tour.steps[self._current_index]
            target: Optional[QWidget] = None
            try:
                target = step.target_getter(win)
            except Exception:
                target = None
            overlay.sync_to_parent()
            win_global, local_rect, global_rect = self._compute_rects(win, target)
            overlay.set_spotlight_rect(local_rect)
            card.anchor_to(win_global, global_rect)
        finally:
            self._syncing_geometry = False

    def next_step(self) -> None:
        if self._active_tour is None:
            return
        if self._current_index + 1 >= len(self._active_tour.steps):
            self.finish_tour(completed=True)
            return
        self._enter_step(self._current_index + 1)
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def prev_step(self) -> None:
        if self._active_tour is None:
            return
        if self._current_index > 0:
            self._enter_step(self._current_index - 1)
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def finish_tour(self, *, completed: bool) -> None:
        """Closes the active tour and persists `tutorial_completed = True`."""
        tour_id_str: str = (
            self._active_tour.tour_id.value if self._active_tour is not None else ""
        )
        self.stop()
        sm: SettingsManager = SettingsManager.get()
        if not sm.settings.tutorial_completed:
            sm.update_settings(tutorial_completed=True)
        if tour_id_str:
            AudioManager.get().play_ui_action(
                SystemSound.NOTIFICATION_BELL
                if completed
                else SystemSound.ACTION_DELETE
            )
            self.tour_finished.emit(tour_id_str, completed)

    def stop(self) -> None:
        """Immediately tears down the active tour without modifying user settings."""
        win: Optional[QWidget] = self._target_window
        if win is not None:
            try:
                win.removeEventFilter(self)
            except RuntimeError:
                pass

        overlay: Optional[TutorialSpotlightOverlay] = self._overlay
        self._overlay = None
        if overlay is not None and isValid(overlay):
            overlay.hide()
            overlay.setParent(None)
            overlay.deleteLater()

        card: Optional[TutorialCalloutCard] = self._card
        self._card = None
        if card is not None and isValid(card):
            card.hide()
            card.setParent(None)
            card.deleteLater()

        self._active_tour = None
        self._target_window_ref = None
        self._current_index = 0

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        win: Optional[QWidget] = self._target_window
        if win is not None and watched is win:
            et: QEvent.Type = event.type()
            if (
                et in (
                    QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.WindowStateChange
                )
            ):
                self._sync_active_geometry()
            elif et in (QEvent.Type.Hide, QEvent.Type.Close, QEvent.Type.Destroy):
                self.stop()
        return False

    def build_tours_menu(
        self,
        parent: QWidget,
        *,
        current_tour_id: Optional[TourId] = None,
        current_window: Optional[QWidget] = None,
        on_show_welcome: Optional[Callable[[], None]] = None,
    ) -> QMenu:
        """Builds a reusable `QMenu` listing all 7 interactive window tours."""
        menu = QMenu(parent)
        if current_tour_id is not None:
            cur_def: TourDefinition = get_tour_definition(current_tour_id)
            cur_act: QAction = menu.addAction(
                get_themed_icon(UiIcon.COMPASS, size=15),
                f"Start {cur_def.title}",
            )
            cur_act.triggered.connect(
                lambda _chk=False, tid=current_tour_id,
                win=current_window: self.start_tour(tid, win)
            )
            menu.addSeparator()

        for tour in list_all_tours():
            if tour.tour_id == current_tour_id:
                continue
            target_win: Optional[QWidget] = (
                current_window if tour.tour_id == current_tour_id else None
            )
            act: QAction = menu.addAction(
                get_themed_icon(UiIcon.COMPASS, size=14),
                tour.title,
            )
            act.setToolTip(tour.subtitle)
            act.triggered.connect(
                lambda _chk=False, tid=tour.tour_id,
                win=target_win: self.start_tour(tid, win)
            )

        if on_show_welcome is not None:
            menu.addSeparator()
            welcome_act: QAction = menu.addAction(
                get_themed_icon(UiIcon.LIGHTBULB, size=14),
                "Show Welcome Prompt...",
            )
            welcome_act.triggered.connect(on_show_welcome)

        return menu


def create_titlebar_tour_button(
    parent_window: QWidget,
    tour_id: TourId,
) -> QPushButton:
    """
    Creates a compact compass title-bar button launching `tour_id` (right-click: all).
    """
    btn = QPushButton("", parent_window)
    btn.setObjectName("TitleBarBtn")
    btn.setFixedSize(32, 32)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setToolTip("Start interactive tour for this window (Right-click for all tours)")
    apply_button_icon(
        btn,
        UiIcon.COMPASS,
        size=13,
        color_token="titlebar_btn_color",
    )

    win_ref: weakref.ref[QWidget] = weakref.ref(parent_window)

    def _on_left_click() -> None:
        win: Optional[QWidget] = win_ref()
        if win is not None and isValid(win):
            TutorialManager.get().start_tour(tour_id, win)

    def _on_context_menu(pos: QPoint) -> None:
        win: Optional[QWidget] = win_ref()
        if win is None or not isValid(win):
            return
        menu = TutorialManager.get().build_tours_menu(
            btn,
            current_tour_id=tour_id,
            current_window=win,
        )
        menu.exec(btn.mapToGlobal(pos))

    btn.clicked.connect(_on_left_click)
    btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    btn.customContextMenuRequested.connect(_on_context_menu)
    return btn
