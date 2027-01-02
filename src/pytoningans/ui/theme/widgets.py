"""Reusable icon + text widget styled consistently with the active UI theme."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QSizePolicy,
    QWidget,
)

from .glyphs import UiIcon
from .icons import get_themed_pixmap
from .loader import get_active_palette, repolish

if TYPE_CHECKING:
    from PySide6.QtCore import QMargins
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


@unique
class PillTone(StrEnum):
    """Visual tone presets for compact `PillBadge` chips."""

    NEUTRAL = "neutral"
    MUTED = "muted"
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    DANGER = "danger"
    ENTITY = "entity"
    STRUCTURE = "structure"
    ITEM = "item"
    PACK = "pack"
    TAG = "tag"
    KEYCAP = "keycap"
    MENU = "menu"


_PILL_OBJECT_NAMES: dict[PillTone, str] = {
    PillTone.NEUTRAL: "PillTagNeutral",
    PillTone.MUTED: "PillTagMuted",
    PillTone.INFO: "PillTagInfo",
    PillTone.SUCCESS: "PillTagSuccess",
    PillTone.WARNING: "PillTagWarning",
    PillTone.DANGER: "PillTagDanger",
    PillTone.ENTITY: "PillTagEntity",
    PillTone.STRUCTURE: "PillTagStructure",
    PillTone.ITEM: "PillTagItem",
    PillTone.PACK: "PillTagPack",
    PillTone.TAG: "TagChip",
    PillTone.KEYCAP: "PillTagKeycap",
    PillTone.MENU: "PillTagMenu",
}


@dataclass(frozen=True, slots=True)
class PillSpec:
    """Descriptor for a single pill rendered inside `PillGroupWidget`."""

    text: str
    tone: PillTone = PillTone.NEUTRAL
    tooltip: str = ""


type PillInput = (
    PillSpec | tuple[str, PillTone] | tuple[str, PillTone, str]
)


def entity_type_pill_tone(entity_type: str) -> PillTone:
    """Maps an entity type string to its matching `PillTone`."""
    low: str = entity_type.strip().lower()
    if low == "structure":
        return PillTone.STRUCTURE
    if low == "item":
        return PillTone.ITEM
    if low == "pack":
        return PillTone.PACK
    if low == "ui_pack":
        return PillTone.INFO
    if low == "library":
        return PillTone.STRUCTURE
    if low == "extension":
        return PillTone.SUCCESS
    return PillTone.ENTITY


def pack_type_pill_tone(pack_type: str) -> PillTone:
    """Maps a `ModPackType` value string to its matching `PillTone`."""
    low: str = str(pack_type or "").strip().lower()
    if low == "ui":
        return PillTone.INFO
    if low == "library":
        return PillTone.STRUCTURE
    if low == "extension":
        return PillTone.SUCCESS
    return PillTone.PACK


def pack_type_icon(pack_type: str) -> UiIcon:
    """Maps a `ModPackType` or catalog pack entity_type string to its `UiIcon`."""
    low: str = str(pack_type or "").strip().lower()
    if low in ("ui", "ui_pack"):
        return UiIcon.PACK_UI
    if low == "library":
        return UiIcon.PACK_LIBRARY
    if low == "extension":
        return UiIcon.PACK_EXTENSION
    return UiIcon.PACK


class PillBadge(QLabel):
    """Compact themed pill badge styled via QSS `objectName`."""

    def __init__(
        self,
        text: str = "",
        tone: PillTone = PillTone.NEUTRAL,
        *,
        tooltip: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._tone: PillTone = tone
        self.setObjectName(_PILL_OBJECT_NAMES[tone])
        if tooltip:
            self.setToolTip(tooltip)

    @property
    def tone(self) -> PillTone:
        return self._tone

    def configure(
        self,
        text: str,
        tone: PillTone = PillTone.NEUTRAL,
        tooltip: str = "",
    ) -> None:
        """Updates pill text, tone, and tooltip in place, repolishing only when needed."""
        self.setText(text)
        self.setToolTip(tooltip)
        target_name: str = _PILL_OBJECT_NAMES[tone]
        if self.objectName() != target_name:
            self._tone = tone
            self.setObjectName(target_name)
            repolish(self)


class FlowLayout(QLayout):
    """Wrapping horizontal flow layout that cleanly reflows pills onto new rows."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        h_spacing: int = 5,
        v_spacing: int = 4,
        align_center: bool = False,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing: int = max(0, int(h_spacing))
        self._v_spacing: int = max(0, int(v_spacing))
        self._align_center: bool = align_center
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, arg__1: QLayoutItem, /) -> None:
        self._items.append(arg__1)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int, /) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int, /) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, arg__1: int, /) -> int:
        return self._do_layout(QRect(0, 0, max(1, arg__1), 0), test_only=True)

    def setGeometry(self, arg__1: QRect, /) -> None:
        super().setGeometry(arg__1)
        self._do_layout(arg__1, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            widget: Optional[QWidget] = item.widget()
            if widget is not None and widget.isHidden():
                continue
            size: QSize = size.expandedTo(item.minimumSize())
        m: QMargins = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        m: QMargins = self.contentsMargins()
        eff: QRect = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        avail_w: int = max(1, eff.width())

        rows: list[list[tuple[QLayoutItem, QSize]]] = []
        current_row: list[tuple[QLayoutItem, QSize]] = []
        row_w: int = 0

        for item in self._items:
            widget: Optional[QWidget] = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint: QSize = item.sizeHint()
            next_w: int = hint.width() if not current_row else row_w + self._h_spacing + hint.width()
            if current_row and next_w > avail_w:
                rows.append(current_row)
                current_row = [(item, hint)]
                row_w = hint.width()
            else:
                current_row.append((item, hint))
                row_w = next_w
        if current_row:
            rows.append(current_row)

        y: int = eff.y()
        for row_idx, row in enumerate(rows):
            line_h: int = max(sz.height() for _, sz in row)
            total_row_w: int = (
                sum(sz.width() for _, sz in row)
                + self._h_spacing * max(0, len(row) - 1)
            )
            x: int = eff.x()
            if self._align_center and total_row_w < avail_w:
                x += (avail_w - total_row_w) // 2
            for item, sz in row:
                if not test_only:
                    item_y: int = y + (line_h - sz.height()) // 2
                    item.setGeometry(QRect(QPoint(x, item_y), sz))
                x += sz.width() + self._h_spacing
            y += line_h
            if row_idx < len(rows) - 1:
                y += self._v_spacing

        return (y - rect.y()) + m.bottom()


class PillGroupWidget(QWidget):
    """Flow-wrapped container of reusable `PillBadge` chips."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        h_spacing: int = 5,
        v_spacing: int = 4,
        align_center: bool = False,
        hide_when_empty: bool = True,
    ) -> None:
        super().__init__(parent)
        self._hide_when_empty: bool = hide_when_empty
        self._pills: list[PillBadge] = []
        self._flow = FlowLayout(
            self,
            h_spacing=h_spacing,
            v_spacing=v_spacing,
            align_center=align_center,
        )
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setObjectName("PillGroupWidget")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        if hide_when_empty:
            self.hide()

    @staticmethod
    def _normalize_spec(item: PillInput) -> PillSpec:
        if isinstance(item, PillSpec):
            return item
        if len(item) == 2:
            return PillSpec(text=item[0], tone=item[1])
        return PillSpec(text=item[0], tone=item[1], tooltip=item[2])

    def set_pills(self, items: Sequence[PillInput]) -> None:
        """Populates pills, reusing existing `PillBadge` widgets in place."""
        specs: list[PillSpec] = [self._normalize_spec(it) for it in items if self._normalize_spec(it).text]
        target_count: int = len(specs)

        # Update existing pills in place
        for idx in range(min(len(self._pills), target_count)):
            spec: PillSpec = specs[idx]
            pill: PillBadge = self._pills[idx]
            pill.configure(spec.text, spec.tone, spec.tooltip)
            pill.show()

        # Grow pool if needed
        while len(self._pills) < target_count:
            spec = specs[len(self._pills)]
            pill = PillBadge(spec.text, spec.tone, tooltip=spec.tooltip, parent=self)
            self._pills.append(pill)
            self._flow.addWidget(pill)

        # Shrink excess pills cleanly
        while len(self._pills) > target_count:
            extra: PillBadge = self._pills.pop()
            idx_in_layout: int = self._flow.indexOf(extra)
            if idx_in_layout >= 0:
                self._flow.takeAt(idx_in_layout)
            extra.hide()
            extra.setParent(None)
            extra.deleteLater()

        if self._hide_when_empty:
            self.setVisible(target_count > 0)
        self._flow.invalidate()
        self.updateGeometry()

    def clear(self) -> None:
        self.set_pills(())

    def pill_texts(self) -> list[str]:
        return [p.text() for p in self._pills]
