"""Preview playback, manual stepping, crop overlay, and bake mixin for `AnimationSubsystem`."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QMessageBox

from pytoningans.core.constants import AnimationMeta
from ....theme import UiIcon, apply_button_icon

if TYPE_CHECKING:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QLabel,
        QPushButton,
        QSpinBox,
        QStackedWidget,
    )
    from ...controller import ModEditorController
    from .state_panel import StateConfigPanel


class _AnimationPreviewMixin:
    """Manages frame playback, manual stepping, crop dragging, and sheet baking."""

    if TYPE_CHECKING:
        manual_frame_changed: Any
        controller: ModEditorController
        state_panel: StateConfigPanel
        state_combo: QComboBox
        preview_label: Any
        manual_mode_btn: QPushButton
        prev_frame_btn: QPushButton
        next_frame_btn: QPushButton
        frame_stack: QStackedWidget
        live_frame_label: QLabel
        manual_frame_spin: QSpinBox
        crop_check: QCheckBox
        bake_btn: QPushButton
        cell_width_spin: QSpinBox
        cell_height_spin: QSpinBox
        width_spin: QSpinBox
        height_spin: QSpinBox
        offset_x_spin: QSpinBox
        offset_y_spin: QSpinBox
        _preview_timer: QTimer
        _preview_frame: int
        _last_displayed_frame: int
        _is_manual_mode: bool
        _is_updating_ui: bool

        def _on_meta_edited(self, *_) -> None: ...
        def load_data(self) -> None: ...

    @staticmethod
    def _resolve_playback_frame(
        meta: Optional[AnimationMeta], raw_frame: int
    ) -> tuple[int, int]:
        """Normalizes `raw_frame` to `[0, total_frames - 1]` respecting loop mode."""
        total_frames: int = (
            max(1, (meta.end_frame - meta.start_frame) + 1) if meta else 1
        )
        if meta is None or meta.loop:
            return raw_frame % total_frames, total_frames
        return max(0, min(raw_frame, total_frames - 1)), total_frames

    def _update_live_frame_readout(
        self, frame_idx: int, meta: Optional[AnimationMeta]
    ) -> None:
        total_frames: int = (
            max(1, (meta.end_frame - meta.start_frame) + 1) if meta else 1
        )
        fps: int = meta.fps if meta else 10
        self.live_frame_label.setText(
            f"Frame: {frame_idx}/{total_frames - 1} • {fps} FPS"
        )

    def _sync_manual_frame_bounds(self, meta: Optional[AnimationMeta] = None) -> None:
        if meta is None:
            state: Optional[str] = self.state_combo.currentData()
            if state is None:
                return
            meta = self.controller.get_meta(state)
        total_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
        clamped: int = min(max(0, self._preview_frame), total_frames - 1)
        self.manual_frame_spin.blockSignals(True)
        self.manual_frame_spin.setMaximum(total_frames - 1)
        self.manual_frame_spin.setSuffix(f"/{total_frames - 1}")
        self.manual_frame_spin.setValue(clamped)
        self.manual_frame_spin.blockSignals(False)
        self._update_live_frame_readout(clamped, meta)
        self._last_displayed_frame = clamped

    def _update_preview(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return

        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if not self._is_manual_mode:
            self._preview_frame, total_frames = self._resolve_playback_frame(
                meta, self._preview_frame + 1
            )
        else:
            total_frames = (
                max(1, (meta.end_frame - meta.start_frame) + 1)
                if meta is not None else 1
            )
            self._preview_frame = max(0, min(self._preview_frame, total_frames - 1))

        frame_idx: int = self._preview_frame
        if frame_idx != self._last_displayed_frame:
            self.manual_frame_spin.blockSignals(True)
            self.manual_frame_spin.setValue(frame_idx)
            self.manual_frame_spin.blockSignals(False)
            self._update_live_frame_readout(frame_idx, meta)
            self._last_displayed_frame = frame_idx

        anchor, hitbox = self.controller.manager.get_frame_physics(
            state, frame_idx, anim_override=state
        )
        hold_pt: Optional[QPoint] = self.controller.manager.get_frame_hold_point(
            state, frame_idx, anim_override=state
        )
        is_attack: bool = False
        atk_hitbox = QRect(0, 0, 0, 0)
        if meta is not None:
            mapped_idx: int = (
                frame_idx % total_frames if meta.loop
                else min(frame_idx, total_frames - 1)
            )
            if meta.reverse:
                mapped_idx = (total_frames - 1) - mapped_idx
            ov: Optional[dict[str, Any]] = meta.frame_overrides.get(str(mapped_idx))
            if ov:
                is_attack = bool(ov.get("is_attack_frame", False))
                atk_hitbox = QRect(
                    ov.get("attack_x", 0), ov.get("attack_y", 0),
                    ov.get("attack_w", 0), ov.get("attack_h", 0),
                )

        hb_shape = self.controller.manager.get_frame_hitbox_shape(
            state, frame_idx, anim_override=state
        )
        extra_specs = self.controller.manager.get_frame_extra_hitbox_specs(
            state, frame_idx, anim_override=state
        )
        self.preview_label.attack_range = self.controller.manager.attack_range
        self.preview_label.update_physics_overlay(
            anchor, hitbox, atk_hitbox,
            hold_anchor=hold_pt,
            has_hold_point=hold_pt is not None,
            is_attack_frame=is_attack,
            extra_hitboxes=[(t, r) for t, r, _ in extra_specs],
            hitbox_shape=hb_shape,
            extra_hitbox_shapes=[s for _, _, s in extra_specs],
        )

        if self.preview_label.show_crop:
            fixed_pad: Optional[QPoint] = (
                self.preview_label.crop_origin_offset
                if self.preview_label.is_dragging_crop
                else None
            )
            preview = self.controller.get_raw_preview(
                state, frame_idx, fixed_padding=fixed_pad
            )
            frame = preview.canvas
            self.preview_label.crop_rect = preview.crop_rect
            self.preview_label.crop_origin_offset = preview.origin_offset
            self.preview_label.crop_cell_rect = preview.cell_rect
        else:
            self.preview_label.crop_origin_offset = QPoint(0, 0)
            self.preview_label.crop_cell_rect = QRect()
            frame = self.controller.get_frame(state, frame_idx)

        (
            self.preview_label.setPixmap(frame) if frame
            else self.preview_label.setText("No Image")
        )

    def _restart_preview(self) -> None:
        self._last_displayed_frame = -1
        self._preview_frame = 0 if self._is_manual_mode else -1
        self._update_preview()

    def set_manual_mode(self, enabled: bool) -> None:
        self._is_manual_mode = enabled
        self.manual_mode_btn.blockSignals(True)
        self.manual_mode_btn.setChecked(enabled)
        self.manual_mode_btn.setText("Live Mode" if enabled else "Manual Mode")
        apply_button_icon(
            self.manual_mode_btn,
            UiIcon.PLAY if enabled else UiIcon.PAUSE,
            size=12,
        )
        self.manual_mode_btn.blockSignals(False)

        self.prev_frame_btn.setEnabled(enabled)
        self.next_frame_btn.setEnabled(enabled)
        self.frame_stack.setCurrentIndex(1 if enabled else 0)

        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(
            self.state_combo.currentData() or ""
        )
        if enabled:
            self._preview_timer.stop()
            total_frames: int = (
                max(1, (meta.end_frame - meta.start_frame) + 1) if meta else 1
            )
            self._preview_frame = max(0, min(self._preview_frame, total_frames - 1))
            self._sync_manual_frame_bounds(meta)
            self._update_preview()
            self.manual_frame_changed.emit(self._preview_frame)
        else:
            self._sync_manual_frame_bounds(meta)
            self._preview_timer.start()

    def set_manual_frame(self, frame_idx: int) -> None:
        state: Optional[str] = self.state_combo.currentData()
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(
            state or ""
        )
        total_frames: int = (
            max(1, (meta.end_frame - meta.start_frame) + 1)
            if meta is not None else 1
        )
        clamped: int = max(0, min(frame_idx, total_frames - 1))
        self._preview_frame = clamped
        self.manual_frame_spin.blockSignals(True)
        self.manual_frame_spin.setValue(clamped)
        self.manual_frame_spin.blockSignals(False)
        self._last_displayed_frame = clamped
        if not self._is_manual_mode:
            self.set_manual_mode(True)
        else:
            self._update_preview()
        self.manual_frame_changed.emit(clamped)

    def _on_manual_frame_spin_changed(self, value: int) -> None:
        if self._is_manual_mode:
            self._preview_frame = value
            self._last_displayed_frame = value
            self._update_preview()
            self.manual_frame_changed.emit(value)

    def _on_physics_overlay_toggled(self, checked: bool) -> None:
        self.preview_label.show_physics_overlay = bool(checked)
        self.preview_label.update()

    def _on_borders_toggled(self, checked: bool) -> None:
        self.preview_label.show_borders = checked
        self.preview_label.update()

    def _on_crop_toggled(self, checked: bool) -> None:
        self.preview_label.show_crop = checked
        self._update_preview()

    def _on_crop_dragged(self, x: int, y: int, w: int, h: int) -> None:
        """Instantly updates the UI spinboxes while dragging the red overlay."""
        self._is_updating_ui = True
        self.offset_x_spin.setValue(x)
        self.offset_y_spin.setValue(y)
        self.width_spin.setValue(w)
        self.height_spin.setValue(h)
        self._is_updating_ui = False
        self._on_meta_edited()

    def _on_reset_crop_clicked(self) -> None:
        self._is_updating_ui = True
        self.cell_width_spin.setValue(0)
        self.cell_height_spin.setValue(0)
        self.width_spin.setValue(0)
        self.height_spin.setValue(0)
        self.offset_x_spin.setValue(0)
        self.offset_y_spin.setValue(0)
        self._is_updating_ui = False
        self._on_meta_edited()
        self._update_preview()

    def _on_bake_clicked(self) -> None:
        self.bake_btn.setEnabled(False)
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self.state_panel,
            "Bake Sprite Sheet",
            "This will permanently crop the physical sprite_sheet.png "
            "file and reset your offsets to 0.\n\nAre you sure?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.controller.bake_sprite_sheet():
                self.crop_check.setChecked(False)
                self.preview_label.crop_rect = QRect()
                self.load_data()
                self._restart_preview()
                QMessageBox.information(
                    self.state_panel,
                    "Success",
                    "Sprite sheet successfully baked and optimized!",
                )
            else:
                QMessageBox.critical(
                    self.state_panel,
                    "Error",
                    "Failed to overwrite sprite_sheet.png. Ensure the file isn't open in an image editor.",
                )
        self.bake_btn.setEnabled(True)

    def _on_apply_all_clicked(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self.state_panel,
            "Apply Crop to All",
            "This will overwrite the Width, Height, Offset X, and Offset Y of "
            "EVERY state with the current state's values.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.controller.apply_crop_to_all(state)
            QMessageBox.information(
                self.state_panel,
                "Success",
                "Crop settings successfully applied to all animation states!",
            )

    def _on_range_toggled(self, checked: bool) -> None:
        self.preview_label.show_attack_range = checked
        self.preview_label.update()
