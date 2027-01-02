"""Shared helpers and procedural swatch icon painters for Custom UI widgets."""
from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ...api.ui import SwatchStyle

__all__ = [
    "BUTTON_VARIANT_MAP",
    "_escape_qt_text",
    "_safe_call",
    "_resolve_swatch_style",
    "_build_swatch_icon",
]

BUTTON_VARIANT_MAP: dict[str, str] = {
    "primary": "PrimaryBtn",
    "success": "SuccessBtn",
    "danger": "DangerBtn",
    "info": "InfoBtn",
    "secondary": "SecondaryBtn",
}


def _escape_qt_text(text: str) -> str:
    """Escapes single `&` as `&&` so Qt buttons never swallow ampersands."""
    return str(text).replace("&", "&&")


def _safe_call(callback: Optional[Callable[..., Any]], *args: Any) -> None:
    if callback is None:
        return
    try:
        callback(*args)
    except Exception as e:
        print(f"Custom UI Callback Error: {e}")


def _resolve_swatch_style(style: SwatchStyle | str) -> SwatchStyle:
    if isinstance(style, SwatchStyle):
        return style
    try:
        return SwatchStyle(str(style).strip().lower())
    except ValueError:
        return SwatchStyle.LIQUID


def _paint_liquid_icon(p: QPainter, base: QColor, hi: QColor, core: QColor, size: int) -> None:
    drop = QPainterPath()
    drop.moveTo(size * 0.5, 2.5)
    drop.cubicTo(size - 2.5, size * 0.52, size - 3.5, size - 2.5, size * 0.5, size - 2.5)
    drop.cubicTo(3.5, size - 2.5, 2.5, size * 0.52, size * 0.5, 2.5)
    p.setPen(QPen(core, 1.2))
    p.setBrush(base)
    p.drawPath(drop)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(hi)
    p.drawEllipse(int(size * 0.34), int(size * 0.44), 4, 4)


def _paint_powder_icon(p: QPainter, base: QColor, hi: QColor, core: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    grains: tuple[tuple[int, int, QColor], ...] = (
        (9, 6, hi), (11, 9, base), (7, 10, base), (13, 12, core),
        (5, 13, core), (9, 13, base), (15, 15, base), (3, 16, base),
        (7, 16, hi), (11, 16, core), (14, 17, core), (5, 18, base),
        (9, 18, base), (13, 18, hi), (17, 18, core),
    )
    for gx, gy, gc in grains:
        p.setBrush(gc)
        p.drawRect(gx, gy, 3, 3)


def _paint_solid_icon(p: QPainter, base: QColor, hi: QColor, core: QColor, size: int) -> None:
    p.fillRect(2, 3, size - 4, size - 6, base)
    p.fillRect(2, 3, size - 4, 2, hi)
    p.fillRect(2, 3, 2, size - 6, hi)
    p.fillRect(2, size - 5, size - 4, 2, core)
    p.fillRect(size - 4, 3, 2, size - 6, core)
    p.setPen(QPen(core, 1.0))
    p.drawLine(2, size // 2, size - 3, size // 2)
    p.drawLine(size // 2, 3, size // 2, size // 2)
    p.drawLine(size // 3, size // 2, size // 3, size - 3)


def _paint_gas_icon(p: QPainter, base: QColor, hi: QColor, core: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    c_outer = QColor(core)
    c_outer.setAlpha(190)
    p.setBrush(c_outer)
    p.drawEllipse(3, 7, 12, 12)
    p.drawEllipse(8, 5, 11, 12)
    c_mid = QColor(base)
    c_mid.setAlpha(225)
    p.setBrush(c_mid)
    p.drawEllipse(5, 6, 11, 11)
    c_hi = QColor(hi)
    c_hi.setAlpha(235)
    p.setBrush(c_hi)
    p.drawEllipse(7, 8, 6, 6)


def _build_swatch_icon(
    color: str,
    highlight_color: Optional[str],
    core_color: Optional[str],
    style: SwatchStyle,
    size: int = 22,
) -> QIcon:
    """Procedurally paints a crisp `size×size` phase icon for swatch buttons."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    base = QColor(color)
    hi = QColor(highlight_color) if highlight_color else base.lighter(145)
    core = QColor(core_color) if core_color else base.darker(145)

    if style == SwatchStyle.LIQUID:
        _paint_liquid_icon(p, base, hi, core, size)
    elif style == SwatchStyle.POWDER:
        _paint_powder_icon(p, base, hi, core)
    elif style == SwatchStyle.SOLID:
        _paint_solid_icon(p, base, hi, core, size)
    elif style == SwatchStyle.GAS:
        _paint_gas_icon(p, base, hi, core)
    else:
        p.setPen(QPen(core, 1.2))
        p.setBrush(base)
        p.drawEllipse(3, 3, size - 6, size - 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(hi)
        p.drawEllipse(6, 6, 5, 5)
    p.end()
    return QIcon(pix)
