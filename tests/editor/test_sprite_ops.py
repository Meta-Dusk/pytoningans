"""Unit tests for pure-core sprite sheet operations and SpriteEditorWindow lifecycle."""
from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from pytoningans.core.mod_manager.sprite_ops import (
    MAX_SPRITE_SHEET_DIM,
    CellAlignment,
    CombineLayoutMode,
    CombineSheetResult,
    CombineSheetSpec,
    CombineSourceSheet,
    combine_sprite_sheets,
    pad_or_crop_cells,
    scale_sheet_image,
    transform_sheet_cells,
    trim_and_normalize_cells,
)
from pytoningans.ui.sprite_editor import SpriteEditorWindow

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication


def _solid_image(w: int, h: int, color: QColor) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(color)
    return img


def test_combine_stack_rows_mixed_sizes_and_alignment() -> None:
    s1 = CombineSourceSheet(
        label="walk",
        image=_solid_image(32, 16, QColor(255, 0, 0, 255)),
        columns=2,
        rows=1,
    )
    s2 = CombineSourceSheet(
        label="idle",
        image=_solid_image(36, 24, QColor(0, 255, 0, 255)),
        columns=3,
        rows=1,
    )
    res = combine_sprite_sheets(
        CombineSheetSpec(
            sources=(s1, s2),
            layout_mode=CombineLayoutMode.STACK_ROWS,
            alignment=CellAlignment.BOTTOM_CENTER,
            padding_px=2,
        )
    )
    assert res.success is True
    assert res.image is not None
    assert (res.columns, res.rows) == (3, 2)
    assert (res.cell_width, res.cell_height) == (20, 28)
    assert (res.image.width(), res.image.height()) == (60, 56)
    assert len(res.row_mappings) == 2
    assert res.row_mappings[0].label == "walk"
    assert res.row_mappings[1].end_frame == 2
    # Bottom-center check: red cell (16x16) sits at bottom of row 0 with 2px bottom pad
    assert res.image.pixelColor(10, 25) == QColor(255, 0, 0, 255)
    assert res.image.pixelColor(10, 0).alpha() == 0


def test_combine_horizontal_and_pack_grid_and_errors() -> None:
    s1 = CombineSourceSheet(
        label="a", image=_solid_image(20, 10, QColor(10, 20, 30, 255)), columns=2, rows=1
    )
    s2 = CombineSourceSheet(
        label="b", image=_solid_image(10, 10, QColor(40, 50, 60, 255)), columns=1, rows=1
    )

    horiz = combine_sprite_sheets(
        CombineSheetSpec(
            sources=(s1, s2),
            layout_mode=CombineLayoutMode.APPEND_HORIZONTAL,
        )
    )
    assert horiz.success is True
    assert (horiz.columns, horiz.rows) == (3, 1)

    packed = combine_sprite_sheets(
        CombineSheetSpec(
            sources=(s1, s2),
            layout_mode=CombineLayoutMode.PACK_GRID,
            target_columns=2,
        )
    )
    assert packed.success is True
    assert (packed.columns, packed.rows) == (2, 2)

    empty = combine_sprite_sheets(CombineSheetSpec(sources=()))
    assert empty.success is False

    too_big = combine_sprite_sheets(
        CombineSheetSpec(
            sources=(s1,),
            cell_width=MAX_SPRITE_SHEET_DIM + 1,
            cell_height=10,
        )
    )
    assert too_big.success is False


def test_trim_and_normalize_cells() -> None:
    sheet: QImage = _solid_image(40, 20, QColor(Qt.GlobalColor.transparent))
    # Cell 0: 4x6 opaque block inside 20x20
    for y in range(7, 13):
        for x in range(8, 12):
            sheet.setPixelColor(x, y, QColor(255, 100, 0, 255))
    # Cell 1: 6x4 opaque block inside 20x20
    for y in range(10, 14):
        for x in range(25, 31):
            sheet.setPixelColor(x, y, QColor(0, 100, 255, 255))

    res = trim_and_normalize_cells(
        sheet, 2, 1, padding_px=1, alignment=CellAlignment.CENTER
    )
    assert res.success is True
    assert res.image is not None
    # Max tight bounds: width=6, height=6 -> with 1px padding each side = 8x8
    assert (res.cell_width, res.cell_height) == (8, 8)
    assert (res.image.width(), res.image.height()) == (16, 8)


def test_pad_crop_flip_and_scale_cells() -> None:
    img: QImage = _solid_image(20, 10, QColor(0, 0, 0, 0))
    # Mark top-left pixel of cell 0 red and top-right pixel of cell 0 blue
    img.setPixelColor(0, 0, QColor(255, 0, 0, 255))
    img.setPixelColor(9, 0, QColor(0, 0, 255, 255))
    # Mark cell 1 green
    img.setPixelColor(10, 0, QColor(0, 255, 0, 255))

    padded = pad_or_crop_cells(
        img, 2, 1, new_cell_w=14, new_cell_h=14, alignment=CellAlignment.TOP_LEFT
    )
    assert padded.success is True and padded.image is not None
    assert (padded.image.width(), padded.image.height()) == (28, 14)
    assert padded.image.pixelColor(0, 0) == QColor(255, 0, 0, 255)
    assert padded.image.pixelColor(14, 0) == QColor(0, 255, 0, 255)

    flipped_h = transform_sheet_cells(img, 2, 1, flip_horizontal=True)
    assert flipped_h.success is True and flipped_h.image is not None
    assert flipped_h.image.pixelColor(9, 0) == QColor(255, 0, 0, 255)
    assert flipped_h.image.pixelColor(0, 0) == QColor(0, 0, 255, 255)
    # Cell 1 green pixel moved to right edge of cell 1 (x=19)
    assert flipped_h.image.pixelColor(19, 0) == QColor(0, 255, 0, 255)

    flipped_v = transform_sheet_cells(img, 2, 1, flip_vertical=True)
    assert flipped_v.success is True and flipped_v.image is not None
    assert flipped_v.image.pixelColor(0, 9) == QColor(255, 0, 0, 255)

    scaled = scale_sheet_image(img, 40, 20, smooth=False)
    assert scaled.success is True and scaled.image is not None
    assert (scaled.image.width(), scaled.image.height()) == (40, 20)
    assert scaled.image.pixelColor(0, 0) == QColor(255, 0, 0, 255)


def test_sprite_editor_window_lifecycle_and_undo_redo(qapp: QApplication) -> None:
    _ = qapp
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        win = SpriteEditorWindow()
        win.show()

        img_a: QImage = _solid_image(16, 16, QColor(255, 0, 0, 255))
        img_b: QImage = _solid_image(16, 16, QColor(0, 255, 0, 255))
        combined = combine_sprite_sheets(
            CombineSheetSpec(
                sources=(
                    CombineSourceSheet(label="a", image=img_a),
                    CombineSourceSheet(label="b", image=img_b),
                ),
                layout_mode=CombineLayoutMode.STACK_ROWS,
            )
        )
        assert isinstance(combined, CombineSheetResult) and combined.image is not None

        win._on_combine_applied(combined)
        assert win.has_unsaved_changes() is True
        assert win._current_image is not None
        assert (win._columns, win._rows) == (1, 2)

        win.undo()
        assert win.has_unsaved_changes() is False
        assert win._current_image is None

        win.redo()
        assert win.has_unsaved_changes() is True
        assert win._current_image is not None

        win.force_close()
        win.deleteLater()

    runtime_warns: list[warnings.WarningMessage] = [
        w for w in caught if issubclass(w.category, RuntimeWarning)
    ]
    assert runtime_warns == []


def test_canvas_zoom_pan_and_resize_presets(qapp: QApplication) -> None:
    _ = qapp
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QMouseEvent, QWheelEvent
    from pytoningans.ui.mod_editor.resize_dialog import ResizeSpriteDialog
    from pytoningans.ui.sprite_editor.canvas import SpriteSheetCanvas

    canvas = SpriteSheetCanvas()
    canvas.resize(600, 400)
    canvas.set_sheet(_solid_image(100, 50, QColor(255, 0, 0, 255)), 2, 1)
    canvas.fit_to_viewport()
    assert canvas.zoom() > 1.0

    # Plain scroll-wheel zoom (no Ctrl modifier needed)
    zoom_before: float = canvas.zoom()
    wheel_up = QWheelEvent(
        QPointF(300.0, 200.0),
        QPointF(300.0, 200.0),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    canvas.wheelEvent(wheel_up)
    assert canvas.zoom() > zoom_before

    # Middle-mouse pan shifts pan_offset
    pan_before: QPoint = canvas.pan_offset()
    press = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(200.0, 200.0),
        QPointF(200.0, 200.0),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.MiddleButton,
        Qt.KeyboardModifier.NoModifier,
    )
    move = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(240.0, 180.0),
        QPointF(240.0, 180.0),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.MiddleButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(240.0, 180.0),
        QPointF(240.0, 180.0),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    canvas.mousePressEvent(press)
    canvas.mouseMoveEvent(move)
    canvas.mouseReleaseEvent(release)
    assert canvas.pan_offset() == pan_before + QPoint(40, -20)

    # Preset buttons are not hardcoded to clipped 48px width
    dlg = ResizeSpriteDialog(270, 30, 9, 1, False)
    assert dlg.minimumWidth() >= 440
    for btn in dlg.preset_buttons:
        assert btn.objectName() == "RowBtn"
        assert btn.maximumWidth() > 48
    dlg.close()
