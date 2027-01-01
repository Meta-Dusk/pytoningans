from __future__ import annotations

import ctypes, os
from ctypes import Array, wintypes
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QObject, QRect, QRunnable, Signal
from PySide6.QtGui import QRegion

from .settings import SettingsManager, WindowCollisionMode

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from .api import Pos2D


@dataclass(frozen=True, slots=True, kw_only=True)
class WindowMoveResult:
    """Lightweight DTO describing the result of moving an OS desktop window."""

    success: bool
    dx: int = 0
    dy: int = 0


user32: ctypes.WinDLL = ctypes.windll.user32
dwmapi: ctypes.WinDLL = ctypes.windll.dwmapi

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
WS_MAXIMIZE = 0x01000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TRANSPARENT = 0x00000020
GWL_STYLE = -16
GWL_EXSTYLE = -20

_MIN_VISIBLE_SLICE = 24

SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_ASYNCWINDOWPOS = 0x4000

_DESKTOP_READOBJECTS = 0x0001

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HDESK
user32.CloseDesktop.argtypes = [wintypes.HDESK]
user32.CloseDesktop.restype = wintypes.BOOL
user32.EnumDesktopWindows.argtypes = [wintypes.HDESK, WNDENUMPROC, wintypes.LPARAM]
user32.EnumDesktopWindows.restype = wintypes.BOOL
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [
    wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR
]
user32.FindWindowExW.restype = wintypes.HWND

MONITOR_DEFAULTTONEAREST = 2

class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]

IGNORED_WINDOW_TITLES = {
    "Program Manager",
    "Settings",
    "Windows Input Experience",
    "Battery Meter",
    "Network Flyout",
    "Volume Control",
}


class TrackedWindow:
    """Represents an active interactive desktop window with its native handle and bounds."""

    def __init__(self, hwnd: wintypes.HWND | int, title: str, rect: QRect) -> None:
        self.hwnd: int = int(hwnd)
        self.title: str = title
        self.rect: QRect = rect

    def __iter__(self) -> Iterator[str | QRect]:
        yield self.title
        yield self.rect

    def __repr__(self) -> str:
        return f"TrackedWindow(hwnd={self.hwnd}, title={self.title!r}, rect={self.rect})"


def resolve_occluded_windows(
    raw_windows: list[tuple[int, str, QRect, bool, Optional[QRect]]],
    collision_mode: str = WindowCollisionMode.ACCURATE,
) -> list[TrackedWindow]:
    """
    Filters and optionally clips front-to-back desktop windows against occluding
    windows in front of them (such as maximized windows or overlapping foreground apps).
    """
    visible_windows: list[TrackedWindow] = []
    covered_region = QRegion()

    for hwnd, title, win_rect, is_occluder_only, clamp_rect in raw_windows:
        occluder_rect: QRect = (
            win_rect.intersected(clamp_rect)
            if clamp_rect is not None and not clamp_rect.isEmpty()
            else win_rect
        )

        if is_occluder_only:
            if not occluder_rect.isEmpty():
                covered_region = covered_region.united(QRegion(occluder_rect))
            continue

        win_region = QRegion(win_rect)
        if collision_mode == WindowCollisionMode.UNOCCLUDED_ONLY:
            if win_region.intersected(covered_region).isEmpty():
                visible_windows.append(TrackedWindow(hwnd, title, win_rect))
        else:
            visible_region: QRegion = win_region.subtracted(covered_region)
            if not visible_region.isEmpty():
                for sub_rect in cast("Iterable[QRect]", visible_region):
                    if (
                        sub_rect.width() >= _MIN_VISIBLE_SLICE and
                        sub_rect.height() >= _MIN_VISIBLE_SLICE
                    ):
                        visible_windows.append(TrackedWindow(hwnd, title, sub_rect))

        if not occluder_rect.isEmpty():
            covered_region = covered_region.united(QRegion(occluder_rect))

    return visible_windows


def query_raw_interactive_windows() -> list[
    tuple[int, str, QRect, bool, Optional[QRect]]
]:
    """
    Thread-safe Win32/DWM window enumeration returning raw window bounds
    without invoking GUI `QRegion` occlusion math.
    """
    my_pid: int = os.getpid()
    raw_windows: list[tuple[int, str, QRect, bool, Optional[QRect]]] = []

    def enum_cb(hwnd: wintypes.HWND, lparam: wintypes.LPARAM) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True

        # Check own PID (skip our own overlay, hub, and context menu windows)
        pid: ctypes.c_ulong = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == my_pid:
            return True

        # Check cloaked (Windows 10/11 virtual desktops and suspended UWP apps)
        cloaked = ctypes.c_int(0)
        dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        if cloaked.value != 0:
            return True

        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & (WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT):
            return True

        # Check title
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf: Array[ctypes.c_wchar] = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title: str = buf.value.strip()

        if not title or title in IGNORED_WINDOW_TITLES:
            return True

        # Get visual frame bounds (accurate without invisible resize drop shadows)
        rect = wintypes.RECT()
        hr = dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
        )
        if hr != 0:
            user32.GetWindowRect(hwnd, ctypes.byref(rect))

        w: int = rect.right - rect.left
        h: int = rect.bottom - rect.top
        if w <= 100 or h <= 80:
            return True

        is_maximized_or_covering: bool = bool(style & WS_MAXIMIZE)
        monitor_clamp_rect: Optional[QRect] = None

        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                mon_w: int = mi.rcMonitor.right - mi.rcMonitor.left
                mon_h: int = mi.rcMonitor.bottom - mi.rcMonitor.top
                monitor_clamp_rect = QRect(
                    mi.rcMonitor.left, mi.rcMonitor.top, mon_w, mon_h
                )
                if (
                    rect.left <= mi.rcMonitor.left
                    and rect.top <= mi.rcMonitor.top
                    and rect.right >= mi.rcMonitor.right
                    and rect.bottom >= mi.rcMonitor.bottom
                ):
                    is_maximized_or_covering = True
                elif (
                    rect.left <= mi.rcWork.left
                    and rect.top <= mi.rcWork.top
                    and rect.right >= mi.rcWork.right
                    and rect.bottom >= mi.rcWork.bottom
                ):
                    is_maximized_or_covering = True

        raw_windows.append((
            int(hwnd),
            title,
            QRect(rect.left, rect.top, w, h),
            is_maximized_or_covering,
            monitor_clamp_rect,
        ))
        return True

    cb: ctypes._CFunctionType = WNDENUMPROC(enum_cb)
    hdesk: Optional[int] = None
    try:
        try:
            hdesk = user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
        except Exception:
            hdesk = None
        if hdesk:
            user32.EnumDesktopWindows(hdesk, cb, 0)
        else:
            user32.EnumWindows(cb, 0)
    finally:
        if hdesk:
            try:
                user32.CloseDesktop(hdesk)
            except Exception:
                pass

    return raw_windows


def query_interactive_windows(
    collision_mode: str = WindowCollisionMode.ACCURATE,
) -> list[TrackedWindow]:
    """
    Queries all visible, non-maximized, interactive application
    windows in virtual screen coordinates, ignoring or clipping occluded regions.
    """
    return resolve_occluded_windows(
        query_raw_interactive_windows(), collision_mode=collision_mode
    )


class WindowTrackWorkerSignals(QObject):
    """Signals emitted by `WindowTrackWorker` upon completing Win32 polling."""

    finished = Signal(list, list, str, bool, bool)


class WindowTrackWorker(QRunnable):
    """Background worker polling Win32 desktop windows and taskbars off the UI thread."""

    def __init__(
        self,
        *,
        collision_mode: str,
        poll_windows: bool,
        poll_taskbars: bool,
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.signals = WindowTrackWorkerSignals()
        self._collision_mode: str = collision_mode
        self._poll_windows: bool = poll_windows
        self._poll_taskbars: bool = poll_taskbars

    def run(self) -> None:
        raw_windows: list[tuple[int, str, QRect, bool, Optional[QRect]]] = (
            query_raw_interactive_windows() if self._poll_windows else []
        )
        taskbars: list[QRect] = query_taskbar_rects() if self._poll_taskbars else []
        self.signals.finished.emit(
            raw_windows,
            taskbars,
            self._collision_mode,
            self._poll_windows,
            self._poll_taskbars,
        )


def query_taskbar_rects() -> list[QRect]:
    """Queries screen-space bounds for primary and secondary Windows taskbars."""
    rects: list[QRect] = []
    try:
        hwnds: list[int] = []
        primary = user32.FindWindowW("Shell_TrayWnd", None)
        if primary is not None:
            hwnds.append(int(primary))

        sec = user32.FindWindowExW(None, None, "Shell_SecondaryTrayWnd", None)
        while sec:
            hwnds.append(int(sec))
            sec = user32.FindWindowExW(None, sec, "Shell_SecondaryTrayWnd", None)

        for hwnd in hwnds:
            if not user32.IsWindowVisible(hwnd):
                continue
            wr = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(wr)):
                continue
            w: int = wr.right - wr.left
            h: int = wr.bottom - wr.top
            if w > 0 and h > 0:
                rects.append(QRect(wr.left, wr.top, w, h))
    except Exception:
        return []
    return rects


class WindowTracker(QObject):
    """Tracks visible non-maximized desktop windows and maps them to local screen viewports."""

    def __init__(self) -> None:
        super().__init__()
        self.active_global_windows: list[TrackedWindow] = []
        self.active_global_taskbars: list[QRect] = []

    def apply_taskbar_rects(self, rects: list[QRect]) -> list[QRect]:
        """Applies taskbar bounds polled on a background worker."""
        self.active_global_taskbars = rects
        return self.active_global_taskbars

    def apply_raw_windows(
        self,
        raw_windows: list[tuple[int, str, QRect, bool, Optional[QRect]]],
        collision_mode: str,
    ) -> list[TrackedWindow]:
        """Resolves occlusion on the UI thread from worker-polled raw window rects."""
        self.active_global_windows = resolve_occluded_windows(
            raw_windows, collision_mode=collision_mode
        )
        return self.active_global_windows

    def update_taskbars(self) -> list[QRect]:
        """Refreshes global taskbar window bounds."""
        self.active_global_taskbars = query_taskbar_rects()
        return self.active_global_taskbars

    def get_local_taskbar_rects_for_screen(
        self, screen_geom: QRect, *, min_intrusion: int = 4
    ) -> list[QRect]:
        """
        Maps global taskbar rects into screen-local coordinates and filters out
        thin auto-hide trigger slivers smaller than `min_intrusion` pixels.
        """
        local_bars: list[QRect] = []
        screen_bounds = QRect(0, 0, screen_geom.width(), screen_geom.height())
        for global_rect in self.active_global_taskbars:
            local_rect = QRect(
                global_rect.x() - screen_geom.x(),
                global_rect.y() - screen_geom.y(),
                global_rect.width(),
                global_rect.height(),
            )
            clipped: QRect = local_rect.intersected(screen_bounds)
            if (
                not clipped.isEmpty() and
                clipped.width() >= min_intrusion and
                clipped.height() >= min_intrusion
            ):
                local_bars.append(clipped)
        return local_bars

    def update(self, collision_mode: Optional[str] = None) -> list[TrackedWindow]:
        """Refreshes the active desktop window list."""
        mode: str = (
            collision_mode
            if collision_mode is not None else
            SettingsManager.get().settings.window_collision_mode
        )
        self.active_global_windows = query_interactive_windows(collision_mode=mode)
        return self.active_global_windows

    def get_local_windows_for_screen(
        self, screen_geom: QRect
    ) -> list[tuple[TrackedWindow, QRect]]:
        """
        Maps global window bounds into a specific screen's local scene coordinates.
        """
        local_entries: list[tuple[TrackedWindow, QRect]] = []
        screen_bounds = QRect(0, 0, screen_geom.width(), screen_geom.height())

        for tracked_win in self.active_global_windows:
            global_rect: QRect = tracked_win.rect
            local_x: int = global_rect.x() - screen_geom.x()
            local_y: int = global_rect.y() - screen_geom.y()
            local_rect = QRect(
                local_x, local_y,
                global_rect.width(), global_rect.height()
            )

            if local_rect.intersects(screen_bounds):
                local_entries.append((tracked_win, local_rect))

        return local_entries

    def get_local_window_rects_for_screen(self, screen_geom: QRect) -> list[QRect]:
        """
        Maps global window bounds into a specific screen's local scene coordinates.
        """
        return [
            lr for _, lr in self.get_local_windows_for_screen(screen_geom)
        ]

    def move_window(self, hwnd: int, dx: int, dy: int) -> WindowMoveResult:
        """
        Moves the desktop window associated with `hwnd` by (dx, dy) pixels.
        Clamps the new window position to the monitor's work area.
        """
        if not user32.IsWindow(hwnd):
            return WindowMoveResult(success=False)

        # Retrieve current visual frame bounds
        rect = wintypes.RECT()
        hr = dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect), ctypes.sizeof(rect)
        )
        if hr != 0:
            user32.GetWindowRect(hwnd, ctypes.byref(rect))

        curr_x: int = rect.left
        curr_y: int = rect.top
        w: int = rect.right - rect.left
        h: int = rect.bottom - rect.top

        # Clamp against monitor work area
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                work_left = mi.rcWork.left
                work_right = mi.rcWork.right
                work_top = mi.rcWork.top
                work_bottom = mi.rcWork.bottom

                target_x: int = curr_x + dx
                target_y: int = curr_y + dy

                clamped_x = max(work_left, min(target_x, work_right - w))
                clamped_y = max(work_top, min(target_y, work_bottom - h))
            else:
                clamped_x = curr_x + dx
                clamped_y = curr_y + dy
        else:
            clamped_x = curr_x + dx
            clamped_y = curr_y + dy

        actual_dx = clamped_x - curr_x
        actual_dy = clamped_y - curr_y

        if actual_dx == 0 and actual_dy == 0:
            return WindowMoveResult(success=False)

        flags = SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS
        success = bool(user32.SetWindowPos(hwnd, 0, clamped_x, clamped_y, 0, 0, flags))
        if success:
            for tw in self.active_global_windows:
                if tw.hwnd != hwnd:
                    continue
                tw.rect.translate(actual_dx, actual_dy)
        return WindowMoveResult(success=success, dx=actual_dx, dy=actual_dy)
    
    def check_point_collision(
        self, point: Pos2D, screen_geom: Optional[QRect] = None
    ) -> bool:
        """
        Checks if a 2D coordinate falls within any active desktop window bounds.
        If screen_geom is provided, converts local screen scene points to global coordinates.
        """
        px = int(point.x)
        py = int(point.y)

        # Offset local scene points to global desktop coordinates for multi-monitor support
        if screen_geom is not None:
            px += screen_geom.x()
            py += screen_geom.y()

        for tracked_win in self.active_global_windows:
            if tracked_win.rect.contains(px, py):
                return True

        return False
