"""Input capture, OS click-through, and WM_NCHITTEST routing mixin."""
from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication

from ..vision_worker import HTCLIENT, HTTRANSPARENT
from .base import WorldOverlayBase
from .win32_overlay import set_hwnd_click_through

if TYPE_CHECKING:
    from PySide6.QtWidgets import QGraphicsItem, QWidget

__all__ = ["WorldInputMixin"]


class WorldInputMixin(WorldOverlayBase):
    """Manages transparent overlay click-through and interactive tool capture."""

    def set_input_capture(self, enabled: bool) -> None:
        """
        Toggles invisible alpha=1 surface backing so
        Windows DWM hit tests the overlay.
        """
        self._spawning_input_capture = bool(enabled)
        self.sync_input_capture()

    def sync_input_capture(self) -> None:
        """Updates input-capture backing visibility from spawning and sandbox tools."""
        active: bool = self._spawning_input_capture or self.is_sandbox_tool_active
        self.capture_item.setVisible(active)
        self._sync_os_click_through()
        self.view.viewport().update()

    @staticmethod
    def _is_item_passthrough(item: QGraphicsItem) -> bool:
        cur: Optional[QGraphicsItem] = item
        while cur is not None:
            if getattr(cur, "passthrough_mouse", False):
                return True
            cur = cur.parentItem()
        return False

    def _is_cursor_over_app_window(self, cursor_global: QPoint) -> bool:
        widget_under: Optional[QWidget] = QApplication.widgetAt(cursor_global)
        return (
            widget_under is not None
            and widget_under.window() not in self.entity_manager.active_worlds
        )

    def _hits_interactive_scene_item(self, cursor_global: QPoint) -> bool:
        local_pos: QPoint = self.view.mapFromGlobal(cursor_global)
        scene_pos: QPointF = self.view.mapToScene(local_pos)
        items: list[QGraphicsItem] = self.scene.items(
            scene_pos,
            Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder,
            self.view.transform(),
        )
        for item in items:
            if item == self.capture_item or self._is_item_passthrough(item):
                continue
            return True
        return False

    def _should_capture_pointer(self, cursor_global: QPoint) -> bool:
        """Returns True when the pointer should hit this overlay instead of passing through."""
        if (
            self.entity_manager.spawning_system.is_active or
            self.is_sandbox_tool_active
        ):
            return not self._is_cursor_over_app_window(cursor_global)

        if self._sandbox is not None and self._sandbox._brush_down:
            return True
        for obj in (*self.active_entities, *self.active_items, *self.active_structures):
            if obj.is_dragged:
                return True

        if not self._overlay().geometry().contains(cursor_global):
            return False
        return self._hits_interactive_scene_item(cursor_global)

    def _sync_os_click_through(
        self, cursor_global: Optional[QPoint] = None
    ) -> None:
        pt: QPoint = cursor_global if cursor_global is not None else QCursor.pos()
        wants_click_through: bool = not self._should_capture_pointer(pt)
        if wants_click_through == self._os_click_through:
            return
        self._os_click_through = wants_click_through
        if (
            sys.platform == "win32" and
            QGuiApplication.platformName() == "windows" and
            self._overlay().isVisible()
        ):
            set_hwnd_click_through(int(self._overlay().winId()), wants_click_through)

    def _handle_wm_nchittest(self, x: int, y: int) -> tuple[bool, int]:
        cursor_global = QPoint(x, y)
        if (
            self.entity_manager.spawning_system.is_active or
            self.is_sandbox_tool_active
        ):
            hit = (
                HTTRANSPARENT
                if self._is_cursor_over_app_window(cursor_global)
                else HTCLIENT
            )
            return True, hit

        if self._hits_interactive_scene_item(cursor_global):
            return True, HTCLIENT
        return True, HTTRANSPARENT
