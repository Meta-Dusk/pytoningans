"""Standalone and mod-bound SpriteEditorWindow."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QMetaObject, QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.audio import AudioManager, SystemSound
from ...core.discord_rpc import DiscordRPCManager
from ...core.keybinds import KeybindAction, KeybindManager
from ...core.mod_manager import ModManager, resolve_mod_path
from ...core.mod_manager.pixel_ops import DrawTool
from ...core.mod_manager.sprite_ops import CombineSheetResult, save_sheet_image
from ...core.settings import SettingsManager
from ...utils import get_main_icon
from ..hints import set_window_help_topic
from ..mod_editor.components import CustomSizeGrip
from ..theme import PillGroupWidget, PillTone, UiIcon, apply_button_icon, repolish
from ..title_bar import CustomTitleBar
from ..tutorial import TourId, create_titlebar_tour_button
from .canvas import ZOOM_STEPS, SpriteSheetCanvas
from .combiner_panel import SheetCombinerPanel
from .draw_panel import DrawToolsPanel
from .tools_panel import SheetToolsPanel

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QCloseEvent, QKeyEvent, QResizeEvent, QScreen

_MAX_UNDO_SNAPSHOTS: int = 20
_ZOOM_PRESETS: tuple[float, ...] = ZOOM_STEPS


@dataclass(frozen=True, slots=True, kw_only=True)
class _UndoSnapshot:
    image: Optional[QImage]
    columns: int
    rows: int
    label: str


class SpriteEditorWindow(QWidget):
    """
    Dedicated window for combining, inspecting, trimming, and resizing sprite sheets.
    """

    sheet_saved = Signal(str, int, int)  # mod_id, columns, rows

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            windowTitle="Sprite Editor",
            windowIcon=get_main_icon(),
        )
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(820, 540)
        self.resize(1120, 700)

        self._mod_manager: Optional[ModManager] = None
        self._mod_id: Optional[str] = None
        self._mod_display_name: str = ""
        self._mod_dir: Optional[Path] = None
        self._force_close: bool = False

        self._current_image: Optional[QImage] = None
        self._columns: int = 1
        self._rows: int = 1
        self._hover_cell: tuple[int, int] = (-1, -1)
        self._hover_pixel: tuple[int, int, Optional[QColor]] = (-1, -1, None)
        self._isolated_cell: Optional[tuple[int, int]] = None

        self._undo_stack: list[_UndoSnapshot] = []
        self._redo_stack: list[_UndoSnapshot] = []
        self._current_revision: int = 0
        self._saved_revision: int = 0
        self._syncing_zoom: bool = False

        self._setup_ui()
        self._connect_signals()
        self._center_window()
        self._update_header()
        self._update_info_banner()
        self._sync_undo_buttons()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Sprite Editor")
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.SPRITE_EDITOR)
        )
        set_window_help_topic(self, "builtin:mod_editor")
        root.addWidget(self.title_bar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(14, 10, 14, 10)
        body_layout.setSpacing(8)

        # Top header bar (mod pill + unsaved badge + zoom / undo / redo)
        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        self.mod_badge = QLabel("STANDALONE WORKSPACE")
        self.mod_badge.setObjectName("ModContextStandalone")
        header_row.addWidget(self.mod_badge)

        self.unsaved_badge = QLabel("Unsaved")
        self.unsaved_badge.setObjectName("PillUnsaved")
        self.unsaved_badge.hide()
        header_row.addWidget(self.unsaved_badge)

        self.isolated_badge = QLabel("ISOLATED")
        self.isolated_badge.setObjectName("PillEntityType")
        self.isolated_badge.setToolTip(
            "Single-Cell Isolation is active. Exit isolation in the Draw tab to view the full sheet."
        )
        self.isolated_badge.hide()
        header_row.addWidget(self.isolated_badge)

        header_row.addStretch()

        self.undo_btn = QPushButton("Undo")
        apply_button_icon(self.undo_btn, UiIcon.ARROW_LEFT, size=12)
        self.undo_btn.setToolTip("Undo last sprite edit (Ctrl+Z)")
        header_row.addWidget(self.undo_btn)

        self.redo_btn = QPushButton("Redo")
        apply_button_icon(self.redo_btn, UiIcon.ARROW_RIGHT, size=12)
        self.redo_btn.setToolTip("Redo sprite edit (Ctrl+Y)")
        header_row.addWidget(self.redo_btn)

        self.zoom_combo = QComboBox()
        for z in _ZOOM_PRESETS:
            self.zoom_combo.addItem(f"{int(round(z * 100))}%", userData=z)
        self.zoom_combo.setCurrentIndex(_ZOOM_PRESETS.index(1.0))
        header_row.addWidget(self.zoom_combo)

        self.fit_btn = QPushButton("Fit")
        apply_button_icon(self.fit_btn, UiIcon.RESET_VIEW, size=12)
        self.fit_btn.setToolTip("Fit sprite sheet inside the preview viewport")
        header_row.addWidget(self.fit_btn)

        body_layout.addLayout(header_row)

        self.info_banner_frame = QFrame()
        self.info_banner_frame.setObjectName("BannerStrip")
        banner_layout = QHBoxLayout(self.info_banner_frame)
        banner_layout.setContentsMargins(8, 5, 8, 5)
        banner_layout.setSpacing(0)
        self.info_pills = PillGroupWidget(
            self.info_banner_frame,
            h_spacing=6,
            v_spacing=3,
            align_center=True,
            hide_when_empty=False,
        )
        self.info_pills.set_pills([("No sprite sheet loaded.", PillTone.MUTED)])
        banner_layout.addWidget(self.info_pills)
        body_layout.addWidget(self.info_banner_frame)

        # Splitter: Left Canvas | Right Tools
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("EditorSplitter")

        self.canvas = SpriteSheetCanvas(splitter)
        splitter.addWidget(self.canvas)

        self.right_tabs = QTabWidget()
        self.draw_panel = DrawToolsPanel()
        self.combiner_panel = SheetCombinerPanel(self._provide_current_sheet)
        self.tools_panel = SheetToolsPanel()
        self.tools_panel.set_image_getter(lambda: self._current_image)

        def _wrap_scroll(w: QWidget) -> QScrollArea:
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setWidget(w)
            return sc

        self._draw_tab_idx: int = self.right_tabs.addTab(
            _wrap_scroll(self.draw_panel), "Draw"
        )
        self.right_tabs.addTab(_wrap_scroll(self.combiner_panel), "Combine Sheets")
        self.right_tabs.addTab(_wrap_scroll(self.tools_panel), "Sheet Tools")
        splitter.addWidget(self.right_tabs)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([680, 400])
        splitter.setChildrenCollapsible(False)
        body_layout.addWidget(splitter, stretch=1)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.import_btn = QPushButton("Import PNG...")
        apply_button_icon(self.import_btn, UiIcon.DOWNLOAD, size=13)
        footer.addWidget(self.import_btn)

        self.export_btn = QPushButton("Export PNG...")
        apply_button_icon(self.export_btn, UiIcon.COPY, size=13)
        footer.addWidget(self.export_btn)

        footer.addStretch()

        self.revert_btn = QPushButton("Revert")
        footer.addWidget(self.revert_btn)

        self.save_mod_btn = QPushButton("Save to Mod")
        self.save_mod_btn.setObjectName("SuccessBtn")
        self.save_mod_btn.hide()
        footer.addWidget(self.save_mod_btn)

        body_layout.addLayout(footer)
        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

        self._undo_shortcut = QShortcut(QKeySequence(), self)
        self._redo_shortcut = QShortcut(QKeySequence(), self)
        self._sync_keybinds()
        self._keybind_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._sync_keybinds)
        )

    def _sync_keybinds(self) -> None:
        km: KeybindManager = KeybindManager.get()
        self._undo_shortcut.setKey(km.get_qkeysequence(KeybindAction.SPRITE_UNDO))
        self._redo_shortcut.setKey(km.get_qkeysequence(KeybindAction.SPRITE_REDO))
        undo_txt: str = km.get_display_text(KeybindAction.SPRITE_UNDO)
        redo_txt: str = km.get_display_text(KeybindAction.SPRITE_REDO)
        self.undo_btn.setToolTip(
            f"Undo last sprite edit ({undo_txt})"
            if undo_txt != "Unbound"
            else "Undo last sprite edit"
        )
        self.redo_btn.setToolTip(
            f"Redo sprite edit ({redo_txt})"
            if redo_txt != "Unbound"
            else "Redo sprite edit"
        )
        self.draw_panel.refresh_keybind_labels()

    def _disconnect_keybind_settings(self) -> None:
        conn: Optional[QMetaObject.Connection] = self._keybind_conn
        if conn is not None:
            self._keybind_conn = None
            QObject.disconnect(conn)

    def _connect_signals(self) -> None:
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn.clicked.connect(self.redo)
        self._undo_shortcut.activated.connect(self.undo)
        self._redo_shortcut.activated.connect(self.redo)

        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_combo_changed)
        self.fit_btn.clicked.connect(self._on_fit_clicked)
        self.canvas.zoom_changed.connect(self._on_canvas_zoom_changed)
        self.canvas.cell_hovered.connect(self._on_cell_hovered)
        self.canvas.pixel_hovered.connect(self._on_pixel_hovered)
        self.canvas.color_picked.connect(self.draw_panel.set_primary_color)
        self.canvas.edit_committed.connect(self._on_edit_committed)

        self.right_tabs.currentChanged.connect(self._on_right_tab_changed)
        self.draw_panel.tool_changed.connect(self.canvas.set_draw_tool)
        self.draw_panel.color_changed.connect(self.canvas.set_primary_color)
        self.draw_panel.brush_changed.connect(self.canvas.set_brush)
        self.draw_panel.rect_filled_changed.connect(self.canvas.set_rect_filled)
        self.draw_panel.clip_cell_toggled.connect(self.canvas.set_clip_to_active_cell)
        self.draw_panel.pixel_grid_toggled.connect(self.canvas.set_show_pixel_grid)
        self.draw_panel.isolation_changed.connect(self._on_isolation_changed)

        self.combiner_panel.combine_applied.connect(self._on_combine_applied)
        self.tools_panel.grid_changed.connect(self._on_grid_changed)
        self.tools_panel.grid_overlay_toggled.connect(self._on_overlay_toggled)
        self.tools_panel.image_transformed.connect(self._on_image_transformed)
        self.tools_panel.bake_requested.connect(self._on_bake_requested)

        self.import_btn.clicked.connect(self._on_import_png)
        self.export_btn.clicked.connect(self._on_export_png)
        self.revert_btn.clicked.connect(self._on_revert)
        self.save_mod_btn.clicked.connect(self._on_save_to_mod)

    def has_unsaved_changes(self) -> bool:
        return self._current_revision != self._saved_revision

    def load_mod(self, mod_manager: ModManager, mod_id: str) -> bool:
        """Loads a mod's sprite_sheet.png and grid settings into the editor."""
        if self.has_unsaved_changes() and not self._confirm_discard("switching mods"):
            return False

        resolved = resolve_mod_path(mod_manager.mods_dir, mod_id)
        mod_dir: Optional[Path] = resolved.mod_dir
        if mod_dir is None or not mod_dir.is_dir():
            QMessageBox.warning(
                self, "Mod Not Found", f"Could not locate folder for '{mod_id}'."
            )
            return False

        temp_mgr = ModManager(mod_manager.mods_dir)
        if not temp_mgr.load_mod(mod_id, compile_behavior=False):
            QMessageBox.warning(
                self, "Load Error", f"Could not load mod configuration for '{mod_id}'."
            )
            return False

        sheet_path: Path = mod_dir / "sprite_sheet.png"
        img = QImage(str(sheet_path)) if sheet_path.is_file() else QImage()
        self._mod_manager = mod_manager
        self._mod_id = mod_id
        self._mod_display_name = temp_mgr.current_mod_name or mod_id
        self._mod_dir = mod_dir
        self._current_image = None if img.isNull() else img
        self._columns = max(1, int(temp_mgr.global_columns))
        self._rows = max(1, int(temp_mgr.global_rows))
        self._reset_history()
        self.save_mod_btn.show()
        self.tools_panel.set_bake_visible(True)
        self._sync_workspace_views()
        self._on_fit_clicked()
        DiscordRPCManager.get().push_context(
            "sprite_editor",
            details="Editing Sprite Sheet",
            state=f"{self._mod_display_name}",
            widget=self,
        )
        return True

    def open_standalone(self) -> None:
        """Switches the editor into standalone (non-mod-bound) workspace mode."""
        if self.has_unsaved_changes() and not self._confirm_discard("clearing workspace"):
            return
        self._mod_manager = None
        self._mod_id = None
        self._mod_display_name = ""
        self._mod_dir = None
        self.save_mod_btn.hide()
        self.tools_panel.set_bake_visible(False)
        self._sync_workspace_views()

    def _provide_current_sheet(self) -> Optional[tuple[QImage, int, int, str]]:
        if self._current_image is None or self._current_image.isNull():
            return None
        label: str = self._mod_display_name or "current_sheet"
        return (self._current_image, self._columns, self._rows, label)

    def _reset_history(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._current_revision = 0
        self._saved_revision = 0
        self._sync_undo_buttons()

    def _push_undo_snapshot(self, label: str) -> None:
        snap = _UndoSnapshot(
            image=self._current_image.copy() if self._current_image is not None else None,
            columns=self._columns,
            rows=self._rows,
            label=label,
        )
        self._undo_stack.append(snap)
        if len(self._undo_stack) > _MAX_UNDO_SNAPSHOTS:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._current_revision += 1
        self._sync_undo_buttons()
        self._update_header()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        current = _UndoSnapshot(
            image=self._current_image.copy() if self._current_image is not None else None,
            columns=self._columns,
            rows=self._rows,
            label="Undo",
        )
        prev = self._undo_stack.pop()
        self._redo_stack.append(current)
        self._current_image = prev.image
        self._columns = prev.columns
        self._rows = prev.rows
        self._current_revision -= 1
        self._sync_workspace_views()
        self._sync_undo_buttons()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        current = _UndoSnapshot(
            image=self._current_image.copy() if self._current_image is not None else None,
            columns=self._columns,
            rows=self._rows,
            label="Redo",
        )
        nxt = self._redo_stack.pop()
        self._undo_stack.append(current)
        self._current_image = nxt.image
        self._columns = nxt.columns
        self._rows = nxt.rows
        self._current_revision += 1
        self._sync_workspace_views()
        self._sync_undo_buttons()

    def _sync_undo_buttons(self) -> None:
        self.undo_btn.setEnabled(bool(self._undo_stack))
        self.redo_btn.setEnabled(bool(self._redo_stack))
        self.revert_btn.setEnabled(self.has_unsaved_changes() or self._mod_id is not None)
        self.export_btn.setEnabled(
            self._current_image is not None and not self._current_image.isNull()
        )

    def _sync_workspace_views(self) -> None:
        w: int = self._current_image.width() if self._current_image is not None else 0
        h: int = self._current_image.height() if self._current_image is not None else 0
        self.canvas.set_sheet(self._current_image, self._columns, self._rows)
        self.draw_panel.sync_grid(self._columns, self._rows)
        self.tools_panel.sync_state(w, h, self._columns, self._rows)
        self._update_header()
        self._update_info_banner()
        self._sync_undo_buttons()

    def _update_header(self) -> None:
        dirty: bool = self.has_unsaved_changes()
        if self._mod_id:
            self.mod_badge.setText(f"MOD  ·  {self._mod_display_name}")
            self.mod_badge.setObjectName("ModContextPack")
            title_base = f"Sprite Editor — {self._mod_display_name}"
        else:
            self.mod_badge.setText("STANDALONE WORKSPACE")
            self.mod_badge.setObjectName("ModContextStandalone")
            title_base = "Sprite Editor"
        repolish(self.mod_badge)
        self.unsaved_badge.setVisible(dirty)
        if self._isolated_cell is not None:
            r, c = self._isolated_cell
            self.isolated_badge.setText(f"ISOLATED  ·  R{r}:C{c}")
            self.isolated_badge.show()
        else:
            self.isolated_badge.hide()
        title: str = f"{title_base}{' *' if dirty else ''}"
        self.setWindowTitle(title)
        self.title_bar.title_label.setText(title)

    def _update_info_banner(self) -> None:
        if self._current_image is None or self._current_image.isNull():
            self.info_pills.set_pills([("No sprite sheet loaded.", PillTone.MUTED)])
            return
        w: int = self._current_image.width()
        h: int = self._current_image.height()
        tw: int = max(1, w // self._columns)
        th: int = max(1, h // self._rows)
        zoom_pct: int = int(round(self.canvas.zoom() * 100))
        pills: list[tuple[str, PillTone]] = [
            (f"Sheet: {w} x {h} px", PillTone.NEUTRAL),
            (f"Grid: {self._columns} x {self._rows}", PillTone.NEUTRAL),
            (f"Tile: {tw} x {th} px", PillTone.INFO),
            (f"Zoom: {zoom_pct}%", PillTone.MUTED),
        ]
        if self._hover_cell[0] >= 0 and self._hover_cell[1] >= 0:
            pills.append((
                f"Hover: R{self._hover_cell[0]}:C{self._hover_cell[1]}",
                PillTone.INFO,
            ))
        px_x, px_y, px_col = self._hover_pixel
        if px_x >= 0 and px_y >= 0 and px_col is not None:
            pills.append((
                f"Px: ({px_x}, {px_y}) {px_col.name(QColor.NameFormat.HexArgb).upper()}",
                PillTone.MUTED,
            ))
        self.info_pills.set_pills(pills)

    def _on_zoom_combo_changed(self, _index: int) -> None:
        if self._syncing_zoom:
            return
        z = self.zoom_combo.currentData()
        if isinstance(z, (int, float)):
            self.canvas.set_zoom(float(z))

    def _on_canvas_zoom_changed(self, zoom: float) -> None:
        self._syncing_zoom = True
        nearest_idx: int = min(
            range(len(_ZOOM_PRESETS)),
            key=lambda i: abs(_ZOOM_PRESETS[i] - zoom),
        )
        self.zoom_combo.setCurrentIndex(nearest_idx)
        self._syncing_zoom = False
        self._update_info_banner()

    def _on_fit_clicked(self) -> None:
        self.canvas.fit_to_viewport()

    def _on_cell_hovered(self, row: int, col: int) -> None:
        self._hover_cell = (row, col)
        self._update_info_banner()

    def _on_pixel_hovered(self, x: int, y: int, color: object) -> None:
        col: Optional[QColor] = color if isinstance(color, QColor) else None
        self._hover_pixel = (x, y, col)
        self._update_info_banner()

    def _on_right_tab_changed(self, index: int) -> None:
        self.canvas.set_draw_enabled(index == self._draw_tab_idx)

    def _on_isolation_changed(self, cell: object) -> None:
        if isinstance(cell, tuple) and len(cell) == 2:
            self._isolated_cell = (int(cell[0]), int(cell[1]))
        else:
            self._isolated_cell = None
        self.canvas.set_isolated_cell(self._isolated_cell)
        self.canvas.fit_to_viewport()
        self._update_header()
        self._update_info_banner()

    def _on_edit_committed(self, before: object, after: object, label: str) -> None:
        if not isinstance(before, QImage) or not isinstance(after, QImage):
            return
        snap = _UndoSnapshot(
            image=before.copy(),
            columns=self._columns,
            rows=self._rows,
            label=label,
        )
        self._undo_stack.append(snap)
        if len(self._undo_stack) > _MAX_UNDO_SNAPSHOTS:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._current_image = after.copy()
        self._current_revision += 1
        self._sync_undo_buttons()
        self._update_header()
        self._update_info_banner()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        focus = self.focusWidget()
        if (
            self.right_tabs.currentIndex() == self._draw_tab_idx
            and not isinstance(focus, (QLineEdit, QAbstractSpinBox))
        ):
            km: KeybindManager = KeybindManager.get()
            action_map: tuple[tuple[KeybindAction, DrawTool], ...] = (
                (KeybindAction.SPRITE_TOOL_PENCIL, DrawTool.PENCIL),
                (KeybindAction.SPRITE_TOOL_ERASER, DrawTool.ERASER),
                (KeybindAction.SPRITE_TOOL_BUCKET, DrawTool.BUCKET),
                (KeybindAction.SPRITE_TOOL_EYEDROPPER, DrawTool.EYEDROPPER),
                (KeybindAction.SPRITE_TOOL_LINE, DrawTool.LINE),
                (KeybindAction.SPRITE_TOOL_RECT, DrawTool.RECT),
            )
            for action, tool in action_map:
                if km.matches_key_event(action, event):
                    self.draw_panel.select_tool(tool)
                    event.accept()
                    return
            if km.matches_key_event(KeybindAction.SPRITE_SWAP_COLORS, event):
                self.draw_panel.swap_colors()
                event.accept()
                return
        super().keyPressEvent(event)

    def _on_overlay_toggled(self, show_grid: bool, show_labels: bool) -> None:
        self.canvas.set_overlay_options(show_grid=show_grid, show_labels=show_labels)

    def _on_grid_changed(self, cols: int, rows: int) -> None:
        if cols == self._columns and rows == self._rows:
            return
        self._push_undo_snapshot("Change grid")
        self._columns = max(1, int(cols))
        self._rows = max(1, int(rows))
        self.canvas.set_grid(self._columns, self._rows)
        self._update_info_banner()
        self._sync_undo_buttons()

    def _on_image_transformed(self, new_image: object, label: str) -> None:
        if not isinstance(new_image, QImage) or new_image.isNull():
            return
        self._push_undo_snapshot(label)
        self._current_image = new_image
        self._sync_workspace_views()

    def _on_combine_applied(self, result: object) -> None:
        if not isinstance(result, CombineSheetResult) or result.image is None:
            return
        self._push_undo_snapshot("Combine sprite sheets")
        self._current_image = result.image
        self._columns = max(1, result.columns)
        self._rows = max(1, result.rows)
        self._sync_workspace_views()
        self._on_fit_clicked()

    def _on_import_png(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Import Sprite Sheet", "", "Images (*.png *.webp *.jpg *.jpeg *.bmp)"
        )
        if not path_str:
            return
        img = QImage(path_str)
        if img.isNull():
            QMessageBox.warning(self, "Import Error", "Failed to load selected image.")
            return
        self._push_undo_snapshot("Import image")
        self._current_image = img
        self._sync_workspace_views()
        self._on_fit_clicked()

    def _on_export_png(self) -> None:
        if self._current_image is None or self._current_image.isNull():
            return
        default_name: str = (
            f"{self._mod_id}_sprite_sheet.png" if self._mod_id else "sprite_sheet.png"
        )
        out_str, _ = QFileDialog.getSaveFileName(
            self, "Export Sprite Sheet", default_name, "PNG Image (*.png)"
        )
        if not out_str:
            return
        ok, msg = save_sheet_image(
            Path(out_str), self._current_image, create_backup=False
        )
        if ok:
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
            QMessageBox.information(self, "Export Complete", msg)
        else:
            QMessageBox.warning(self, "Export Failed", msg)

    def _on_revert(self) -> None:
        if self._mod_id and self._mod_manager is not None:
            self._saved_revision = self._current_revision
            self.load_mod(self._mod_manager, self._mod_id)
            return
        if self._undo_stack:
            first = self._undo_stack[0]
            self._current_image = first.image
            self._columns = first.columns
            self._rows = first.rows
            self._reset_history()
            self._sync_workspace_views()

    def _on_bake_requested(self) -> None:
        if not self._mod_id or self._mod_manager is None:
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Bake Mod Crop and Stride",
            "This permanently bakes this mod's saved crop offsets and stride settings "
            "into sprite_sheet.png and reloads the sheet here. Continue?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        temp_mgr = ModManager(self._mod_manager.mods_dir)
        if not temp_mgr.load_mod(self._mod_id, compile_behavior=False):
            QMessageBox.warning(self, "Bake Error", "Failed to load mod configuration.")
            return
        if temp_mgr.bake_sprite_sheet():
            self._saved_revision = self._current_revision
            self.load_mod(self._mod_manager, self._mod_id)
            self.sheet_saved.emit(self._mod_id, self._columns, self._rows)
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
            QMessageBox.information(self, "Baked", "Sprite sheet crop/stride baked!")
        else:
            QMessageBox.warning(self, "Bake Error", "Failed to bake sprite sheet.")

    def _on_save_to_mod(self) -> bool:
        if not self._mod_id or self._mod_dir is None or self._mod_manager is None:
            return False
        if self._current_image is None or self._current_image.isNull():
            QMessageBox.warning(self, "Save Error", "No sprite sheet image to save.")
            return False

        target_path: Path = self._mod_dir / "sprite_sheet.png"
        ok, msg = save_sheet_image(target_path, self._current_image, create_backup=True)
        if not ok:
            QMessageBox.warning(self, "Save Error", msg)
            return False

        temp_mgr = ModManager(self._mod_manager.mods_dir)
        if temp_mgr.load_mod(self._mod_id, compile_behavior=False):
            if (
                temp_mgr.global_columns != self._columns or
                temp_mgr.global_rows != self._rows
            ):
                temp_mgr.global_columns = self._columns
                temp_mgr.global_rows = self._rows
                temp_mgr.save_mod_config(self._mod_id, temp_mgr.current_mod_name)

        self._saved_revision = self._current_revision
        self._update_header()
        self._sync_undo_buttons()
        self.sheet_saved.emit(self._mod_id, self._columns, self._rows)
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        QMessageBox.information(
            self, "Saved",
            f"Saved sprite_sheet.png ({self._columns}x{self._rows} grid) for "
            f"'{self._mod_display_name}'.",
        )
        return True

    def _confirm_discard(self, action_label: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Unsaved Sprite Sheet Changes")
        box.setText(f"You have unsaved sprite sheet changes before {action_label}.")
        save_btn = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        if not self._mod_id:
            save_btn.setVisible(False)
        box.setDefaultButton(cancel_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked == save_btn and self._mod_id:
            return self._on_save_to_mod()
        return clicked == discard_btn

    def _center_window(self) -> None:
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom: QRect = self.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        self.move(geom.topLeft())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def force_close(self) -> None:
        """Closes permanently without unsaved-changes prompts."""
        self._force_close = True
        self._disconnect_keybind_settings()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_close and self.has_unsaved_changes():
            if not self._confirm_discard("closing"):
                event.ignore()
                return
        self._disconnect_keybind_settings()
        DiscordRPCManager.get().pop_context("sprite_editor")
        self.canvas.cleanup()
        super().closeEvent(event)
