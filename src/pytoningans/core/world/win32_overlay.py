"""Win32 overlay geometry, auto-hide taskbar edge, and click-through helpers."""
from __future__ import annotations

import ctypes, sys
from ctypes import wintypes
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen

__all__ = [
    "compute_overlay_geometry",
    "get_autohide_taskbar_edge",
    "set_hwnd_click_through",
]

_ABM_GETSTATE: int = 0x00000004
_ABM_GETTASKBARPOS: int = 0x00000005
_ABS_AUTOHIDE: int = 0x00000001
_ABE_LEFT: int = 0
_ABE_TOP: int = 1
_ABE_RIGHT: int = 2
_ABE_BOTTOM: int = 3
_GWL_EXSTYLE: int = -20
_WS_EX_TRANSPARENT: int = 0x00000020


class _APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
    ]


def set_hwnd_click_through(hwnd: int, enabled: bool) -> None:
    """Toggles Win32 WS_EX_TRANSPARENT on a layered overlay HWND (64-bit safe)."""
    if sys.platform != "win32" or hwnd == 0:
        return
    try:
        user32 = ctypes.windll.user32
        get_ptr = user32.GetWindowLongPtrW
        set_ptr = user32.SetWindowLongPtrW
        get_ptr.argtypes = [wintypes.HWND, ctypes.c_int]
        get_ptr.restype = ctypes.c_ssize_t
        set_ptr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_ptr.restype = ctypes.c_ssize_t
        ex_style: int = int(get_ptr(wintypes.HWND(hwnd), _GWL_EXSTYLE))
        new_style: int = (
            (ex_style | _WS_EX_TRANSPARENT)
            if enabled
            else (ex_style & ~_WS_EX_TRANSPARENT)
        )
        if new_style != ex_style:
            set_ptr(wintypes.HWND(hwnd), _GWL_EXSTYLE, new_style)
    except Exception:
        pass


def get_autohide_taskbar_edge() -> Optional[int]:
    """Returns the edge (ABE_*) of the Windows auto-hide taskbar if active, else None."""
    if sys.platform != "win32":
        return None
    try:
        abd = _APPBARDATA()
        abd.cbSize = ctypes.sizeof(_APPBARDATA)
        state = ctypes.windll.shell32.SHAppBarMessage(_ABM_GETSTATE, ctypes.byref(abd))
        if state & _ABS_AUTOHIDE:
            ctypes.windll.shell32.SHAppBarMessage(_ABM_GETTASKBARPOS, ctypes.byref(abd))
            return int(abd.uEdge)
    except Exception:
        return None
    return None


def compute_overlay_geometry(screen: QScreen) -> QRect:
    """
    Computes overlay bounds that exclude docked taskbars and avoid matching
    the full monitor rect (which triggers Windows DWM fullscreen detection
    and blocks auto-hide taskbar hover triggers).
    """
    avail: QRect = screen.availableGeometry()
    full: QRect = screen.geometry()
    if avail != full:
        return avail

    edge: Optional[int] = get_autohide_taskbar_edge()
    if edge == _ABE_LEFT:
        return avail.adjusted(2, 0, 0, 0)
    if edge == _ABE_TOP:
        return avail.adjusted(0, 2, 0, 0)
    if edge == _ABE_RIGHT:
        return avail.adjusted(0, 0, -2, 0)
    return avail.adjusted(0, 0, 0, -2)
