"""Unit tests for pure-core pixel operations and SpriteEditorWindow drawing/isolation."""
from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage

from pytoningans.core.mod_manager.pixel_ops import (
    BrushShape,
    PixelBrushSpec,
    draw_line_shape,
    draw_rect_shape,
    flood_fill,
    get_cell_rect,
    paint_stroke,
    replace_color,
    sample_pixel,
)
from pytoningans.ui.sprite_editor import SpriteEditorWindow

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication


def _blank(w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    return img


def test_paint_stroke_and_clip_rect() -> None:
    img = _blank(20, 10)
    red = QColor(255, 0, 0, 255)
    cell0: QRect = get_cell_rect(20, 10, 2, 1, 0, 0)
    assert cell0 == QRect(0, 0, 10, 10)

    # Stroke crosses cell boundary; clip_rect must keep cell 1 untouched
    changed = paint_stroke(
        img,
        QPoint(7, 2),
        QPoint(14, 9),
        red,
        brush=PixelBrushSpec(size=1, shape=BrushShape.SQUARE),
        clip_rect=cell0,
    )
    assert changed is True
    assert img.pixelColor(7, 2) == red
    for y in range(10):
        for x in range(10, 20):
            assert img.pixelColor(x, y).alpha() == 0

    # Circle brush stamp works cleanly
    blue = QColor(0, 0, 255, 255)
    assert paint_stroke(
        img,
        QPoint(15, 5),
        QPoint(15, 5),
        blue,
        brush=PixelBrushSpec(size=3, shape=BrushShape.CIRCLE),
    ) is True
    assert img.pixelColor(15, 5) == blue


def test_flood_fill_and_replace_color_respect_clip() -> None:
    img = _blank(20, 10)
    green = QColor(0, 255, 0, 255)
    yellow = QColor(255, 255, 0, 255)
    cell0: QRect = get_cell_rect(20, 10, 2, 1, 0, 0)

    # Fill only cell 0
    assert flood_fill(img, QPoint(2, 2), green, clip_rect=cell0) is True
    assert img.pixelColor(0, 0) == green
    assert img.pixelColor(9, 9) == green
    assert img.pixelColor(10, 0).alpha() == 0

    # Filling same color is a no-op
    assert flood_fill(img, QPoint(2, 2), green, clip_rect=cell0) is False

    # Replace green with yellow only inside cell 0 (mark pixel in cell 1 green first)
    img.setPixelColor(15, 5, green)
    assert replace_color(img, green, yellow, clip_rect=cell0) is True
    assert img.pixelColor(5, 5) == yellow
    assert img.pixelColor(15, 5) == green


def test_line_rect_and_sample_pixel() -> None:
    img = _blank(16, 16)
    white = QColor(255, 255, 255, 255)
    cyan = QColor(0, 255, 255, 255)

    assert draw_line_shape(img, QPoint(0, 0), QPoint(5, 5), white) is True
    assert sample_pixel(img, QPoint(3, 3)) == white
    assert sample_pixel(img, QPoint(99, 99)) is None

    assert draw_rect_shape(img, QPoint(8, 8), QPoint(12, 12), cyan, filled=False) is True
    assert img.pixelColor(8, 8) == cyan
    assert img.pixelColor(12, 12) == cyan
    assert img.pixelColor(10, 10).alpha() == 0

    assert draw_rect_shape(img, QPoint(8, 8), QPoint(12, 12), cyan, filled=True) is True
    assert img.pixelColor(10, 10) == cyan


def test_sprite_editor_isolation_and_draw_undo_redo(qapp: QApplication) -> None:
    _ = qapp
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        win = SpriteEditorWindow()
        win.show()

        before = _blank(32, 16)
        win._current_image = before.copy()
        win._columns = 2
        win._rows = 1
        win._sync_workspace_views()

        # Draw tab is active by default and Clip to Active Cell is checked by default
        assert win.right_tabs.currentIndex() == win._draw_tab_idx
        assert win.draw_panel.clip_cell_cb.isChecked() is True

        # Single-cell isolation toggles badge visibly
        assert win.isolated_badge.isHidden() is True
        win.draw_panel.isolate_btn.setChecked(True)
        assert win.isolated_badge.isHidden() is False
        assert "R0:C0" in win.isolated_badge.text()

        # Step to next cell updates indicator
        win.draw_panel._step_isolated_cell(1)
        assert "R0:C1" in win.isolated_badge.text()

        # Commit a pixel edit and verify Undo / Redo
        after = before.copy()
        after.setPixelColor(20, 4, QColor(255, 0, 0, 255))
        win._on_edit_committed(before, after, "Pencil stroke")
        assert win.has_unsaved_changes() is True
        assert win._current_image is not None
        assert win._current_image.pixelColor(20, 4) == QColor(255, 0, 0, 255)

        win.undo()
        assert win.has_unsaved_changes() is False
        assert win._current_image is not None
        assert win._current_image.pixelColor(20, 4).alpha() == 0

        win.redo()
        assert win.has_unsaved_changes() is True
        assert win._current_image is not None
        assert win._current_image.pixelColor(20, 4) == QColor(255, 0, 0, 255)

        # Exit isolation hides badge
        win.draw_panel.isolate_btn.setChecked(False)
        assert win.isolated_badge.isHidden() is True

        win.force_close()
        win.deleteLater()

    runtime_warns: list[warnings.WarningMessage] = [
        w for w in caught if issubclass(w.category, RuntimeWarning)
    ]
    assert runtime_warns == []
