import ctypes
from ctypes import wintypes
from typing import Optional

from PySide6.QtCore import QObject, QRunnable, Signal


HTTRANSPARENT = -1
HTCLIENT = 1
_DESKTOP_READOBJECTS = 0x0001

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32: ctypes.WinDLL = ctypes.windll.user32
_user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_user32.OpenInputDesktop.restype = wintypes.HDESK
_user32.CloseDesktop.argtypes = [wintypes.HDESK]
_user32.CloseDesktop.restype = wintypes.BOOL
_user32.EnumDesktopWindows.argtypes = [wintypes.HDESK, _WNDENUMPROC, wintypes.LPARAM]
_user32.EnumDesktopWindows.restype = wintypes.BOOL
_user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL


def fetch_visible_windows_worker() -> list[str]:
    """Background worker function querying visible window titles safely."""
    titles: list[str] = []

    def foreach_window(hwnd: wintypes.HWND, _lparam: wintypes.LPARAM) -> bool:
        if _user32.IsWindowVisible(hwnd):
            length: int = _user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                _user32.GetWindowTextW(hwnd, buff, length + 1)
                if buff.value:
                    titles.append(buff.value)
        return True

    # Keep a strong reference to the callback during execution to prevent GC crashes
    callback = _WNDENUMPROC(foreach_window)
    hdesk: Optional[int] = None
    try:
        try:
            hdesk = _user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
        except Exception:
            hdesk = None
        if hdesk:
            _user32.EnumDesktopWindows(hdesk, callback, 0)
        else:
            _user32.EnumWindows(callback, 0)
    finally:
        if hdesk:
            try:
                _user32.CloseDesktop(hdesk)
            except Exception:
                pass

    return titles


class VisionWorkerSignals(QObject):
    finished = Signal(list)


class VisionWorker(QRunnable):
    def __init__(self) -> None:
        super().__init__()
        # Keep lifetime managed by Python/EntityManager to avoid worker-thread delete
        self.setAutoDelete(False)
        self.signals = VisionWorkerSignals()

    def run(self) -> None:
        titles: list[str] = fetch_visible_windows_worker()
        self.signals.finished.emit(titles)
