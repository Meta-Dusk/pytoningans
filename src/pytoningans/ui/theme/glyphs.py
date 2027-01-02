"""Programmatic crisp vector/pixel-friendly UI glyph renderers."""
from __future__ import annotations

import math
from enum import StrEnum, unique
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


@unique
class UiIcon(StrEnum):
    """Semantic keys for theme-tinted UI icons rendered via `ui.theme`."""

    FOLDER = "folder"
    PACK = "pack"
    PACK_UI = "pack_ui"
    PACK_LIBRARY = "pack_library"
    PACK_EXTENSION = "pack_extension"
    WARNING = "warning"
    CHECK = "check"
    CROSS = "cross"
    PENDING = "pending"
    STAR = "star"
    STAR_EMPTY = "star_empty"
    DOWNLOAD = "download"
    UPDATE = "update"
    REFRESH = "refresh"
    CLOUD = "cloud"
    FLAT_LIST = "flat_list"
    COPY = "copy"
    PASTE = "paste"
    RESET_VIEW = "reset_view"
    ARROW_LEFT = "arrow_left"
    ARROW_RIGHT = "arrow_right"
    ARROW_UP = "arrow_up"
    ARROW_DOWN = "arrow_down"
    CHEVRON_DOWN = "chevron_down"
    CHEVRON_RIGHT = "chevron_right"
    PLAY = "play"
    PAUSE = "pause"
    STOP = "stop"
    LOOP = "loop"
    EXTERNAL_LINK = "external_link"
    DOT = "dot"
    WIN_MINIMIZE = "win_minimize"
    WIN_MAXIMIZE = "win_maximize"
    WIN_RESTORE = "win_restore"
    WIN_CLOSE = "win_close"
    FILE_CODE = "file_code"
    FILE_JSON = "file_json"
    FILE_IMAGE = "file_image"
    FILE_TEXT = "file_text"
    SHIELD = "shield"
    BELL = "bell"
    ERROR_CIRCLE = "error_circle"
    POWER = "power"
    SETTINGS = "settings"
    EDIT = "edit"
    TRASH = "trash"
    PLUS = "plus"
    SUN = "sun"
    MOON = "moon"
    CAMERA = "camera"
    HELP = "help"
    LIGHTBULB = "lightbulb"
    COMPASS = "compass"
    VOLUME_ON = "volume_on"
    VOLUME_OFF = "volume_off"


_GlyphDrawer = Callable[[QPainter, QColor], None]


def _make_pen(color: QColor, width: float = 1.6) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _star_polygon(cx: float = 8.0, cy: float = 8.2, outer: float = 6.2, inner: float = 2.7) -> QPolygonF:
    points: list[QPointF] = []
    for i in range(10):
        angle: float = math.radians(-90 + i * 36)
        r: float = outer if i % 2 == 0 else inner
        points.append(QPointF(cx + math.cos(angle) * r, cy + math.sin(angle) * r))
    return QPolygonF(points)


def _draw_folder(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(2.0, 4.0)
    path.lineTo(6.2, 4.0)
    path.lineTo(7.6, 5.6)
    path.lineTo(14.0, 5.6)
    path.lineTo(14.0, 12.6)
    path.lineTo(2.0, 12.6)
    path.closeSubpath()
    p.drawPath(path)


def _draw_pack(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    top = QPolygonF([
        QPointF(8.0, 2.2),
        QPointF(13.8, 5.2),
        QPointF(8.0, 8.2),
        QPointF(2.2, 5.2),
    ])
    p.drawPolygon(top)
    p.drawLine(QPointF(2.2, 5.2), QPointF(2.2, 10.8))
    p.drawLine(QPointF(13.8, 5.2), QPointF(13.8, 10.8))
    p.drawLine(QPointF(2.2, 10.8), QPointF(8.0, 13.8))
    p.drawLine(QPointF(13.8, 10.8), QPointF(8.0, 13.8))
    p.drawLine(QPointF(8.0, 8.2), QPointF(8.0, 13.8))


def _draw_pack_ui(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(2.0, 2.6, 12.0, 10.8), 1.6, 1.6)
    p.drawLine(QPointF(2.0, 5.6), QPointF(14.0, 5.6))
    p.drawLine(QPointF(6.2, 5.6), QPointF(6.2, 13.4))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(4.0, 4.1), 0.7, 0.7)
    p.drawEllipse(QPointF(6.0, 4.1), 0.7, 0.7)


def _draw_pack_library(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.45))
    p.setBrush(Qt.BrushStyle.NoBrush)
    left_br = QPainterPath()
    left_br.moveTo(5.2, 4.6)
    left_br.lineTo(2.1, 8.0)
    left_br.lineTo(5.2, 11.4)
    p.drawPath(left_br)

    right_br = QPainterPath()
    right_br.moveTo(10.8, 4.6)
    right_br.lineTo(13.9, 8.0)
    right_br.lineTo(10.8, 11.4)
    p.drawPath(right_br)

    p.drawLine(QPointF(9.1, 3.6), QPointF(6.9, 12.4))


def _draw_pack_extension(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    body = QPainterPath()
    body.moveTo(3.0, 5.2)
    body.lineTo(6.3, 5.2)
    body.arcTo(QRectF(6.3, 2.2, 3.4, 3.4), 180.0, -180.0)
    body.lineTo(10.8, 5.2)
    body.lineTo(10.8, 6.4)
    body.arcTo(QRectF(10.8, 6.4, 3.2, 3.2), 90.0, -180.0)
    body.lineTo(10.8, 13.0)
    body.lineTo(3.0, 13.0)
    body.closeSubpath()
    p.drawPath(body)


def _draw_warning(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    tri = QPolygonF([QPointF(8.0, 2.2), QPointF(14.0, 13.4), QPointF(2.0, 13.4)])
    p.drawPolygon(tri)
    p.drawLine(QPointF(8.0, 6.2), QPointF(8.0, 9.7))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 11.6), 0.95, 0.95)


def _draw_check(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(3.0, 8.5), QPointF(6.5, 12.0))
    p.drawLine(QPointF(6.5, 12.0), QPointF(13.2, 4.4))


def _draw_cross(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.8))
    p.drawLine(QPointF(4.0, 4.0), QPointF(12.0, 12.0))
    p.drawLine(QPointF(12.0, 4.0), QPointF(4.0, 12.0))


def _draw_pending(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.45))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(2.4, 2.4, 11.2, 11.2))
    p.drawLine(QPointF(8.0, 4.9), QPointF(8.0, 8.2))
    p.drawLine(QPointF(8.0, 8.2), QPointF(10.6, 9.8))


def _draw_star(p: QPainter, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(_star_polygon())


def _draw_star_empty(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.25))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolygon(_star_polygon())


def _draw_download(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.6))
    p.drawLine(QPointF(8.0, 2.6), QPointF(8.0, 10.2))
    p.drawLine(QPointF(4.8, 7.4), QPointF(8.0, 10.6))
    p.drawLine(QPointF(11.2, 7.4), QPointF(8.0, 10.6))
    p.drawLine(QPointF(3.0, 13.0), QPointF(13.0, 13.0))


def _draw_update(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.6))
    p.drawLine(QPointF(8.0, 11.6), QPointF(8.0, 3.6))
    p.drawLine(QPointF(4.8, 6.8), QPointF(8.0, 3.6))
    p.drawLine(QPointF(11.2, 6.8), QPointF(8.0, 3.6))
    p.drawLine(QPointF(3.0, 13.0), QPointF(13.0, 13.0))


def _draw_refresh(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(2.8, 2.8, 10.4, 10.4), 35 * 16, 290 * 16)
    head = QPolygonF([QPointF(12.8, 2.8), QPointF(13.2, 6.8), QPointF(9.4, 6.2)])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(head)


def _draw_cloud(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(4.2, 11.8)
    path.lineTo(12.0, 11.8)
    path.cubicTo(14.0, 11.8, 14.2, 8.2, 11.8, 8.0)
    path.cubicTo(11.6, 5.2, 8.2, 4.2, 6.4, 6.4)
    path.cubicTo(3.8, 6.2, 2.0, 8.4, 2.6, 10.6)
    path.cubicTo(2.9, 11.4, 3.5, 11.8, 4.2, 11.8)
    p.drawPath(path)


def _draw_flat_list(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.7))
    for y in (4.2, 8.0, 11.8):
        p.drawLine(QPointF(2.6, y), QPointF(13.4, y))


def _draw_copy(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(5.5, 4.5, 7.5, 9.0))
    p.drawLine(QPointF(3.0, 11.0), QPointF(3.0, 2.5))
    p.drawLine(QPointF(3.0, 2.5), QPointF(10.0, 2.5))


def _draw_paste(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(3.2, 4.0, 9.6, 9.5))
    p.drawRect(QRectF(5.8, 2.2, 4.4, 2.6))
    p.drawLine(QPointF(5.5, 8.2), QPointF(10.5, 8.2))
    p.drawLine(QPointF(5.5, 10.8), QPointF(9.0, 10.8))


def _draw_reset_view(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.5))
    p.drawLine(QPointF(2.6, 6.0), QPointF(2.6, 2.6))
    p.drawLine(QPointF(2.6, 2.6), QPointF(6.0, 2.6))
    p.drawLine(QPointF(10.0, 2.6), QPointF(13.4, 2.6))
    p.drawLine(QPointF(13.4, 2.6), QPointF(13.4, 6.0))
    p.drawLine(QPointF(13.4, 10.0), QPointF(13.4, 13.4))
    p.drawLine(QPointF(13.4, 13.4), QPointF(10.0, 13.4))
    p.drawLine(QPointF(6.0, 13.4), QPointF(2.6, 13.4))
    p.drawLine(QPointF(2.6, 13.4), QPointF(2.6, 10.0))


def _draw_arrow_left(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.7))
    p.drawLine(QPointF(12.8, 8.0), QPointF(3.4, 8.0))
    p.drawLine(QPointF(7.2, 4.2), QPointF(3.4, 8.0))
    p.drawLine(QPointF(7.2, 11.8), QPointF(3.4, 8.0))


def _draw_arrow_right(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.7))
    p.drawLine(QPointF(3.2, 8.0), QPointF(12.6, 8.0))
    p.drawLine(QPointF(8.8, 4.2), QPointF(12.6, 8.0))
    p.drawLine(QPointF(8.8, 11.8), QPointF(12.6, 8.0))


def _draw_arrow_up(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.7))
    p.drawLine(QPointF(8.0, 12.6), QPointF(8.0, 3.4))
    p.drawLine(QPointF(4.2, 7.2), QPointF(8.0, 3.4))
    p.drawLine(QPointF(11.8, 7.2), QPointF(8.0, 3.4))


def _draw_arrow_down(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.7))
    p.drawLine(QPointF(8.0, 3.4), QPointF(8.0, 12.6))
    p.drawLine(QPointF(4.2, 8.8), QPointF(8.0, 12.6))
    p.drawLine(QPointF(11.8, 8.8), QPointF(8.0, 12.6))


def _draw_chevron_down(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.8))
    p.drawLine(QPointF(3.8, 5.8), QPointF(8.0, 10.2))
    p.drawLine(QPointF(12.2, 5.8), QPointF(8.0, 10.2))


def _draw_chevron_right(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.8))
    p.drawLine(QPointF(5.8, 3.8), QPointF(10.2, 8.0))
    p.drawLine(QPointF(5.8, 12.2), QPointF(10.2, 8.0))


def _draw_play(p: QPainter, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(4.4, 3.0), QPointF(13.0, 8.0), QPointF(4.4, 13.0)]))


def _draw_pause(p: QPainter, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRect(QRectF(4.0, 3.2, 2.8, 9.6))
    p.drawRect(QRectF(9.2, 3.2, 2.8, 9.6))


def _draw_external_link(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.45))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(7.2, 3.6), QPointF(3.2, 3.6))
    p.drawLine(QPointF(3.2, 3.6), QPointF(3.2, 12.8))
    p.drawLine(QPointF(3.2, 12.8), QPointF(12.4, 12.8))
    p.drawLine(QPointF(12.4, 12.8), QPointF(12.4, 8.8))
    p.drawLine(QPointF(7.6, 8.4), QPointF(13.0, 3.0))
    p.drawLine(QPointF(9.6, 3.0), QPointF(13.0, 3.0))
    p.drawLine(QPointF(13.0, 3.0), QPointF(13.0, 6.4))


def _draw_dot(p: QPainter, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 8.0), 4.0, 4.0)


def _draw_win_minimize(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.5))
    p.drawLine(QPointF(3.5, 11.2), QPointF(12.5, 11.2))


def _draw_win_maximize(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(3.2, 3.2, 9.6, 9.6))


def _draw_win_restore(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(2.8, 5.2, 7.8, 7.8))
    p.drawLine(QPointF(5.4, 5.2), QPointF(5.4, 2.8))
    p.drawLine(QPointF(5.4, 2.8), QPointF(13.0, 2.8))
    p.drawLine(QPointF(13.0, 2.8), QPointF(13.0, 10.4))
    p.drawLine(QPointF(13.0, 10.4), QPointF(10.6, 10.4))


def _draw_page_outline(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(3.6, 2.2)
    path.lineTo(10.0, 2.2)
    path.lineTo(12.6, 4.8)
    path.lineTo(12.6, 13.8)
    path.lineTo(3.6, 13.8)
    path.closeSubpath()
    p.drawPath(path)


def _draw_file_code(p: QPainter, c: QColor) -> None:
    _draw_page_outline(p, c)
    p.setPen(_make_pen(c, 1.25))
    p.drawLine(QPointF(6.8, 7.2), QPointF(5.2, 9.2))
    p.drawLine(QPointF(5.2, 9.2), QPointF(6.8, 11.2))
    p.drawLine(QPointF(9.4, 7.2), QPointF(11.0, 9.2))
    p.drawLine(QPointF(11.0, 9.2), QPointF(9.4, 11.2))


def _draw_file_json(p: QPainter, c: QColor) -> None:
    _draw_page_outline(p, c)
    p.setPen(_make_pen(c, 1.2))
    p.drawLine(QPointF(6.8, 7.0), QPointF(5.6, 7.8))
    p.drawLine(QPointF(5.6, 7.8), QPointF(5.6, 10.6))
    p.drawLine(QPointF(5.6, 10.6), QPointF(6.8, 11.4))
    p.drawLine(QPointF(9.4, 7.0), QPointF(10.6, 7.8))
    p.drawLine(QPointF(10.6, 7.8), QPointF(10.6, 10.6))
    p.drawLine(QPointF(10.6, 10.6), QPointF(9.4, 11.4))


def _draw_file_image(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(2.4, 3.0, 11.2, 10.0), 1.4, 1.4)
    p.drawLine(QPointF(3.6, 11.6), QPointF(6.8, 7.8))
    p.drawLine(QPointF(6.8, 7.8), QPointF(9.2, 10.2))
    p.drawLine(QPointF(9.2, 10.2), QPointF(10.6, 8.8))
    p.drawLine(QPointF(10.6, 8.8), QPointF(12.4, 11.6))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(10.6, 5.8), 1.1, 1.1)


def _draw_file_text(p: QPainter, c: QColor) -> None:
    _draw_page_outline(p, c)
    p.setPen(_make_pen(c, 1.2))
    p.drawLine(QPointF(5.6, 7.2), QPointF(10.4, 7.2))
    p.drawLine(QPointF(5.6, 9.4), QPointF(10.4, 9.4))
    p.drawLine(QPointF(5.6, 11.6), QPointF(8.6, 11.6))


def _draw_shield(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(8.0, 2.0)
    path.lineTo(13.2, 4.2)
    path.lineTo(13.2, 8.2)
    path.quadTo(13.0, 11.8, 8.0, 14.0)
    path.quadTo(3.0, 11.8, 2.8, 8.2)
    path.lineTo(2.8, 4.2)
    path.closeSubpath()
    p.drawPath(path)


def _draw_bell(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(8.0, 2.2)
    path.quadTo(4.2, 2.4, 4.0, 6.4)
    path.lineTo(3.6, 9.8)
    path.lineTo(2.4, 11.4)
    path.lineTo(13.6, 11.4)
    path.lineTo(12.4, 9.8)
    path.lineTo(12.0, 6.4)
    path.quadTo(11.8, 2.4, 8.0, 2.2)
    p.drawPath(path)
    p.drawArc(QRectF(6.5, 11.2, 3.0, 2.6), 180 * 16, 180 * 16)


def _draw_error_circle(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.45))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(2.2, 2.2, 11.6, 11.6))
    p.drawLine(QPointF(5.8, 5.8), QPointF(10.2, 10.2))
    p.drawLine(QPointF(10.2, 5.8), QPointF(5.8, 10.2))


def _draw_power(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(8.0, 2.0), QPointF(8.0, 7.5))
    p.drawArc(QRectF(3.2, 3.8, 9.6, 9.6), 125 * 16, 290 * 16)


def _draw_settings(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(2.4, 4.2), QPointF(13.6, 4.2))
    p.drawLine(QPointF(2.4, 8.0), QPointF(13.6, 8.0))
    p.drawLine(QPointF(2.4, 11.8), QPointF(13.6, 11.8))
    p.setBrush(c)
    p.drawEllipse(QPointF(5.6, 4.2), 1.4, 1.4)
    p.drawEllipse(QPointF(10.4, 8.0), 1.4, 1.4)
    p.drawEllipse(QPointF(6.8, 11.8), 1.4, 1.4)


def _draw_edit(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(3.0, 13.0)
    path.lineTo(3.6, 10.2)
    path.lineTo(10.6, 3.2)
    path.lineTo(12.8, 5.4)
    path.lineTo(5.8, 12.4)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(9.0, 4.8), QPointF(11.2, 7.0))


def _draw_trash(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(2.8, 4.4), QPointF(13.2, 4.4))
    p.drawLine(QPointF(6.2, 4.4), QPointF(6.2, 2.6))
    p.drawLine(QPointF(6.2, 2.6), QPointF(9.8, 2.6))
    p.drawLine(QPointF(9.8, 2.6), QPointF(9.8, 4.4))
    p.drawLine(QPointF(4.2, 4.4), QPointF(4.8, 13.2))
    p.drawLine(QPointF(4.8, 13.2), QPointF(11.2, 13.2))
    p.drawLine(QPointF(11.2, 13.2), QPointF(11.8, 4.4))
    p.drawLine(QPointF(6.8, 6.8), QPointF(6.8, 10.8))
    p.drawLine(QPointF(9.2, 6.8), QPointF(9.2, 10.8))


def _draw_plus(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.8))
    p.drawLine(QPointF(8.0, 3.0), QPointF(8.0, 13.0))
    p.drawLine(QPointF(3.0, 8.0), QPointF(13.0, 8.0))


def _draw_sun(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(8.0, 8.0), 3.0, 3.0)
    for i in range(8):
        angle: float = math.radians(i * 45)
        cos_a: float = math.cos(angle)
        sin_a: float = math.sin(angle)
        p.drawLine(
            QPointF(8.0 + cos_a * 5.0, 8.0 + sin_a * 5.0),
            QPointF(8.0 + cos_a * 6.6, 8.0 + sin_a * 6.6),
        )


def _draw_moon(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    outer = QPainterPath()
    outer.addEllipse(QPointF(8.2, 8.0), 5.2, 5.2)
    cutout = QPainterPath()
    cutout.addEllipse(QPointF(10.8, 6.2), 4.6, 4.6)
    crescent: QPainterPath = outer.subtracted(cutout)
    p.drawPath(crescent)


def _draw_camera(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(2.0, 5.0, 12.0, 8.0), 1.6, 1.6)
    hump = QPainterPath()
    hump.moveTo(5.2, 5.0)
    hump.lineTo(6.3, 3.1)
    hump.lineTo(9.7, 3.1)
    hump.lineTo(10.8, 5.0)
    p.drawPath(hump)
    p.drawEllipse(QPointF(8.0, 9.0), 2.3, 2.3)


def _draw_help(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(2.0, 2.0, 12.0, 12.0))
    path = QPainterPath()
    path.moveTo(6.1, 6.2)
    path.cubicTo(6.1, 4.7, 9.9, 4.6, 9.9, 6.4)
    path.cubicTo(9.9, 7.6, 8.0, 7.9, 8.0, 9.1)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 11.4), 0.9, 0.9)


def _draw_lightbulb(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    bulb = QPainterPath()
    bulb.moveTo(5.8, 10.6)
    bulb.cubicTo(4.0, 9.6, 3.6, 6.2, 5.2, 4.1)
    bulb.cubicTo(6.6, 2.3, 9.4, 2.3, 10.8, 4.1)
    bulb.cubicTo(12.4, 6.2, 12.0, 9.6, 10.2, 10.6)
    bulb.lineTo(10.0, 11.6)
    bulb.lineTo(6.0, 11.6)
    bulb.closeSubpath()
    p.drawPath(bulb)
    p.drawLine(QPointF(6.2, 13.4), QPointF(9.8, 13.4))
    p.drawLine(QPointF(7.0, 14.5), QPointF(9.0, 14.5))


def _draw_compass(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(2.2, 2.2, 11.6, 11.6))
    needle = QPolygonF([
        QPointF(10.8, 5.2),
        QPointF(9.0, 9.0),
        QPointF(5.2, 10.8),
        QPointF(7.0, 7.0),
    ])
    p.drawPolygon(needle)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 8.0), 0.9, 0.9)


def _draw_volume_on(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    speaker = QPolygonF([
        QPointF(2.2, 6.0),
        QPointF(5.0, 6.0),
        QPointF(8.2, 3.2),
        QPointF(8.2, 12.8),
        QPointF(5.0, 10.0),
        QPointF(2.2, 10.0),
    ])
    p.drawPolygon(speaker)
    p.drawArc(QRectF(8.2, 5.2, 3.4, 5.6), -60 * 16, 120 * 16)
    p.drawArc(QRectF(8.4, 3.2, 5.6, 9.6), -60 * 16, 120 * 16)


def _draw_volume_off(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.35))
    p.setBrush(Qt.BrushStyle.NoBrush)
    speaker = QPolygonF([
        QPointF(2.2, 6.0),
        QPointF(5.0, 6.0),
        QPointF(8.2, 3.2),
        QPointF(8.2, 12.8),
        QPointF(5.0, 10.0),
        QPointF(2.2, 10.0),
    ])
    p.drawPolygon(speaker)
    p.drawLine(QPointF(10.5, 6.0), QPointF(14.0, 10.0))
    p.drawLine(QPointF(14.0, 6.0), QPointF(10.5, 10.0))


def _draw_stop(p: QPainter, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(3.5, 3.5, 9.0, 9.0), 1.5, 1.5)


def _draw_loop(p: QPainter, c: QColor) -> None:
    p.setPen(_make_pen(c, 1.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    top = QPainterPath()
    top.moveTo(3.0, 7.0)
    top.lineTo(3.0, 5.2)
    top.quadTo(3.0, 3.8, 4.4, 3.8)
    top.lineTo(12.2, 3.8)
    p.drawPath(top)
    p.drawLine(QPointF(10.3, 2.1), QPointF(12.4, 3.8))
    p.drawLine(QPointF(10.3, 5.5), QPointF(12.4, 3.8))

    bot = QPainterPath()
    bot.moveTo(13.0, 9.0)
    bot.lineTo(13.0, 10.8)
    bot.quadTo(13.0, 12.2, 11.6, 12.2)
    bot.lineTo(3.8, 12.2)
    p.drawPath(bot)
    p.drawLine(QPointF(5.7, 10.5), QPointF(3.6, 12.2))
    p.drawLine(QPointF(5.7, 13.9), QPointF(3.6, 12.2))


_GLYPH_DRAWERS: dict[str, _GlyphDrawer] = {
    UiIcon.FOLDER: _draw_folder,
    UiIcon.PACK: _draw_pack,
    UiIcon.PACK_UI: _draw_pack_ui,
    UiIcon.PACK_LIBRARY: _draw_pack_library,
    UiIcon.PACK_EXTENSION: _draw_pack_extension,
    UiIcon.WARNING: _draw_warning,
    UiIcon.CHECK: _draw_check,
    UiIcon.CROSS: _draw_cross,
    UiIcon.PENDING: _draw_pending,
    UiIcon.STAR: _draw_star,
    UiIcon.STAR_EMPTY: _draw_star_empty,
    UiIcon.DOWNLOAD: _draw_download,
    UiIcon.UPDATE: _draw_update,
    UiIcon.REFRESH: _draw_refresh,
    UiIcon.CLOUD: _draw_cloud,
    UiIcon.FLAT_LIST: _draw_flat_list,
    UiIcon.COPY: _draw_copy,
    UiIcon.PASTE: _draw_paste,
    UiIcon.RESET_VIEW: _draw_reset_view,
    UiIcon.ARROW_LEFT: _draw_arrow_left,
    UiIcon.ARROW_RIGHT: _draw_arrow_right,
    UiIcon.ARROW_UP: _draw_arrow_up,
    UiIcon.ARROW_DOWN: _draw_arrow_down,
    UiIcon.CHEVRON_DOWN: _draw_chevron_down,
    UiIcon.CHEVRON_RIGHT: _draw_chevron_right,
    UiIcon.PLAY: _draw_play,
    UiIcon.PAUSE: _draw_pause,
    UiIcon.STOP: _draw_stop,
    UiIcon.LOOP: _draw_loop,
    UiIcon.EXTERNAL_LINK: _draw_external_link,
    UiIcon.DOT: _draw_dot,
    UiIcon.WIN_MINIMIZE: _draw_win_minimize,
    UiIcon.WIN_MAXIMIZE: _draw_win_maximize,
    UiIcon.WIN_RESTORE: _draw_win_restore,
    UiIcon.WIN_CLOSE: _draw_cross,
    UiIcon.FILE_CODE: _draw_file_code,
    UiIcon.FILE_JSON: _draw_file_json,
    UiIcon.FILE_IMAGE: _draw_file_image,
    UiIcon.FILE_TEXT: _draw_file_text,
    UiIcon.SHIELD: _draw_shield,
    UiIcon.BELL: _draw_bell,
    UiIcon.ERROR_CIRCLE: _draw_error_circle,
    UiIcon.POWER: _draw_power,
    UiIcon.SETTINGS: _draw_settings,
    UiIcon.EDIT: _draw_edit,
    UiIcon.TRASH: _draw_trash,
    UiIcon.PLUS: _draw_plus,
    UiIcon.SUN: _draw_sun,
    UiIcon.MOON: _draw_moon,
    UiIcon.CAMERA: _draw_camera,
    UiIcon.HELP: _draw_help,
    UiIcon.LIGHTBULB: _draw_lightbulb,
    UiIcon.COMPASS: _draw_compass,
    UiIcon.VOLUME_ON: _draw_volume_on,
    UiIcon.VOLUME_OFF: _draw_volume_off,
}


def is_supported_glyph(name: str) -> bool:
    """Returns True if `name` has a programmatic glyph drawer."""
    return name in _GLYPH_DRAWERS


def render_glyph_pixmap(
    name: str, *, size: int = 16, color: str | QColor = "#f3f3f3"
) -> QPixmap:
    """Renders a crisp theme-tinted glyph pixmap at `size x size` pixels."""
    drawer: Optional[_GlyphDrawer] = _GLYPH_DRAWERS.get(name)
    px_size: int = max(1, int(size))
    pixmap = QPixmap(px_size, px_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    if drawer is None:
        return pixmap

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(px_size / 16.0, px_size / 16.0)
    qcolor = color if isinstance(color, QColor) else QColor(color)
    drawer(painter, qcolor)
    painter.end()
    return pixmap


def render_star_bar_pixmap(
    filled: int,
    total: int = 5,
    *,
    size: int = 12,
    color: str | QColor = "#f9e2af",
    empty_color: Optional[str | QColor] = None,
) -> QPixmap:
    """Renders a horizontal row of filled and outlined stars for rating dropdowns."""
    px_size: int = max(1, int(size))
    count: int = max(1, int(total))
    gap: int = 2
    width: int = (px_size * count) + (gap * (count - 1))
    pixmap = QPixmap(width, px_size)
    pixmap.fill(Qt.GlobalColor.transparent)

    fill_qcolor = color if isinstance(color, QColor) else QColor(color)
    empty_qcolor = (
        empty_color
        if isinstance(empty_color, QColor)
        else QColor(empty_color)
        if empty_color is not None
        else QColor(fill_qcolor.red(), fill_qcolor.green(), fill_qcolor.blue(), 130)
    )

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale: float = px_size / 16.0
    for idx in range(count):
        painter.save()
        painter.translate(idx * (px_size + gap), 0)
        painter.scale(scale, scale)
        if idx < filled:
            _draw_star(painter, fill_qcolor)
        else:
            _draw_star_empty(painter, empty_qcolor)
        painter.restore()
    painter.end()
    return pixmap
