"""Fullscreen transparent QGraphicsView capturing interactive overlay input."""
from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

from ..api.sandbox import SandboxToolMode

if TYPE_CHECKING:
    from PySide6.QtGui import QKeyEvent, QMouseEvent
    from ..spawning import SpawningSystem
    from .overlay import WorldOverlay

__all__ = ["WorldView"]


class WorldView(QGraphicsView):
    """Specialized fullscreen view capturing mouse events for interactive placement."""

    def __init__(self, scene: QGraphicsScene, overlay: WorldOverlay) -> None:
        super().__init__(scene, overlay)
        self.overlay: WorldOverlay = overlay
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setStyleSheet("background: transparent; border: none;")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setOptimizationFlag(
            QGraphicsView.OptimizationFlag.DontSavePainterState, True
        )
        self.setOptimizationFlag(
            QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing, True
        )
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().installEventFilter(self)

    def _dispatch_mouse_event(self, event: QEvent) -> bool:
        spawning_sys: SpawningSystem = self.overlay.entity_manager.spawning_system
        mouse_ev: QMouseEvent = cast("QMouseEvent", event)
        sb = self.overlay._sandbox
        match event.type():
            case QEvent.Type.MouseMove:
                return spawning_sys.handle_mouse_move(
                    self.overlay, mouse_ev
                ) or (sb is not None and sb.handle_mouse_move(mouse_ev))
            case QEvent.Type.MouseButtonPress:
                return spawning_sys.handle_mouse_press(
                    self.overlay, mouse_ev
                ) or (sb is not None and sb.handle_mouse_press(mouse_ev))
            case QEvent.Type.MouseButtonRelease:
                return spawning_sys.handle_mouse_release(
                    self.overlay, mouse_ev
                ) or (sb is not None and sb.handle_mouse_release(mouse_ev))
        return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched == self.viewport() and self._dispatch_mouse_event(event):
            return True
        return super().eventFilter(watched, event)

    def _cancel_interactive_modes(self) -> bool:
        for entity in self.overlay.active_entities:
            if entity.is_cursor_grabbed:
                entity.release_cursor()
        cancelled_sandbox: bool = False
        for world in self.overlay.entity_manager.active_worlds:
            if world._sandbox is not None and world._sandbox.is_tool_active:
                world._sandbox.set_active_tool(SandboxToolMode.NONE)
                cancelled_sandbox = True
        return cancelled_sandbox

    def keyPressEvent(self, event: QKeyEvent) -> None:
        from ..keybinds import KeybindAction, KeybindManager

        is_cancel: bool = (
            event.key() == Qt.Key.Key_Escape or
            KeybindManager.get().matches_key_event(
                KeybindAction.CANCEL_INTERACTIVE, event
            )
        )
        if is_cancel and self._cancel_interactive_modes():
            event.accept()
            return
        if self.overlay.entity_manager.spawning_system.handle_key_press(
            self.overlay, event
        ):
            event.accept()
            return
        super().keyPressEvent(event)
