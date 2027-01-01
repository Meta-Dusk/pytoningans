from __future__ import annotations

from typing import Optional
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from ...components import PreviewLabel, VerticalResizeHandle
from pytoningans.ui.theme import UiIcon, apply_button_icon


class AnimationPreviewPanel(QWidget):
    """Panel containing the live animation preview viewport, interactive resize handle, and zoom controls."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
        
        title = QLabel("Sprite Viewer")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setObjectName("PreviewTitle")
        
        self.preview_label = PreviewLabel()
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setFixedHeight(220)
        self.preview_label.setFrameStyle(QFrame.Shape.Box | QFrame.Shadow.Sunken)
        
        self.resize_handle = VerticalResizeHandle(
            self.preview_label, default_height=220, min_height=120, max_height=750
        )
        self.resize_handle.height_changed.connect(self._on_height_changed)
        
        preview_ctrls = QHBoxLayout()
        preview_ctrls.setContentsMargins(0, 6, 0, 0)
        self.preview_zoom_spin = QSpinBox()
        self.preview_zoom_spin.setPrefix("Zoom: "); self.preview_zoom_spin.setSuffix("x")
        self.preview_zoom_spin.setRange(1, 20)
        self.preview_zoom_spin.setValue(self.preview_label.zoom)

        self.preview_reset_btn = QPushButton("Reset View")
        apply_button_icon(self.preview_reset_btn, UiIcon.RESET_VIEW, size=13)
        self.restart_btn = QPushButton("Restart Animation")
        apply_button_icon(self.restart_btn, UiIcon.REFRESH, size=13)
        self.expand_btn = QPushButton("[+] Expand")
        self.expand_btn.setToolTip(
            "Quickly toggle between standard (220px) and tall (420px) preview height"
        )
        self.expand_btn.clicked.connect(self._toggle_expand)

        preview_ctrls.addWidget(self.preview_zoom_spin)
        preview_ctrls.addWidget(self.preview_reset_btn)
        preview_ctrls.addWidget(self.restart_btn)
        preview_ctrls.addWidget(self.expand_btn)

        # Manual / Frame-by-Frame Mode Controls
        manual_ctrls = QHBoxLayout()
        manual_ctrls.setContentsMargins(0, 4, 0, 0)
        self.manual_mode_btn = QPushButton("Manual Mode")
        apply_button_icon(self.manual_mode_btn, UiIcon.PAUSE, size=12)
        self.manual_mode_btn.setCheckable(True)
        self.manual_mode_btn.setToolTip(
            "Toggle between live animation playback and manual frame-by-frame inspection."
        )

        self.prev_frame_btn = QPushButton("")
        apply_button_icon(self.prev_frame_btn, UiIcon.ARROW_LEFT, size=13)
        self.prev_frame_btn.setFixedWidth(64)
        self.prev_frame_btn.setEnabled(False)

        self.frame_stack = QStackedWidget()
        self.frame_stack.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.live_frame_label = QLabel("Frame: 0/0")
        self.live_frame_label.setObjectName("LiveFrameReadout")
        self.live_frame_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.live_frame_label.setAlignment(
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        )
        self.live_frame_label.setToolTip(
            "Live playback frame counter (switch to Manual Mode to scrub frames)."
        )

        self.frame_spin = QSpinBox()
        self.frame_spin.setPrefix("Frame: ")
        self.frame_spin.setMinimum(0)
        self.frame_spin.setToolTip(
            "Scrub or enter a frame index for frame-by-frame inspection."
        )

        self.frame_stack.addWidget(self.live_frame_label)
        self.frame_stack.addWidget(self.frame_spin)
        self.frame_stack.setCurrentIndex(0)

        self.next_frame_btn = QPushButton("")
        apply_button_icon(self.next_frame_btn, UiIcon.ARROW_RIGHT, size=13)
        self.next_frame_btn.setFixedWidth(64)
        self.next_frame_btn.setEnabled(False)

        manual_ctrls.addWidget(self.manual_mode_btn)
        manual_ctrls.addWidget(self.prev_frame_btn)
        manual_ctrls.addWidget(self.frame_stack, stretch=1)
        manual_ctrls.addWidget(self.next_frame_btn)

        layout.addWidget(title)
        layout.addSpacing(4)
        layout.addWidget(self.preview_label)
        layout.addWidget(self.resize_handle)
        layout.addLayout(preview_ctrls)
        layout.addLayout(manual_ctrls)

    def is_expanded(self) -> bool:
        """Returns True when the sprite viewer height is in expanded mode."""
        return self.preview_label.height() >= 360

    def set_preview_height(self, height: int) -> None:
        """Clamps and applies the sprite viewer height and syncs the toggle label."""
        clamped: int = max(120, min(750, int(height)))
        self.preview_label.setFixedHeight(clamped)
        self._on_height_changed(clamped)

    def set_expanded(self, expanded: bool, *, expanded_height: int = 420) -> None:
        """Switches the sprite viewer between compact (220px) and expanded height."""
        self.set_preview_height(expanded_height if expanded else 220)

    def _toggle_expand(self) -> None:
        self.set_expanded(not self.is_expanded())

    def _on_height_changed(self, height: int) -> None:
        if height >= 360:
            self.expand_btn.setText("[-] Compact")
        else:
            self.expand_btn.setText("[+] Expand")
