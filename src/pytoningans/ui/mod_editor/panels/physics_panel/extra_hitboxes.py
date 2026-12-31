from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QRect, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.constants import HitboxShapeKind, HitboxType
from pytoningans.core.mod_manager.config_io import (
    normalize_hitbox_shape, normalize_hitbox_tag,
)
from ...components import create_info_label
from .controls import make_grid_layout, make_spinbox

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSpinBox
    from .frame_io import ExtraHitboxDict

_PRESET_TAGS: tuple[str, ...] = (
    HitboxType.BODY.value,
    HitboxType.ATTACK.value,
    "head",
    "hurtbox",
    "shield",
    "sensor",
)


def _format_extra_entry(entry: ExtraHitboxDict) -> str:
    shape_suffix: str = (
        " (ellipse)"
        if normalize_hitbox_shape(entry.get("shape")) == HitboxShapeKind.ELLIPSE
        else ""
    )
    return (
        f"[{entry['tag']}]{shape_suffix}  x={entry['x']}, y={entry['y']}, "
        f"w={entry['w']}, h={entry['h']}"
    )


class ExtraHitboxesGroup(QGroupBox):
    """Self-contained editor group for additional and custom-tagged hitboxes."""

    entries_changed = Signal()
    selection_changed = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Additional and Tagged Hitboxes", parent)
        self.setToolTip(
            "Add extra 'body' / 'attack' rectangles to form compound shapes, "
            "or custom tags (e.g. head, shield, hurtbox) for API collision queries."
        )
        self._entries: list[ExtraHitboxDict] = []
        self._is_loading: bool = False
        self._default_rect_provider: Optional[Callable[[], QRect]] = None
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(6)

        self.list_widget = QListWidget()
        self.list_widget.setMaximumHeight(88)
        vbox.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        self.add_btn = QPushButton("[+] Add")
        self.dup_btn = QPushButton("Duplicate")
        self.del_btn = QPushButton("[-] Remove")
        btn_row.addWidget(self.add_btn)
        btn_row.addWidget(self.dup_btn)
        btn_row.addWidget(self.del_btn)
        btn_row.addStretch()
        vbox.addLayout(btn_row)

        self.editor_widget = QWidget()
        ed_vbox = QVBoxLayout(self.editor_widget)
        ed_vbox.setContentsMargins(0, 2, 0, 0)
        ed_vbox.setSpacing(6)

        tag_row = QHBoxLayout()
        tag_row.addWidget(
            create_info_label(
                "Tag:",
                "Use 'body' or 'attack' to extend engine shapes, or any custom tag for API checks.",
            )
        )
        self.tag_combo = QComboBox()
        self.tag_combo.setEditable(True)
        for preset in _PRESET_TAGS:
            self.tag_combo.addItem(preset)
        tag_row.addWidget(self.tag_combo, stretch=1)
        ed_vbox.addLayout(tag_row)

        grid: QGridLayout = make_grid_layout(margins=(0, 0, 0, 0))
        self.hx_spin: QSpinBox = make_spinbox(-999, 999)
        self.hy_spin: QSpinBox = make_spinbox(-999, 999)
        self.hw_spin: QSpinBox = make_spinbox(1, 999)
        self.hh_spin: QSpinBox = make_spinbox(1, 999)
        grid.addWidget(QLabel("X:"), 0, 0)
        grid.addWidget(self.hx_spin, 0, 1)
        grid.addWidget(QLabel("Y:"), 0, 2)
        grid.addWidget(self.hy_spin, 0, 3)
        grid.addWidget(QLabel("Width:"), 1, 0)
        grid.addWidget(self.hw_spin, 1, 1)
        grid.addWidget(QLabel("Height:"), 1, 2)
        grid.addWidget(self.hh_spin, 1, 3)
        self.shape_combo = QComboBox()
        self.shape_combo.addItem("Rectangle", HitboxShapeKind.RECT)
        self.shape_combo.addItem("Circle / Ellipse", HitboxShapeKind.ELLIPSE)
        grid.addWidget(QLabel("Shape:"), 2, 0)
        grid.addWidget(self.shape_combo, 2, 1, 1, 3)
        ed_vbox.addLayout(grid)

        self.editor_widget.setEnabled(False)
        vbox.addWidget(self.editor_widget)

    def _connect_signals(self) -> None:
        self.list_widget.currentRowChanged.connect(self._on_row_selected)
        self.add_btn.clicked.connect(self._on_add)
        self.dup_btn.clicked.connect(self._on_duplicate)
        self.del_btn.clicked.connect(self._on_remove)
        self.tag_combo.currentTextChanged.connect(self._on_edited)
        self.shape_combo.currentIndexChanged.connect(self._on_edited)
        for spin in (self.hx_spin, self.hy_spin, self.hw_spin, self.hh_spin):
            spin.valueChanged.connect(self._on_edited)

    def set_default_rect_provider(self, provider: Callable[[], QRect]) -> None:
        """
        Sets the callback providing the seed rectangle when adding a new extra hitbox.
        """
        self._default_rect_provider = provider

    def current_row(self) -> int:
        return self.list_widget.currentRow()

    def get_entries(self) -> list[ExtraHitboxDict]:
        """Returns a deep copy of all extra hitbox entries."""
        return [deepcopy(entry) for entry in self._entries]

    def to_qrect_tuples(self) -> list[tuple[str, QRect]]:
        return [
            (e["tag"], QRect(e["x"], e["y"], e["w"], e["h"]))
            for e in self._entries
        ]

    def to_shape_list(self) -> list[HitboxShapeKind]:
        return [normalize_hitbox_shape(e.get("shape")) for e in self._entries]

    def set_entries(
        self, entries: list[ExtraHitboxDict],
        *, select_row: Optional[int] = None
    ) -> None:
        self._entries = [deepcopy(e) for e in entries]
        target: int = (
            self.list_widget.currentRow() if select_row is None else select_row
        )
        self._refresh_list(select_row=target)

    def set_entries_from_qrects(
        self, raw_extra_hbs: list[tuple[str, QRect]],
        *, select_row: Optional[int] = None
    ) -> None:
        entries: list[ExtraHitboxDict] = [
            {
                "tag": tag,
                "x": r.x(),
                "y": r.y(),
                "w": r.width(),
                "h": r.height(),
                "shape": HitboxShapeKind.RECT.value,
            }
            for tag, r in raw_extra_hbs
        ]
        self.set_entries(entries, select_row=select_row)

    def set_entries_from_specs(
        self,
        raw_specs: list[tuple[str, QRect, HitboxShapeKind]],
        *,
        select_row: Optional[int] = None,
    ) -> None:
        entries: list[ExtraHitboxDict] = [
            {
                "tag": tag,
                "x": r.x(),
                "y": r.y(),
                "w": r.width(),
                "h": r.height(),
                "shape": normalize_hitbox_shape(shape).value,
            }
            for tag, r, shape in raw_specs
        ]
        self.set_entries(entries, select_row=select_row)

    def update_entry_rect(self, idx: int, rect: QRect) -> None:
        """Updates an entry's bounds after a canvas drag and notifies listeners."""
        if not (0 <= idx < len(self._entries)):
            return
        self._is_loading = True
        entry: ExtraHitboxDict = self._entries[idx]
        entry["x"] = rect.x()
        entry["y"] = rect.y()
        entry["w"] = rect.width()
        entry["h"] = rect.height()
        self._refresh_list(select_row=idx)
        self._is_loading = False
        self.entries_changed.emit()

    def _refresh_list(self, select_row: int = -1) -> None:
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for entry in self._entries:
            self.list_widget.addItem(_format_extra_entry(entry))
        target_row: int = -1
        if self._entries:
            target_row = (
                max(0, min(select_row, len(self._entries) - 1))
                if select_row >= 0
                else 0
            )
            self.list_widget.setCurrentRow(target_row)
        self.list_widget.blockSignals(False)
        self._populate_editor(target_row)

    def _populate_editor(self, row: int) -> None:
        has_sel: bool = 0 <= row < len(self._entries)
        self.editor_widget.setEnabled(has_sel)
        self.dup_btn.setEnabled(has_sel)
        self.del_btn.setEnabled(has_sel)
        if not has_sel:
            return
        entry: ExtraHitboxDict = self._entries[row]
        self.tag_combo.blockSignals(True)
        self.tag_combo.setCurrentText(entry["tag"])
        self.tag_combo.blockSignals(False)
        self.shape_combo.blockSignals(True)
        shape_idx: int = self.shape_combo.findData(normalize_hitbox_shape(entry.get("shape")))
        self.shape_combo.setCurrentIndex(max(0, shape_idx))
        self.shape_combo.blockSignals(False)
        for spin, key in (
            (self.hx_spin, "x"),
            (self.hy_spin, "y"),
            (self.hw_spin, "w"),
            (self.hh_spin, "h"),
        ):
            spin.blockSignals(True)
            spin.setValue(int(entry[key]))
            spin.blockSignals(False)

    def _on_row_selected(self, row: int) -> None:
        self._populate_editor(row)
        self.selection_changed.emit(row)

    def _on_add(self) -> None:
        base_rect: QRect = (
            self._default_rect_provider()
            if self._default_rect_provider is not None
            else QRect(0, 0, 20, 20)
        )
        new_entry: ExtraHitboxDict = {
            "tag": HitboxType.BODY.value,
            "x": base_rect.x(),
            "y": base_rect.y(),
            "w": max(10, base_rect.width() // 2),
            "h": max(10, base_rect.height() // 2),
            "shape": HitboxShapeKind.RECT.value,
        }
        self._entries.append(new_entry)
        self._refresh_list(select_row=len(self._entries) - 1)
        self.entries_changed.emit()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_duplicate(self) -> None:
        row: int = self.list_widget.currentRow()
        if not (0 <= row < len(self._entries)):
            return
        src: ExtraHitboxDict = self._entries[row]
        self._entries.append({
            "tag": src["tag"],
            "x": src["x"] + 4,
            "y": src["y"] + 4,
            "w": src["w"],
            "h": src["h"],
            "shape": normalize_hitbox_shape(src.get("shape")).value,
        })
        self._refresh_list(select_row=len(self._entries) - 1)
        self.entries_changed.emit()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_remove(self) -> None:
        row: int = self.list_widget.currentRow()
        if not (0 <= row < len(self._entries)):
            return
        self._entries.pop(row)
        self._refresh_list(select_row=min(row, len(self._entries) - 1))
        self.entries_changed.emit()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_edited(self, *_: object) -> None:
        if self._is_loading:
            return
        row: int = self.list_widget.currentRow()
        if not (0 <= row < len(self._entries)):
            return
        shape_data = self.shape_combo.currentData()
        entry: ExtraHitboxDict = {
            "tag": normalize_hitbox_tag(self.tag_combo.currentText()),
            "x": self.hx_spin.value(),
            "y": self.hy_spin.value(),
            "w": self.hw_spin.value(),
            "h": self.hh_spin.value(),
            "shape": normalize_hitbox_shape(shape_data).value,
        }
        self._entries[row] = entry
        item = self.list_widget.item(row)
        if item is not None:
            item.setText(_format_extra_entry(entry))
        self.entries_changed.emit()
