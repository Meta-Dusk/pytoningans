"""Tests for shared AsyncTaskWorker, run_async_task, and non-blocking UI flows."""
from __future__ import annotations

import threading, time
import urllib.request
from typing import TYPE_CHECKING
from unittest.mock import patch

from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QWidget

from pytoningans.ui.mod_browser.auth.manager import AuthManager
from pytoningans.ui.mod_browser.auth.models import AuthSession, UserProfile
from pytoningans.ui.sprite_editor.combiner_panel import (
    SheetCombinerPanel,
    _SourceEntry,
)
from pytoningans.ui.sprite_editor.tools_panel import SheetToolsPanel
from pytoningans.utils.workers import (
    _ACTIVE_WORKERS,
    run_async_task,
    wait_for_active_workers,
)

if TYPE_CHECKING:
    from typing import Any
    from PySide6.QtWidgets import QApplication


def _pump_until(app: QApplication, predicate: Any, timeout_sec: float = 3.0) -> bool:
    deadline: float = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(predicate())


def test_run_async_task_executes_off_main_thread_and_delivers_on_main(
    qapp: QApplication,
) -> None:
    main_tid: int = threading.get_ident()
    seen: dict[str, Any] = {}
    done: list[bool] = []

    def _work() -> int:
        seen["worker_tid"] = threading.get_ident()
        time.sleep(0.02)
        return 42

    def _on_success(val: object) -> None:
        seen["callback_tid"] = threading.get_ident()
        seen["value"] = val

    def _on_finished() -> None:
        done.append(True)

    run_async_task(_work, on_success=_on_success, on_finished=_on_finished)
    assert _pump_until(qapp, lambda: bool(done))
    assert seen["worker_tid"] != main_tid
    assert seen["callback_tid"] == main_tid
    assert seen["value"] == 42
    assert wait_for_active_workers(1000)


def test_run_async_task_handles_errors_cleanly(qapp: QApplication) -> None:
    errors: list[Exception] = []
    finished: list[bool] = []

    def _boom() -> None:
        raise ValueError("expected async boom")

    run_async_task(
        _boom,
        on_error=lambda exc: errors.append(exc),
        on_finished=lambda: finished.append(True),
    )
    assert _pump_until(qapp, lambda: bool(finished))
    assert len(errors) == 1
    assert isinstance(errors[0], ValueError)
    assert "expected async boom" in str(errors[0])


def test_run_async_task_skips_callbacks_when_guard_deleted(
    qapp: QApplication,
) -> None:
    guard = QWidget()
    gate = threading.Event()
    called: list[str] = []

    def _work() -> str:
        gate.wait(timeout=2.0)
        return "late"

    run_async_task(
        _work,
        on_success=lambda _v: called.append("success"),
        on_error=lambda _e: called.append("error"),
        on_finished=lambda: called.append("finished"),
        guard=guard,
    )
    guard.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    gate.set()
    assert wait_for_active_workers(2000)
    qapp.processEvents()
    assert called == []


def test_wait_for_active_workers_drains_and_clears_tracking(
    qapp: QApplication,
) -> None:
    gate = threading.Event()
    run_async_task(lambda: gate.wait(timeout=2.0))
    time.sleep(0.02)
    gate.set()
    assert wait_for_active_workers(2000)
    qapp.processEvents()
    assert not _ACTIVE_WORKERS


def test_auth_sign_out_is_non_blocking(qapp: QApplication) -> None:
    auth = AuthManager()
    auth._config.supabase_url = "https://example.supabase.co"
    auth._config.supabase_pub_key = "test-anon-key"
    auth._store.current_session = AuthSession(
        access_token="live_test_token",
        refresh_token="refresh_token",
        user=UserProfile(id="user-1", username="Tester", email="t@example.com"),
    )
    emitted: list[object] = []
    auth.auth_state_changed.connect(lambda user: emitted.append(user))

    logout_started = threading.Event()

    def _slow_urlopen(*_args: Any, **_kwargs: Any) -> Any:
        logout_started.set()
        time.sleep(0.5)
        raise TimeoutError("simulated slow logout")

    with (
        patch.object(auth._store, "save"),
        patch.object(urllib.request, "urlopen", side_effect=_slow_urlopen),
    ):
        t0: float = time.monotonic()
        auth.sign_out()
        elapsed: float = time.monotonic() - t0

    assert elapsed < 0.2
    assert auth._store.current_session is None
    assert emitted == [None]
    assert logout_started.wait(timeout=1.0)


def test_sprite_editor_tools_and_combiner_run_async(qapp: QApplication) -> None:
    main_tid: int = threading.get_ident()
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 0, 0, 255))

    tools = SheetToolsPanel()
    tools.sync_state(32, 32, 2, 1)
    tools.set_image_getter(lambda: img)
    transformed: list[tuple[QImage, str, int]] = []
    tools.image_transformed.connect(
        lambda out, label: transformed.append((out, label, threading.get_ident()))
    )
    tools._on_flip(horizontal=True)
    assert _pump_until(qapp, lambda: len(transformed) == 1)
    out_img, out_label, out_tid = transformed[0]
    assert out_label == "Flip frames horizontally"
    assert out_tid == main_tid
    assert out_img.size() == img.size()

    combiner = SheetCombinerPanel(lambda: (img, 2, 1, "test.png"))
    combiner._append_entry(_SourceEntry(label="a", image=img.copy(), columns=2, rows=1))
    combiner._append_entry(_SourceEntry(label="b", image=img.copy(), columns=2, rows=1))
    combined: list[tuple[Any, int]] = []
    combiner.combine_applied.connect(
        lambda res: combined.append((res, threading.get_ident()))
    )
    combiner._on_combine_clicked()
    assert _pump_until(qapp, lambda: len(combined) == 1)
    comb_res, comb_tid = combined[0]
    assert comb_res.success
    assert comb_tid == main_tid
    assert comb_res.image is not None

    assert wait_for_active_workers(2000)
    tools.deleteLater()
    combiner.deleteLater()
    qapp.processEvents()
