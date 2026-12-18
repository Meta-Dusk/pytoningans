from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QColor

from .floating_text import FloatingTextItem

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF


class DamageNumberItem(FloatingTextItem):
    """
    Lightweight floating combat text item.
    Rises upward with a slight spread and fades out smoothly.
    """

    def __init__(
        self, amount: int, start_pos: QPointF, is_heal: bool = False
    ) -> None:
        self.amount: int = amount
        self.is_heal: bool = is_heal
        self.total_rise: float = 38.0

        if is_heal:
            fill_color = QColor(46, 204, 113)   # Emerald green
        elif amount >= 25:
            fill_color = QColor(255, 65, 65)    # Critical red
        else:
            fill_color = QColor(255, 120, 45)   # Combat orange

        super().__init__(
            text=f"+{amount}" if is_heal else f"-{amount}",
            start_pos=start_pos,
            color=fill_color,
            outline_color=QColor(12, 12, 12, 240),
            outline_width=2.6,
            font_size=11,
            font_family="Pixel Code",
            bold=True,
            duration_ms=700,
            rise_distance=self.total_rise,
            drift_x=0.0,
            random_drift_x=12.0,
            scale_pop=True,
            fade_start=0.6,
        )
