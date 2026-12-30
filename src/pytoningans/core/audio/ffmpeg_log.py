"""FFmpeg C-level log suppression helper for Qt6 Multimedia's FFmpeg backend."""
from __future__ import annotations

import ctypes, sys
from pathlib import Path

_ffmpeg_log_configured: bool = False


def silence_ffmpeg_verbose_logs() -> None:
    """Sets FFmpeg's `av_log` level to `AV_LOG_FATAL` (8) once per process to suppress stderr spam."""
    global _ffmpeg_log_configured
    if _ffmpeg_log_configured:
        return
    _ffmpeg_log_configured = True

    search_roots: list[Path] = [Path(sys.executable).parent]
    try:
        import PySide6

        search_roots.insert(0, Path(PySide6.__file__).parent)
    except Exception:
        pass

    patterns: tuple[str, ...] = ("*avutil*.dll", "libavutil*.so*", "libavutil*.dylib")
    for root in search_roots:
        if not root.is_dir():
            continue
        for pat in patterns:
            for candidate in root.glob(pat):
                try:
                    lib = ctypes.CDLL(str(candidate))
                    lib.av_log_set_level.argtypes = [ctypes.c_int]
                    lib.av_log_set_level.restype = None
                    lib.av_log_set_level(8)  # AV_LOG_FATAL
                    return
                except (OSError, AttributeError, ValueError):
                    continue
