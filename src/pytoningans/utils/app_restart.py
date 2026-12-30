"""Cross-platform helper for relaunching PyToNingans cleanly."""
from __future__ import annotations

import os, subprocess, sys
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog
from shiboken6 import isValid

if TYPE_CHECKING:
    from PySide6.QtCore import QCoreApplication


RESTART_EXIT_CODE: int = 75
_RESTART_CHILD_ENV: str = "_PYTONINGANS_RESTART_CHILD"
_SHUTDOWN_CHIME_DELAY_MS: int = 850
_quit_requested: bool = False
_shutdown_splash: Optional[object] = None

_PYTHON_NAMES: frozenset[str] = frozenset(
    {"python", "python3", "python.exe", "pythonw.exe", "python3.exe"}
)


def is_frozen_executable() -> bool:
    """Returns True when running as a packaged/compiled executable."""
    exe_path: Path = Path(sys.executable)
    return bool(getattr(sys, "frozen", False)) or (
        exe_path.name.lower() not in _PYTHON_NAMES
    )


def build_relaunch_command() -> tuple[str, list[str]]:
    """Returns `(program, args)` to launch a fresh PyToNingans instance."""
    if is_frozen_executable():
        return sys.executable, list(sys.argv[1:])
    return sys.executable, ["-m", "pytoningans"]


def _close_all_top_level_widgets(app: QApplication) -> None:
    """Closes cached windows and dialogs cleanly so quit/restart never stalls."""
    for widget in list(app.topLevelWidgets()):
        if not isValid(widget):
            continue
        force_close_fn = getattr(widget, "force_close", None)
        if callable(force_close_fn):
            force_close_fn()
            continue
        if isinstance(widget, QDialog) and widget.isVisible():
            widget.reject()
        elif widget.isVisible():
            widget.hide()


def request_application_quit() -> bool:
    """
    Closes all cached/modal top-level windows (bypassing hide-on-close handlers),
    plays the optional shutdown chime, and exits the Qt event loop cleanly.
    """
    global _quit_requested
    app: Optional[QCoreApplication] = QApplication.instance()
    if app is None:
        return False
    if _quit_requested:
        return True
    _quit_requested = True

    if isinstance(app, QApplication):
        _close_all_top_level_widgets(app)

    from ..core.audio import AudioManager, SystemSound
    from ..core.settings import SettingsManager

    played: bool = AudioManager.get().play_system(
        SystemSound.SHUTDOWN_CHIME, cooldown_ms=0
    )

    def _finish_quit() -> None:
        global _quit_requested, _shutdown_splash
        _shutdown_splash = None
        _quit_requested = False
        app.quit()

    show_outro: bool = (
        SettingsManager.get().settings.enable_shutdown_animation and
        os.environ.get("QT_QPA_PLATFORM", "").strip().lower() != "offscreen"
    )
    if show_outro:
        global _shutdown_splash
        from ..ui.loading_screen import StartupLoadingScreen

        splash = StartupLoadingScreen()
        _shutdown_splash = splash
        splash.play_outro(duration_ms=_SHUTDOWN_CHIME_DELAY_MS, on_finished=_finish_quit)
    else:
        QTimer.singleShot(_SHUTDOWN_CHIME_DELAY_MS if played else 0, _finish_quit)
    return True


def restart_application() -> bool:
    """
    Requests a clean exit with `RESTART_EXIT_CODE` so `main()` can finish
    teardown before launching a fresh PyToNingans instance.
    """
    app: Optional[QCoreApplication] = QApplication.instance()
    if app is None:
        return False
    if isinstance(app, QApplication):
        _close_all_top_level_widgets(app)
    QTimer.singleShot(0, lambda: app.exit(RESTART_EXIT_CODE))
    return True


def handle_post_exit_restart(exit_code: int) -> int:
    """
    Launches a new PyToNingans process after teardown completes when exiting
    with `RESTART_EXIT_CODE`.

    - Packaged builds spawn detached and return `0`.
    - Terminal dev runs supervise child restarts synchronously so stdout/stderr
      stay attached and Ctrl+C / Shutdown always terminate cleanly.
    """
    if exit_code != RESTART_EXIT_CODE:
        return exit_code

    program, args = build_relaunch_command()
    if is_frozen_executable():
        try:
            subprocess.Popen(
                [program, *args],
                cwd=os.getcwd(),
                close_fds=True,
            )
            return 0
        except OSError:
            return 1

    # Child dev instances propagate RESTART_EXIT_CODE back to the supervisor.
    if os.environ.get(_RESTART_CHILD_ENV) == "1":
        return RESTART_EXIT_CODE

    env = os.environ.copy()
    env[_RESTART_CHILD_ENV] = "1"
    code: int = RESTART_EXIT_CODE
    while code == RESTART_EXIT_CODE:
        try:
            proc = subprocess.run(
                [program, *args],
                cwd=os.getcwd(),
                env=env,
            )
            code = proc.returncode
        except KeyboardInterrupt:
            return 0
        except OSError:
            return 1
    return code
