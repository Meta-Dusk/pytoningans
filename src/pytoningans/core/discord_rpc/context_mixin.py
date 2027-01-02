"""Focus-aware presence context stack mixin for `DiscordRPCManager`."""
from __future__ import annotations

import weakref
from typing import TYPE_CHECKING, Any, Optional, cast

from PySide6.QtWidgets import QApplication

from .models import _PresenceContext, _QueueItem, _WindowFocusFilter

if TYPE_CHECKING:
    import queue
    import threading

    from PySide6.QtWidgets import QWidget

    from .manager import DiscordRPCManager


class _DiscordContextMixin:
    """Manages base desktop presence and focus-aware window context stacking."""

    if TYPE_CHECKING:
        _lock: threading.Lock
        _queue: queue.Queue[_QueueItem]
        _base_details: str
        _base_state: str
        _contexts: dict[str, _PresenceContext]
        _context_order: list[str]
        _installed_filters: dict[str, _WindowFocusFilter]
        _current_activity: dict[str, Any]
        _status_key: str

        @staticmethod
        def _sanitize_field(value: str) -> Optional[str]: ...
        def _snapshot_activity_locked(self) -> dict[str, Any]: ...

    @staticmethod
    def _is_widget_focused_or_no_app_focus(widget: Optional[QWidget]) -> bool:
        """
        Returns True if `widget` is currently the active app window, or if no
        other app window/menu currently holds focus.
        """
        active_win: Optional[QWidget] = QApplication.activeWindow()
        if active_win is None:
            return True
        if widget is None:
            return False
        return active_win is widget or widget.isAncestorOf(active_win)

    def _apply_effective_presence_locked(self) -> Optional[dict[str, Any]]:
        """Resolves the top active context (or base presence) and returns a snapshot if changed."""
        # Prune any garbage-collected widgets
        alive_order: list[str] = []
        for k in self._context_order:
            ctx: Optional[_PresenceContext] = self._contexts.get(k)
            if ctx is None:
                continue
            if ctx.widget_ref is not None and ctx.widget_ref() is None:
                self._contexts.pop(k, None)
                self._installed_filters.pop(k, None)
                continue
            alive_order.append(k)
        self._context_order = alive_order

        if self._context_order:
            top_ctx = self._contexts[self._context_order[-1]]
            target_details = top_ctx.details
            target_state = top_ctx.state
        else:
            target_details = self._base_details
            target_state = self._base_state

        sanitized_details = self._sanitize_field(target_details) or "Desktop Companions"
        sanitized_state = self._sanitize_field(target_state)

        changed: bool = False
        if self._current_activity.get("details") != sanitized_details:
            self._current_activity["details"] = sanitized_details
            changed = True
        if sanitized_state is not None:
            if self._current_activity.get("state") != sanitized_state:
                self._current_activity["state"] = sanitized_state
                changed = True
        elif "state" in self._current_activity:
            self._current_activity.pop("state", None)
            changed = True

        if changed and self._status_key == "connected":
            return self._snapshot_activity_locked()
        return None

    def set_base_presence(
        self,
        *,
        details: Optional[str] = None,
        state: Optional[str] = None,
    ) -> None:
        """Updates the fallback desktop presence used when no window context is active."""
        with self._lock:
            if details is not None:
                self._base_details = details
            if state is not None:
                self._base_state = state
            snapshot = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def push_context(
        self,
        key: str,
        *,
        details: str,
        state: str,
        widget: Optional[QWidget] = None,
        require_focus: bool = True,
    ) -> None:
        """
        Pushes or updates a scoped window context on the presence stack.
        When `require_focus` is True, `details` only takes over if `widget` is
        focused or no other app window is currently focused.
        """
        if widget is not None and key not in self._installed_filters:
            focus_filter = _WindowFocusFilter(
                cast("DiscordRPCManager", self), key, widget
            )
            widget.installEventFilter(focus_filter)
            self._installed_filters[key] = focus_filter

        can_promote: bool = (
            (not require_focus) or self._is_widget_focused_or_no_app_focus(widget)
        )
        widget_ref: Optional[weakref.ReferenceType[QWidget]] = (
            weakref.ref(widget) if widget is not None else None
        )

        with self._lock:
            self._contexts[key] = _PresenceContext(
                key=key,
                details=details,
                state=state,
                widget_ref=widget_ref,
            )
            if key not in self._context_order:
                if can_promote:
                    self._context_order.append(key)
                else:
                    self._context_order.insert(0, key)
            elif can_promote:
                self._context_order.remove(key)
                self._context_order.append(key)

            snapshot: Optional[dict[str, Any]] = self._apply_effective_presence_locked()

        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def activate_context(self, key: str) -> None:
        """
        Promotes an existing context to the top of the stack when its window is focused.
        """
        with self._lock:
            if key not in self._contexts:
                return
            if key in self._context_order:
                self._context_order.remove(key)
            self._context_order.append(key)
            snapshot: Optional[dict[str, Any]] = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def update_context(
        self,
        key: str,
        *,
        details: Optional[str] = None,
        state: Optional[str] = None,
    ) -> None:
        """Updates an existing context's fields without altering focus order."""
        with self._lock:
            ctx: Optional[_PresenceContext] = self._contexts.get(key)
            if ctx is None:
                return
            if details is not None:
                ctx.details = details
            if state is not None:
                ctx.state = state
            snapshot: Optional[dict[str, Any]] = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def pop_context(self, key: str) -> None:
        """
        Removes a window context from the stack and restores the next active presence.
        """
        with self._lock:
            self._contexts.pop(key, None)
            if key in self._context_order:
                self._context_order.remove(key)
            self._installed_filters.pop(key, None)
            snapshot = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))
