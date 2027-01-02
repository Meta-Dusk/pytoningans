"""Concrete WorldOverlay QMainWindow composing input, taskbar, and simulation mixins."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import TYPE_CHECKING, Any, Union

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QGraphicsScene, QMainWindow

from ..api.types import Pos2D, Rect2D
from ..constants import RenderLayer
from ..sandbox import SandboxSimulation
from ..hardware_accel import (
    BatchedFieldItem,
    BatchedParticleField,
    HardwareAccelStatus,
    evaluate_accel_status,
)
from ..particle import ParticleManager
from ..settings import SettingsManager
from .input_mixin import WorldInputMixin
from .simulation_mixin import WorldSimulationMixin
from .taskbar_mixin import WorldTaskbarMixin
from .view import WorldView
from .win32_overlay import compute_overlay_geometry

if TYPE_CHECKING:
    from PySide6.QtCore import QByteArray, QMetaObject, QRect, QRectF
    from PySide6.QtGui import QCloseEvent, QScreen
    from ..entity_manager import EntityManager
    from ..custom_ui import CustomUIManager

__all__ = ["WorldOverlay"]


class WorldOverlay(
    WorldInputMixin,
    WorldTaskbarMixin,
    WorldSimulationMixin,
    QMainWindow,
):
    """The transparent, fullscreen monitor overlay that acts as a **World**."""

    ui: CustomUIManager

    def __init__(self, screen: QScreen, manager: EntityManager) -> None:
        super().__init__()
        self.entity_manager = manager
        self.target_screen = screen

        self.active_entities = []
        self.active_structures = []
        self.active_items = []
        self.active_floating_texts = []
        self.active_damage_numbers = self.active_floating_texts
        self.active_window_rects = []
        self.active_windows = []
        self.active_taskbar_rects = []
        self._prev_taskbar_top = None
        self._last_scene_height = 0
        self._frame_all_objects = None
        self._frame_solid_colliders = None
        self._frame_sandbox_solids = None
        self._frame_centers = None
        self._frame_aabbs = None
        self._frame_spatial_centers = None
        self._frame_spatial_solids = None

        flags: Qt.WindowType = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.scene = QGraphicsScene(self)
        self.scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)

        # Invisible alpha=1 backing to enable Windows DWM hit testing during placement
        self.capture_item = self.scene.addRect(
            0, 0,
            1, 1,
            brush=QBrush(QColor(0, 0, 0, 1)),
            pen=Qt.PenStyle.NoPen,
        )
        self.capture_item.setZValue(RenderLayer.CAPTURE_BACKING)
        self.capture_item.setVisible(False)
        self._spawning_input_capture = False
        self._os_click_through = None

        self.sandbox = SandboxSimulation(self)
        self.sandbox.graphics_item.setZValue(RenderLayer.SANDBOX_LAYER)
        self.scene.addItem(self.sandbox.graphics_item)

        self.batched_field = BatchedParticleField()
        self.particle_manager = ParticleManager(
            self.scene, batched_field=self.batched_field
        )
        self._batched_field_item = BatchedFieldItem(self.batched_field)
        self._batched_field_item.setZValue(ParticleManager.get_particle_z_value())
        self._batched_field_item.setVisible(False)
        self.scene.addItem(self._batched_field_item)
        self._accel_status = evaluate_accel_status(0)
        self._accel_settings_conn = SettingsManager.get().settings_changed.connect(
            self._sync_batched_z
        )
        self.ui = manager.ui_manager

        self.view = WorldView(self.scene, self)
        self.setCentralWidget(self.view)
        self._apply_screen_geometry()
        self.target_screen.availableGeometryChanged.connect(
            lambda _r: self._apply_screen_geometry()
        )
        self.target_screen.geometryChanged.connect(
            lambda _r: self._apply_screen_geometry()
        )

    @staticmethod
    def _compute_overlay_geometry(screen: QScreen) -> QRect:
        return compute_overlay_geometry(screen)

    @property
    def screen_name(self) -> str:
        """Human-readable label matching the Control Panel monitor selector."""
        screens: list[QScreen] = QGuiApplication.screens()
        idx: int = 1
        for i, screen in enumerate(screens):
            if screen == self.target_screen:
                idx = i + 1
                break
        is_primary: bool = self.target_screen == QGuiApplication.primaryScreen()
        return f"Monitor {idx} ({'Primary' if is_primary else 'Secondary'})"

    @property
    def bounds(self) -> Rect2D:
        """Local world scene rectangle."""
        r: QRectF = self.scene.sceneRect()
        return Rect2D(float(r.x()), float(r.y()), float(r.width()), float(r.height()))

    @property
    def screen_rect(self) -> Rect2D:
        """Global desktop rectangle of this overlay window."""
        g: QRect = self.geometry()
        return Rect2D(float(g.x()), float(g.y()), float(g.width()), float(g.height()))

    def scene_to_global(self, pos: Pos2D) -> Pos2D:
        """Maps a local scene coordinate into global desktop coordinates."""
        g: QRect = self.geometry()
        return Pos2D(float(g.x()) + float(pos.x), float(g.y()) + float(pos.y))

    def _sync_batched_z(self) -> None:
        self._batched_field_item.setZValue(ParticleManager.get_particle_z_value())

    def get_acceleration_status(self) -> HardwareAccelStatus:
        """Returns the latest smart hardware-acceleration status for this world."""
        return self._accel_status

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._os_click_through = None
        self._sync_os_click_through()

    def nativeEvent(
        self,
        eventType: Union[QByteArray, bytes, bytearray, memoryview[int]],
        message: int,
    ) -> object:
        msg: wintypes.MSG = wintypes.MSG.from_address(message.__int__())
        if msg.message == 0x0084:  # WM_NCHITTEST
            x: int = ctypes.c_short(msg.lParam & 0xFFFF).value
            y: int = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
            return self._handle_wm_nchittest(x, y)
        return super().nativeEvent(eventType, message)

    def closeEvent(self, event: QCloseEvent) -> None:
        conn: QMetaObject.Connection | None = self._accel_settings_conn
        if conn is not None:
            self._accel_settings_conn = None
            QObject.disconnect(conn)
        self.particle_manager.cleanup()
        self.sandbox.cleanup()
        super().closeEvent(event)
