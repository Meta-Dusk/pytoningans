"""Reusable icon + text widget styled consistently with the active UI theme."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy

from .icons import get_themed_pixmap
from .loader import get_active_palette

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from PySide6.QtGui import QPixmap

_INNER_RESET_QSS: str = "background: transparent; border: none; padding: 0px;"


class IconLabel(QFrame):
    """Lightweight horizontal icon + label widget for badges, banners, and stat chips."""

    def __init__(
        self,
        text: str = "",
        *,
        icon_name: Optional[str] = None,
        icon_size: int = 13,
        icon_color: Optional[str] = None,
        icon_color_token: Optional[str] = None,
        spacing: int = 5,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name: Optional[str] = icon_name
        self._icon_size: int = icon_size
        self._icon_color: Optional[str] = icon_color
        self._icon_color_token: Optional[str] = icon_color_token

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(spacing)

        self._icon_lbl = QLabel()
        self._icon_lbl.setStyleSheet(_INNER_RESET_QSS)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setFixedSize(icon_size, icon_size)

        self._text_lbl = QLabel(text)
        self._text_lbl.setStyleSheet(_INNER_RESET_QSS)
        self._text_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self._layout.addWidget(self._icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout.addWidget(self._text_lbl, 0)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

        self.set_icon(
            icon_name,
            size=icon_size,
            color=icon_color,
            color_token=icon_color_token,
        )

    def _layout_padding(self) -> tuple[int, int, int, int]:
        """Returns `(h_pad, v_pad, icon_w, icon_h)` for geometry calculations."""
        fm = self.contentsMargins()
        lm = self._layout.contentsMargins()
        h_pad: int = fm.left() + fm.right() + lm.left() + lm.right()
        v_pad: int = fm.top() + fm.bottom() + lm.top() + lm.bottom()
        if self._icon_lbl.isHidden():
            return h_pad, v_pad, 0, 0
        icon_w: int = self._icon_size + self._layout.spacing()
        return h_pad, v_pad, icon_w, self._icon_size

    def text(self) -> str:
        return self._text_lbl.text()

    def setText(self, text: str) -> None:
        self._text_lbl.setText(text)
        self.updateGeometry()

    def setWordWrap(self, enabled: bool) -> None:
        self._text_lbl.setWordWrap(enabled)
        if enabled:
            self._layout.setStretch(1, 1)
            self._text_lbl.setMinimumWidth(0)
            self._text_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            self._layout.setAlignment(self._icon_lbl, Qt.AlignmentFlag.AlignVCenter)
            self._text_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
            )
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        else:
            self._layout.setStretch(1, 0)
            self._text_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            self._layout.setAlignment(self._icon_lbl, Qt.AlignmentFlag.AlignVCenter)
            self._text_lbl.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
            )
            self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.updateGeometry()

    def hasHeightForWidth(self) -> bool:
        return self._text_lbl.wordWrap()

    def heightForWidth(self, width: int) -> int:
        h_pad, v_pad, icon_w, icon_h = self._layout_padding()
        text_width: int = max(1, width - h_pad - icon_w)
        text_h: int = self._text_lbl.heightForWidth(text_width)
        if text_h < 0:
            text_h = self._text_lbl.sizeHint().height()
        return max(text_h, icon_h) + v_pad

    def minimumSizeHint(self) -> QSize:
        if not self._text_lbl.wordWrap():
            return super().minimumSizeHint()
        h_pad, v_pad, icon_w, icon_h = self._layout_padding()
        line_h: int = self._text_lbl.fontMetrics().height()
        return QSize(h_pad + icon_w + 24, max(icon_h, line_h) + v_pad)

    def sizeHint(self) -> QSize:
        if not self._text_lbl.wordWrap():
            return super().sizeHint()
        base: QSize = super().sizeHint()
        target_w: int = max(self.width(), 160)
        return QSize(base.width(), self.heightForWidth(target_w))

    def set_text_style(self, style: str) -> None:
        self._text_lbl.setStyleSheet(f"{_INNER_RESET_QSS} {style}")

    def set_icon(
        self,
        icon_name: Optional[str],
        *,
        size: Optional[int] = None,
        color: Optional[str] = None,
        color_token: Optional[str] = None,
    ) -> None:
        self._icon_name = icon_name
        if size is not None:
            self._icon_size = size
            self._icon_lbl.setFixedSize(size, size)
        if color is not None:
            self._icon_color = color
        if color_token is not None:
            self._icon_color_token = color_token

        if not icon_name:
            self._icon_lbl.clear()
            self._icon_lbl.hide()
            self.updateGeometry()
            return

        resolved_color: Optional[str] = self._icon_color
        if self._icon_color_token:
            token_val = getattr(get_active_palette(), self._icon_color_token, None)
            if isinstance(token_val, str) and token_val:
                resolved_color = token_val

        pix: QPixmap = get_themed_pixmap(
            icon_name, size=self._icon_size, color=resolved_color
        )
        self._icon_lbl.setPixmap(pix)
        self._icon_lbl.show()
        self.updateGeometry()

    def refresh_theme(self) -> None:
        """Re-renders this label's icon pixmap with the currently active palette."""
        self.set_icon(self._icon_name)
