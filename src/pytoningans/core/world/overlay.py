"""Concrete WorldOverlay QMainWindow composing input, taskbar, and simulation mixins."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import TYPE_CHECKING, Any, Optional, Union

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication
from PySide6.QtWidgets import QGraphicsScene, QMainWindow

from ..api.types import Pos2D, Rect2D
from ..constants import RenderLayer
from ..sandbox import SandboxSimulation, release_shared_sandbox_gpu_backend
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

        self._sandbox: Optional[SandboxSimulation] = None
        self._batched_field: Optional[BatchedParticleField] = None
        self._particle_manager: Optional[ParticleManager] = None
        self._batched_field_item: Optional[BatchedFieldItem] = None
        self._particles_idle_ms: int = 0
        self._accel_status = evaluate_accel_status(0)
        self._accel_settings_conn: Optional[QMetaObject.Connection] = None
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

    @property
    def is_sandbox_active(self) -> bool:
        """Returns True if the per-world sandbox simulation is currently instantiated."""
        return self._sandbox is not None

    @property
    def sandbox_count(self) -> int:
        """Returns active sandbox particle count without waking a dormant engine."""
        return self._sandbox.count if self._sandbox is not None else 0

    @property
    def has_sandbox_activity(self) -> bool:
        """Returns True if the sandbox has particles, emitters, or an active tool."""
        return self._sandbox.has_activity if self._sandbox is not None else False

    @property
    def is_sandbox_tool_active(self) -> bool:
        """Returns True if an interactive sandbox desktop tool is active."""
        return self._sandbox.is_tool_active if self._sandbox is not None else False

    @property
    def sandbox(self) -> SandboxSimulation:
        """Lazily instantiates and attaches the per-world 2D sandbox simulation."""
        if self._sandbox is None:
            sb = SandboxSimulation(self)
            r: QRectF = self.scene.sceneRect()
            sb.set_bounds(r.width(), r.height())
            sb.graphics_item.setZValue(RenderLayer.SANDBOX_LAYER)
            self.scene.addItem(sb.graphics_item)
            self._sandbox = sb
        return self._sandbox

    def deactivate_sandbox(self) -> bool:
        """
        Tears down the sandbox simulation and releases shared GPU resources if unused.
        """
        sb: Optional[SandboxSimulation] = self._sandbox
        if sb is None:
            return False
        self._sandbox = None
        sb.cleanup()
        if sb.graphics_item.scene() is not None:
            self.scene.removeItem(sb.graphics_item)
        if not any(
            w.is_sandbox_active for w in self.entity_manager.active_worlds
        ):
            release_shared_sandbox_gpu_backend()
        return True

    @property
    def is_particle_system_active(self) -> bool:
        """Returns True if either the particle manager or batched field is live."""
        return self._particle_manager is not None or self._batched_field is not None

    @property
    def has_particle_activity(self) -> bool:
        """Returns True if any VFX particle, emitter, or batched particle is active."""
        if self._particle_manager is not None and (
            self._particle_manager.active_particles
            or self._particle_manager.active_emitters
        ):
            return True
        return self._batched_field is not None and self._batched_field.count > 0

    @property
    def particle_count(self) -> int:
        """Returns active QGraphicsItem particle count without waking the manager."""
        return (
            len(self._particle_manager.active_particles)
            if self._particle_manager is not None
            else 0
        )

    @property
    def batched_particle_count(self) -> int:
        """Returns active batched particle count without waking the field."""
        return self._batched_field.count if self._batched_field is not None else 0

    @property
    def emitter_count(self) -> int:
        """Returns active particle emitter count without waking the manager."""
        return (
            len(self._particle_manager.active_emitters)
            if self._particle_manager is not None
            else 0
        )

    def _ensure_batched_field(self) -> BatchedParticleField:
        if self._batched_field is None:
            field = BatchedParticleField()
            item = BatchedFieldItem(field)
            r: QRectF = self.scene.sceneRect()
            item.set_bounds(r.width(), r.height())
            item.setZValue(ParticleManager.get_particle_z_value())
            item.setVisible(False)
            self.scene.addItem(item)
            self._batched_field = field
            self._batched_field_item = item
            if self._accel_settings_conn is None:
                self._accel_settings_conn = (
                    SettingsManager.get().settings_changed.connect(
                        self._sync_batched_z
                    )
                )
            if self._particle_manager is not None:
                self._particle_manager.batched_field = field
        return self._batched_field

    @property
    def batched_field(self) -> BatchedParticleField:
        """Lazily instantiates and attaches the flat-array batched particle field."""
        return self._ensure_batched_field()

    @property
    def particle_manager(self) -> ParticleManager:
        """Lazily instantiates the per-world VFX `ParticleManager`."""
        if self._particle_manager is None:
            self._particle_manager = ParticleManager(
                self.scene,
                batched_field=self._batched_field,
                batched_field_provider=self._ensure_batched_field,
            )
        return self._particle_manager

    def _detach_idle_batched_field(self, *, force: bool = False) -> bool:
        field: Optional[BatchedParticleField] = self._batched_field
        if field is None:
            return False
        if not force and field.count > 0:
            return False
        if force:
            field.clear()
        conn: Optional[QMetaObject.Connection] = self._accel_settings_conn
        if conn is not None:
            self._accel_settings_conn = None
            QObject.disconnect(conn)
        item: Optional[BatchedFieldItem] = self._batched_field_item
        self._batched_field_item = None
        if item is not None and item.scene() is not None:
            self.scene.removeItem(item)
        if self._particle_manager is not None:
            self._particle_manager.batched_field = None
        self._batched_field = None
        return True

    def deactivate_particle_system(self, *, force: bool = False) -> bool:
        """Reclaims idle batched field and VFX `ParticleManager` when unused."""
        if not force and self.has_particle_activity:
            return False
        detached: bool = self._detach_idle_batched_field(force=force)
        pm: Optional[ParticleManager] = self._particle_manager
        if pm is not None:
            has_live_owners: bool = bool(
                self.active_entities or self.active_structures or self.active_items
            )
            if force or not has_live_owners:
                pm.cleanup()
                self._particle_manager = None
                self._particles_idle_ms = 0
                return True
            pm.trim_pool()
            return False
        return detached

    def _sync_batched_z(self) -> None:
        if self._batched_field_item is not None:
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
        self.deactivate_particle_system(force=True)
        self.deactivate_sandbox()
        super().closeEvent(event)
