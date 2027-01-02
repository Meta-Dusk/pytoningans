from __future__ import annotations

import ctypes, sys
from ctypes import wintypes
from typing import TYPE_CHECKING, Any, cast, Optional, Union

from PySide6.QtCore import Qt, QPoint, QPointF, QEvent, QMetaObject, QObject, QRect
from PySide6.QtGui import QColor, QBrush, QCursor, QGuiApplication
from PySide6.QtWidgets import QMainWindow, QGraphicsView, QGraphicsScene, QApplication

from .api.fluid import FluidToolMode
from .api.types import Pos2D, Rect2D
from .constants import EntityState, RenderLayer
from .entity.indicators import DamageNumberItem, FloatingTextItem
from .entity.physics.helpers import get_body_hitboxes_local, get_compound_body_bounds
from .fluid import FluidSimulation
from .settings import SettingsManager
from .hardware_accel import (
    BatchedFieldItem,
    BatchedParticleField,
    HardwareAccelStatus,
    SpatialHashGrid,
    evaluate_accel_status,
)
from .vision_worker import HTCLIENT, HTTRANSPARENT
from .particle import ParticleManager

if TYPE_CHECKING:
    from PySide6.QtCore import QRectF, QObject, QByteArray
    from PySide6.QtGui import QScreen, QKeyEvent, QMouseEvent, QCloseEvent
    from PySide6.QtWidgets import QGraphicsItem, QGraphicsRectItem, QWidget
    from .entity_manager import EntityManager
    from .entity import BaseEntity, BaseStructure, BaseItem, Entity
    from .window_tracker import TrackedWindow
    from .spawning import SpawningSystem
    from .mod_manager import ModManager


_ABM_GETSTATE = 0x00000004
_ABM_GETTASKBARPOS = 0x00000005
_ABS_AUTOHIDE = 0x00000001
_ABE_LEFT = 0
_ABE_TOP = 1
_ABE_RIGHT = 2
_ABE_BOTTOM = 3
_GWL_EXSTYLE: int = -20
_WS_EX_TRANSPARENT: int = 0x00000020


def _set_hwnd_click_through(hwnd: int, enabled: bool) -> None:
    """Toggles Win32 WS_EX_TRANSPARENT on a layered overlay HWND (64-bit safe)."""
    if sys.platform != "win32" or hwnd == 0:
        return
    try:
        user32 = ctypes.windll.user32
        get_ptr = user32.GetWindowLongPtrW
        set_ptr = user32.SetWindowLongPtrW
        get_ptr.argtypes = [wintypes.HWND, ctypes.c_int]
        get_ptr.restype = ctypes.c_ssize_t
        set_ptr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_ptr.restype = ctypes.c_ssize_t
        ex_style: int = int(get_ptr(wintypes.HWND(hwnd), _GWL_EXSTYLE))
        new_style: int = (
            (ex_style | _WS_EX_TRANSPARENT)
            if enabled
            else (ex_style & ~_WS_EX_TRANSPARENT)
        )
        if new_style != ex_style:
            set_ptr(wintypes.HWND(hwnd), _GWL_EXSTYLE, new_style)
    except Exception:
        pass


class _APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
    ]


def _get_autohide_taskbar_edge() -> Optional[int]:
    """Returns the edge (ABE_*) of the Windows auto-hide taskbar if active, else None."""
    if sys.platform != "win32":
        return None
    try:
        abd = _APPBARDATA()
        abd.cbSize = ctypes.sizeof(_APPBARDATA)
        state = ctypes.windll.shell32.SHAppBarMessage(_ABM_GETSTATE, ctypes.byref(abd))
        if state & _ABS_AUTOHIDE:
            ctypes.windll.shell32.SHAppBarMessage(_ABM_GETTASKBARPOS, ctypes.byref(abd))
            return int(abd.uEdge)
    except Exception:
        return None
    return None

# TODO: Refactor the world script to be more modular!
class WorldView(QGraphicsView):
    """Specialized fullscreen view capturing mouse events for interactive placement."""

    def __init__(self, scene: QGraphicsScene, overlay: WorldOverlay) -> None:
        super().__init__(scene, overlay)
        self.overlay: WorldOverlay = overlay
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setStyleSheet("background: transparent; border: none;")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setOptimizationFlag(
            QGraphicsView.OptimizationFlag.DontSavePainterState, True
        )
        self.setOptimizationFlag(
            QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing, True
        )
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched == self.viewport():
            spawning_sys: SpawningSystem = self.overlay.entity_manager.spawning_system
            match event.type():
                case QEvent.Type.MouseMove:
                    if spawning_sys.handle_mouse_move(
                        self.overlay, cast("QMouseEvent", event)
                    ):
                        return True
                    if self.overlay.fluid.handle_mouse_move(
                        cast("QMouseEvent", event)
                    ):
                        return True
                case QEvent.Type.MouseButtonPress:
                    if spawning_sys.handle_mouse_press(
                        self.overlay, cast("QMouseEvent", event)
                    ):
                        return True
                    if self.overlay.fluid.handle_mouse_press(
                        cast("QMouseEvent", event)
                    ):
                        return True
                case QEvent.Type.MouseButtonRelease:
                    if spawning_sys.handle_mouse_release(
                        self.overlay, cast("QMouseEvent", event)
                    ):
                        return True
                    if self.overlay.fluid.handle_mouse_release(
                        cast("QMouseEvent", event)
                    ):
                        return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        from .keybinds import KeybindAction, KeybindManager

        if event.key() == Qt.Key.Key_Escape or KeybindManager.get().matches_key_event(
            KeybindAction.CANCEL_INTERACTIVE, event
        ):
            for entity in self.overlay.active_entities:
                if not entity.is_cursor_grabbed: continue
                entity.release_cursor()
            cancelled_fluid: bool = False
            for world in self.overlay.entity_manager.active_worlds:
                if world.fluid.is_tool_active:
                    world.fluid.set_active_tool(FluidToolMode.NONE)
                    cancelled_fluid = True
            if cancelled_fluid:
                event.accept()
                return
        if self.overlay.entity_manager.spawning_system.handle_key_press(
            self.overlay, event
        ):
            event.accept()
            return
        super().keyPressEvent(event)


class WorldOverlay(QMainWindow):
    """The transparent, fullscreen monitor overlay that acts as a **World**."""
    def __init__(self, screen: QScreen, manager: EntityManager) -> None:
        super().__init__()
        self.entity_manager: EntityManager = manager
        self.target_screen: QScreen = screen
        
        self.active_entities: list[Entity] = []
        self.active_structures: list[BaseStructure] = []
        self.active_items: list[BaseItem] = []
        self.active_floating_texts: list[FloatingTextItem] = []
        self.active_damage_numbers: list[FloatingTextItem] = self.active_floating_texts
        self.active_window_rects: list[QRect] = []
        self.active_windows: list[tuple[TrackedWindow, QRect]] = []
        self.active_taskbar_rects: list[QRect] = []
        self._prev_taskbar_top: Optional[int] = None
        self._last_scene_height: int = 0
        self._frame_all_objects: Optional[list[BaseEntity]] = None
        self._frame_solid_colliders: Optional[list[tuple[BaseEntity, QRect]]] = None
        self._frame_centers: Optional[dict[BaseEntity, tuple[float, float]]] = None
        self._frame_aabbs: Optional[
            dict[BaseEntity, tuple[float, float, float, float]]
        ] = None
        self._frame_spatial_centers: Optional[
            SpatialHashGrid[tuple[BaseEntity, float, float]]
        ] = None
        self._frame_spatial_solids: Optional[
            SpatialHashGrid[tuple[BaseEntity, QRect]]
        ] = None
        
        flags: Qt.WindowType = (
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint | 
            Qt.WindowType.Tool
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        self.scene = QGraphicsScene(self)
        self.scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)

        #? Invisible alpha=1 backing to enable
        #? Windows DWM hit testing when placement mode is active
        self.capture_item: QGraphicsRectItem = self.scene.addRect(
            0, 0, 1, 1,
            brush=QBrush(QColor(0, 0, 0, 1)),
            pen=Qt.PenStyle.NoPen
        )
        self.capture_item.setZValue(RenderLayer.CAPTURE_BACKING)
        self.capture_item.setVisible(False)
        self._spawning_input_capture: bool = False
        self._os_click_through: Optional[bool] = None

        self.fluid = FluidSimulation(self)
        self.fluid.graphics_item.setZValue(RenderLayer.FLUID_LAYER)
        self.scene.addItem(self.fluid.graphics_item)
        
        self.batched_field = BatchedParticleField()
        self.particle_manager = ParticleManager(
            self.scene, batched_field=self.batched_field
        )
        self._batched_field_item = BatchedFieldItem(self.batched_field)
        self._batched_field_item.setZValue(ParticleManager.get_particle_z_value())
        self._batched_field_item.setVisible(False)
        self.scene.addItem(self._batched_field_item)
        self._accel_status: HardwareAccelStatus = evaluate_accel_status(0)
        self._accel_settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._sync_batched_z)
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

    @property
    def screen_name(self) -> str:
        """Human-readable label matching the Control Panel monitor selector."""
        screens: list[QScreen] = QGuiApplication.screens()
        idx: int = 1
        for i, screen in enumerate(screens):
            if screen == self.target_screen:
                idx = i + 1
                break
        is_primary: bool = (self.target_screen == QGuiApplication.primaryScreen())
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

    @staticmethod
    def _compute_overlay_geometry(screen: QScreen) -> QRect:
        """
        Computes overlay bounds that exclude docked taskbars and avoid matching
        the full monitor rect (which triggers Windows DWM fullscreen detection
        and blocks auto-hide taskbar hover triggers).
        """
        avail: QRect = screen.availableGeometry()
        full: QRect = screen.geometry()
        if avail != full:
            return avail

        edge: Optional[int] = _get_autohide_taskbar_edge()
        if edge == _ABE_LEFT:
            return avail.adjusted(2, 0, 0, 0)
        if edge == _ABE_TOP:
            return avail.adjusted(0, 2, 0, 0)
        if edge == _ABE_RIGHT:
            return avail.adjusted(0, 0, -2, 0)
        return avail.adjusted(0, 0, 0, -2)

    def _sync_batched_z(self) -> None:
        self._batched_field_item.setZValue(ParticleManager.get_particle_z_value())

    def get_acceleration_status(self) -> HardwareAccelStatus:
        """Returns the latest smart hardware-acceleration status for this world."""
        return self._accel_status

    def closeEvent(self, event: QCloseEvent) -> None:
        conn: Optional[QMetaObject.Connection] = self._accel_settings_conn
        if conn is not None:
            self._accel_settings_conn = None
            QObject.disconnect(conn)
        self.particle_manager.cleanup()
        self.fluid.cleanup()
        super().closeEvent(event)

    def _apply_screen_geometry(self) -> None:
        old_height: int = self._last_scene_height
        overlay_geom: QRect = self._compute_overlay_geometry(self.target_screen)
        self.scene.setSceneRect(0, 0, overlay_geom.width(), overlay_geom.height())
        self.capture_item.setRect(0, 0, overlay_geom.width(), overlay_geom.height())
        self._batched_field_item.set_bounds(overlay_geom.width(), overlay_geom.height())
        self.fluid.set_bounds(overlay_geom.width(), overlay_geom.height())
        self.setGeometry(overlay_geom)
        self._last_scene_height = overlay_geom.height()
        if (
            old_height > 0 and
            overlay_geom.height() < old_height - 2 and
            SettingsManager.get().settings.enable_taskbar_physics
        ):
            self.apply_taskbar_push(
                float(overlay_geom.height()),
                float(old_height - overlay_geom.height()),
                16,
            )

    def apply_taskbar_push(
        self,
        new_floor_y: float,
        rise_px: float,
        dt_ms: int,
        horizontal_bounds: Optional[tuple[float, float]] = None,
    ) -> None:
        """Lifts grounded/overlapping entities upward and applies an upward velocity kick."""
        dt_scale: float = max(1.0, dt_ms / 16.0)
        kick: float = min(18.0, max(5.5, (rise_px / dt_scale) * 1.4))

        self.fluid.push_from_rising_floor(
            new_floor_y, rise_px, horizontal_bounds=horizontal_bounds
        )

        for obj in (*self.active_entities, *self.active_items, *self.active_structures):
            if (
                obj.is_dragged or
                not obj.is_physics_enabled or
                not obj.locks.physics or
                getattr(obj, "is_dead", False) or
                getattr(obj, "is_held", False)
            ):
                continue

            overlapping_hbs: list[QRect] = []
            for hb in get_body_hitboxes_local(obj):
                hb_left: float = obj.x() + hb.x()
                hb_right: float = hb_left + hb.width()
                hb_bottom: float = obj.y() + hb.y() + hb.height()
                if horizontal_bounds is not None and (
                    hb_right <= horizontal_bounds[0] or
                    hb_left >= horizontal_bounds[1]
                ):
                    continue
                overlapping_hbs.append(hb)
            if not overlapping_hbs:
                continue

            can_fly: bool = (
                obj.mod_manager.can_fly if obj.mod_manager is not None else False
            )
            min_target_y: Optional[float] = None
            for hb in overlapping_hbs:
                hb_bottom = obj.y() + hb.y() + hb.height()
                if can_fly and hb_bottom <= new_floor_y:
                    continue
                if hb_bottom >= new_floor_y - 4.0:
                    cand_y: float = float(new_floor_y - hb.y() - hb.height())
                    min_target_y = (
                        cand_y if min_target_y is None else min(min_target_y, cand_y)
                    )

            if min_target_y is not None:
                if obj.y() > min_target_y:
                    obj.setPos(obj.x(), min_target_y)
                obj.velocity_y = min(obj.velocity_y, -kick)
                obj._clear_target_pos()
                if obj.physics_sys is not None:
                    if obj.physics_sys.is_climbing:
                        obj.physics_sys.stop_climb()
                    obj.physics_sys.is_grounded = False
                    obj.physics_sys._ground_state_initialized = True
                if (
                    obj.anim_sys is not None and
                    obj.mod_manager is not None and
                    obj.mod_manager.entity_type == "entity"
                ):
                    obj.anim_sys.set_state(EntityState.JUMPING)

    def update_taskbar_rects(self, rects: list[QRect], dt_ms: int) -> None:
        """Updates raised taskbar bounds and pushes entities upward when the bar rises."""
        self.active_taskbar_rects = rects
        scene_bottom: int = int(self.scene.sceneRect().bottom())
        bottom_bars: list[QRect] = [
            r for r in rects if r.bottom() >= scene_bottom - 8 and r.height() >= 4
        ]
        curr_top: Optional[int] = min((r.top() for r in bottom_bars), default=None)
        if curr_top is not None:
            prev_top: int = (
                self._prev_taskbar_top if self._prev_taskbar_top is not None else scene_bottom
            )
            rise_px: int = max(0, prev_top - curr_top)
            self._prev_taskbar_top = curr_top
            if rise_px > 0:
                min_left: float = float(min(r.left() for r in bottom_bars))
                max_right: float = float(max(r.right() for r in bottom_bars))
                self.apply_taskbar_push(
                    float(curr_top),
                    float(rise_px),
                    dt_ms,
                    horizontal_bounds=(min_left, max_right),
                )
        else:
            self._prev_taskbar_top = None

    def set_input_capture(self, enabled: bool) -> None:
        """
        Toggles invisible alpha=1 surface backing so
        Windows DWM hit tests the overlay.
        """
        self._spawning_input_capture = bool(enabled)
        self.sync_input_capture()

    def sync_input_capture(self) -> None:
        """Updates input-capture backing visibility from spawning and fluid tools."""
        active: bool = self._spawning_input_capture or self.fluid.is_tool_active
        self.capture_item.setVisible(active)
        self._sync_os_click_through()
        self.view.viewport().update()

    def _should_capture_pointer(self, cursor_global: QPoint) -> bool:
        """
        Returns True when the pointer should hit this overlay instead of passing through.
        """
        if (
            self.entity_manager.spawning_system.is_active or
            self.fluid.is_tool_active
        ):
            widget_under: Optional[QWidget] = QApplication.widgetAt(cursor_global)
            if (
                widget_under is not None and
                widget_under.window() not in self.entity_manager.active_worlds
            ):
                return False
            return True

        if self.fluid._brush_down:
            return True
        for obj in (*self.active_entities, *self.active_items, *self.active_structures):
            if obj.is_dragged:
                return True

        if not self.geometry().contains(cursor_global):
            return False

        local_pos: QPoint = self.view.mapFromGlobal(cursor_global)
        scene_pos: QPointF = self.view.mapToScene(local_pos)
        items: list[QGraphicsItem] = self.scene.items(
            scene_pos,
            Qt.ItemSelectionMode.IntersectsItemShape,
            Qt.SortOrder.DescendingOrder,
            self.view.transform(),
        )
        for item in items:
            if item == self.capture_item or self._is_item_passthrough(item):
                continue
            return True
        return False

    def _sync_os_click_through(
        self, cursor_global: Optional[QPoint] = None
    ) -> None:
        pt: QPoint = cursor_global if cursor_global is not None else QCursor.pos()
        wants_click_through: bool = not self._should_capture_pointer(pt)
        if wants_click_through == self._os_click_through:
            return
        self._os_click_through = wants_click_through
        if (
            sys.platform == "win32" and
            QGuiApplication.platformName() == "windows" and
            self.isVisible()
        ):
            _set_hwnd_click_through(int(self.winId()), wants_click_through)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._os_click_through = None
        self._sync_os_click_through()
        
    @staticmethod
    def _is_item_passthrough(item: QGraphicsItem) -> bool:
        cur: Optional[QGraphicsItem] = item
        while cur is not None:
            if getattr(cur, "passthrough_mouse", False):
                return True
            cur = cur.parentItem()
        return False

    def nativeEvent(
        self, eventType: Union[QByteArray, bytes, bytearray, memoryview[int]],
        message: int
    ) -> object:
        msg: wintypes.MSG = wintypes.MSG.from_address(message.__int__())
        if msg.message == 0x0084: # WM_NCHITTEST
            x: int = ctypes.c_short(msg.lParam & 0xFFFF).value
            y: int = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
            
            # If interactive placement, region selection, or fluid tool mode is active
            if (
                self.entity_manager.spawning_system.is_active or
                self.fluid.is_tool_active
            ):
                cursor_global = QPoint(x, y)
                widget_under: Optional[QWidget] = QApplication.widgetAt(cursor_global)
                if (
                    widget_under is not None and
                    widget_under.window() not in self.entity_manager.active_worlds
                ):
                    return True, HTTRANSPARENT
                return True, HTCLIENT

            local_pos: QPoint = self.view.mapFromGlobal(QPoint(x, y))
            scene_pos: QPointF = self.view.mapToScene(local_pos)

            items: list[QGraphicsItem] = self.scene.items(
                scene_pos,
                Qt.ItemSelectionMode.IntersectsItemShape,
                Qt.SortOrder.DescendingOrder,
                self.view.transform(),
            )
            for item in items:
                if item == self.capture_item or self._is_item_passthrough(item):
                    continue
                return True, HTCLIENT

            return True, HTTRANSPARENT
            
        return super().nativeEvent(eventType, message)

    def spawn_damage_number(
        self, amount: int, scene_pos: QPointF, *, is_heal: bool = False
    ) -> None:
        indicator = DamageNumberItem(amount, scene_pos, is_heal)
        self.scene.addItem(indicator)
        self.active_floating_texts.append(indicator)

    def spawn_floating_text(
        self,
        text: str,
        pos: Pos2D | QPointF,
        *,
        color: Any = "#ffffff",
        outline_color: Optional[Any] = (12, 12, 12, 240),
        outline_width: float = 2.6,
        font_size: int = 11,
        font_family: str = "Pixel Code",
        bold: bool = True,
        duration_ms: int = 1000,
        rise_distance: float = 38.0,
        drift_x: float = 0.0,
        random_drift_x: float = 0.0,
        scale_pop: bool = True,
        fade_start: float = 0.6,
    ) -> None:
        """Spawns customizable floating text in world scene coordinates."""
        start_pos: QPointF = pos if isinstance(pos, QPointF) else QPointF(pos.x, pos.y)
        indicator = FloatingTextItem(
            text=text,
            start_pos=start_pos,
            color=color,
            outline_color=outline_color,
            outline_width=outline_width,
            font_size=font_size,
            font_family=font_family,
            bold=bold,
            duration_ms=duration_ms,
            rise_distance=rise_distance,
            drift_x=drift_x,
            random_drift_x=random_drift_x,
            scale_pop=scale_pop,
            fade_start=fade_start,
        )
        self.scene.addItem(indicator)
        self.active_floating_texts.append(indicator)

    def move_window(self, win_rect: QRect, dx: int, dy: int) -> bool:
        """
        Moves the desktop window associated with win_rect by (dx, dy).
        Updates local collision rects immediately and carries any entities standing on it.
        """
        if self.entity_manager.window_tracker is None:
            return False

        target_entry: Optional[tuple[TrackedWindow, QRect]] = None
        for tw, lr in self.active_windows:
            if lr is win_rect or lr == win_rect or lr.intersects(win_rect):
                target_entry = (tw, lr)
                break

        if target_entry is None:
            return False

        tw, lr = target_entry
        move_res = self.entity_manager.window_tracker.move_window(
            tw.hwnd, dx, dy
        )
        if move_res.success and (move_res.dx != 0 or move_res.dy != 0):
            actual_dx, actual_dy = move_res.dx, move_res.dy
            win_rect_updated: bool = False
            for entry_tw, entry_lr in self.active_windows:
                if entry_tw.hwnd == tw.hwnd:
                    entry_lr.translate(actual_dx, actual_dy)
                    if entry_lr is win_rect:
                        win_rect_updated = True
            if not win_rect_updated:
                win_rect.translate(actual_dx, actual_dy)

            # Carry any entities currently standing on top of this window platform
            for entity in self.active_entities:
                if entity.physics_sys is None: continue
                current_platform_rect: Optional[QRect] = entity.physics_sys.current_platform_rect
                if current_platform_rect is None: continue
                if (
                    current_platform_rect is win_rect or 
                    current_platform_rect is lr or 
                    current_platform_rect == win_rect
                ):
                    entity.setPos(entity.x() + actual_dx, entity.y() + actual_dy)

            return True
        return False

    def _build_frame_snapshot(
        self,
    ) -> dict[BaseEntity, QPointF]:
        """Builds reusable per-tick spatial lists, float centers, AABBs, and solid colliders."""
        all_objs: list[BaseEntity] = [
            *self.active_entities,
            *self.active_items,
            *self.active_structures,
        ]
        frame_centers: dict[BaseEntity, tuple[float, float]] = {}
        frame_aabbs: dict[BaseEntity, tuple[float, float, float, float]] = {}
        frame_solids: list[tuple[BaseEntity, QRect]] = []
        centers_qpt: dict[BaseEntity, QPointF] = {}

        use_spatial: bool = self._accel_status.engaged
        spatial_centers: Optional[SpatialHashGrid[tuple[BaseEntity, float, float]]] = (
            SpatialHashGrid(cell_size=128.0) if use_spatial else None
        )
        spatial_solids: Optional[SpatialHashGrid[tuple[BaseEntity, QRect]]] = (
            SpatialHashGrid(cell_size=128.0) if use_spatial else None
        )

        for obj in all_objs:
            ox: float = obj.x()
            oy: float = obj.y()
            hb: QRect = get_compound_body_bounds(obj)
            cx: float = ox + hb.x() + hb.width() * 0.5
            cy: float = oy + hb.y() + hb.height() * 0.5
            frame_centers[obj] = (cx, cy)
            centers_qpt[obj] = QPointF(cx, cy)
            frame_aabbs[obj] = obj._compute_union_aabb_world()

            mm: Optional[ModManager] = obj.mod_manager
            is_solid: bool = bool(mm is not None and mm.solid_collision)
            if (
                spatial_centers is not None
                and not is_solid
                and not getattr(obj, "is_dead", False)
            ):
                spatial_centers.insert_point((obj, cx, cy), cx, cy)

            if (
                is_solid and
                not obj.is_dragged and
                not getattr(obj, "is_dead", False) and
                not getattr(obj, "is_held", False)
            ):
                for lhb in get_body_hitboxes_local(obj):
                    if lhb.width() <= 0 or lhb.height() <= 0: continue
                    world_rect = QRect(
                        int(round(ox + lhb.x())),
                        int(round(oy + lhb.y())),
                        lhb.width(),
                        lhb.height(),
                    )
                    entry: tuple[BaseEntity, QRect] = (obj, world_rect)
                    frame_solids.append(entry)
                    if spatial_solids is not None:
                        spatial_solids.insert_rect(
                            entry,
                            float(world_rect.left()),
                            float(world_rect.top()),
                            float(world_rect.right()),
                            float(world_rect.bottom()),
                        )

        self._frame_all_objects = all_objs
        self._frame_centers = frame_centers
        self._frame_aabbs = frame_aabbs
        self._frame_solid_colliders = frame_solids
        self._frame_spatial_centers = spatial_centers
        self._frame_spatial_solids = spatial_solids
        return centers_qpt

    def update_systems(self, dt: int) -> None:
        has_objs: bool = bool(
            self.active_structures or self.active_entities or self.active_items
        )
        centers: Optional[dict[BaseEntity, QPointF]] = (
            self._build_frame_snapshot() if has_objs else None
        )
        frame_aabbs_ref: Optional[
            dict[BaseEntity, tuple[float, float, float, float]]
        ] = None
        frame_solids_ref: Optional[list[tuple[BaseEntity, QRect]]] = None
        try:
            # Tick static/interactive structures first
            if self.active_structures:
                for struct in list(self.active_structures):
                    struct.update_systems(dt, centers)

            # Tick mobile entities
            if self.active_entities:
                for entity in list(self.active_entities):
                    entity.update_systems(dt, centers)

            # Tick items
            if self.active_items:
                for item in list(self.active_items):
                    item.update_systems(dt, centers)
            frame_aabbs_ref = self._frame_aabbs
            frame_solids_ref = self._frame_solid_colliders
        finally:
            self._frame_all_objects = None
            self._frame_solid_colliders = None
            self._frame_centers = None
            self._frame_aabbs = None
            self._frame_spatial_centers = None
            self._frame_spatial_solids = None

        # Tick particles, emitters, and projectile collisions
        self.particle_manager.set_world_accel_engaged(self._accel_status.engaged)
        if (
            self.particle_manager.active_particles or
            self.particle_manager.active_emitters
        ):
            dt_sec: float = dt / 1000.0
            scene_rect: QRectF = self.scene.sceneRect()
            self.particle_manager.update(
                dt_sec=dt_sec,
                bounds_w=scene_rect.width(),
                bounds_h=scene_rect.height(),
                window_tracker=self.entity_manager.window_tracker,
                active_entities=cast(list["BaseEntity"], self.active_entities),
                entity_aabbs=frame_aabbs_ref,
            )

        # Step high-density batched particle field in one flat-array pass
        if self.batched_field.count > 0:
            scene_rect_bf: QRectF = self.scene.sceneRect()
            surviving: int = self.batched_field.step(
                dt / 1000.0,
                scene_rect_bf.width(),
                scene_rect_bf.height(),
                obstacle_rects=self.active_window_rects,
            )
            if surviving > 0:
                if not self._batched_field_item.isVisible():
                    self._batched_field_item.setVisible(True)
                self._batched_field_item.update_dirty_region()
            else:
                self._batched_field_item.update_dirty_region()
                self._batched_field_item.setVisible(False)
        elif self._batched_field_item.isVisible():
            self._batched_field_item.setVisible(False)

        # Step per-world 2D fluid simulation & 2-way entity coupling
        if self.fluid.has_activity:
            pre_load: int = (
                len(self.active_entities)
                + len(self.active_structures)
                + len(self.active_items)
                + len(self.particle_manager.active_particles)
                + self.batched_field.count
                + self.fluid.count
            )
            self._accel_status = evaluate_accel_status(pre_load)
            scene_rect_fl: QRectF = self.scene.sceneRect()
            cursor_local: Optional[tuple[float, float]] = None
            if self.isVisible():
                g_pos: QPoint = QCursor.pos()
                geom: QRect = self.geometry()
                lx: float = float(g_pos.x() - geom.x())
                ly: float = float(g_pos.y() - geom.y())
                if 0.0 <= lx <= geom.width() and 0.0 <= ly <= geom.height():
                    cursor_local = (lx, ly)
            self.fluid.update(
                dt / 1000.0,
                scene_rect_fl.width(),
                scene_rect_fl.height(),
                window_rects=self.active_window_rects,
                taskbar_rects=self.active_taskbar_rects,
                solid_colliders=frame_solids_ref,
                entities=cast(list["BaseEntity"], self.active_entities),
                items=cast(list["BaseEntity"], self.active_items),
                cursor_local=cursor_local,
                use_gpu=self._accel_status.engaged,
            )

        # Keep OS-level click-through aligned with entities vs. fluid/desktop
        if self.isVisible():
            self._sync_os_click_through()

        total_load: int = (
            len(self.active_entities)
            + len(self.active_structures)
            + len(self.active_items)
            + len(self.particle_manager.active_particles)
            + self.batched_field.count
            + self.fluid.count
        )
        self._accel_status = evaluate_accel_status(total_load)
        self.particle_manager.set_world_accel_engaged(self._accel_status.engaged)

        # Tick floating text and combat numbers in a single O(N) pass
        if self.active_floating_texts:
            surviving_texts: list[FloatingTextItem] = []
            for num in self.active_floating_texts:
                if num.tick(dt):
                    if num.scene() is not None:
                        self.scene.removeItem(num)
                else:
                    surviving_texts.append(num)
            self.active_floating_texts = surviving_texts
            self.active_damage_numbers = surviving_texts
