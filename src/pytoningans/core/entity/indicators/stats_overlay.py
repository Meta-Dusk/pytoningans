from __future__ import annotations

import collections
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QMetaObject, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QMenu, QWidget

from ...hardware_accel import AccelBackendKind, evaluate_accel_status
from ...settings import HardwareAccelerationMode, SettingsManager

if TYPE_CHECKING:
    from PySide6.QtGui import (
        QCloseEvent,
        QContextMenuEvent,
        QMouseEvent,
        QPaintEvent,
        QScreen,
    )
    from PySide6.QtWidgets import QStyleOptionGraphicsItem
    from ...entity_manager import EntityManager
    from ...world import WorldOverlay
    from ...particle import ParticleManager


_COMPACT_WIDTH: float = 184.0
_COMPACT_HEIGHT: float = 66.0
_VERBOSE_WIDTH: float = 256.0
_VERBOSE_HEIGHT: float = 230.0
_PADDING: float = 10.0
_CORNER_RADIUS: float = 8.0
_UPDATE_INTERVAL_MS: int = 500   # repaint at most twice per second

_BG_COLOR = QColor(10, 10, 10, 192)
_BORDER_COLOR = QColor(255, 255, 255, 42)
_DIVIDER_COLOR = QColor(255, 255, 255, 32)
_FPS_COLOR = QColor(100, 220, 100)
_TEXT_COLOR = QColor(220, 220, 220)
_MUTED_COLOR = QColor(166, 173, 200)
_WARN_COLOR = QColor(255, 180, 60)
_BAD_COLOR = QColor(255, 80, 80)

_FONT_TITLE = QFont("Pixel Code", 7, QFont.Weight.Bold)
_FONT_VALUE = QFont("Pixel Code", 10, QFont.Weight.Bold)
_FONT_LABEL = QFont("Pixel Code", 7)
_FONT_ROW_VALUE = QFont("Pixel Code", 7, QFont.Weight.Bold)

_BOUNDING = QRectF(0.0, 0.0, _COMPACT_WIDTH, _COMPACT_HEIGHT)


@dataclass(frozen=True, slots=True, kw_only=True)
class SystemStatsSnapshot:
    """Immutable snapshot rendered by `StatsOverlayWindow`."""

    fps: float = 0.0
    sim_tps: float = 0.0
    living_count: int = 0
    dead_count: int = 0
    structure_count: int = 0
    item_count: int = 0
    particle_count: int = 0
    batched_particle_count: int = 0
    sandbox_count: int = 0
    sandbox_backend: str = ""
    particles_active: bool = True
    sandbox_active: bool = True
    emitter_count: int = 0
    world_count: int = 0
    time_scale: float = 1.0
    is_paused: bool = False
    accel_label: str = "Off"
    accel_engaged: bool = False


def _fps_color(fps: float) -> QColor:
    if fps >= 50:
        return _FPS_COLOR
    if fps >= 30:
        return _WARN_COLOR
    return _BAD_COLOR


class StatsOverlayItem(QGraphicsItem):
    """A draggable, always-on-top overlay that displays FPS and entity count.

    It is designed to be added to a ``QGraphicsScene`` at a very high Z-value
    so it renders above all other scene items.  It updates its content at most
    twice per second to minimise paint overhead.
    """

    def __init__(self, entity_manager: EntityManager) -> None:
        super().__init__()
        self.entity_manager = entity_manager
        self._fps_samples: collections.deque[float] = collections.deque(maxlen=60)
        self._repaint_acc: int = 0
        self._display_fps: float = 0.0
        self._display_entities: int = 0

        self.setZValue(99_999)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, False)
        self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setToolTip("FPS / System Stats  —  drag to reposition")

    # ------------------------------------------------------------------
    # QGraphicsItem interface
    # ------------------------------------------------------------------

    def boundingRect(self) -> QRectF:
        return _BOUNDING

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem, /,
        widget: Optional[QWidget] = None
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Background
        path = QPainterPath()
        path.addRoundedRect(_BOUNDING, _CORNER_RADIUS, _CORNER_RADIUS)
        painter.fillPath(path, _BG_COLOR)
        painter.setPen(QPen(_BORDER_COLOR, 1.0))
        painter.drawPath(path)

        fps: float = self._display_fps
        entities: int = self._display_entities

        x: float = _PADDING
        # Title row
        painter.setFont(_FONT_TITLE)
        painter.setPen(_TEXT_COLOR)
        painter.drawText(
            QRectF(x, 7, _COMPACT_WIDTH - x * 2, 12),
            Qt.AlignmentFlag.AlignCenter, "SYSTEM STATS"
        )

        # FPS row
        painter.setFont(_FONT_VALUE)
        painter.setPen(_fps_color(fps))
        fps_str: str = f"{fps:.1f} FPS"
        painter.drawText(
            QRectF(x, 20, _COMPACT_WIDTH - x * 2, 18),
            Qt.AlignmentFlag.AlignCenter, fps_str
        )

        # Entity row
        painter.setFont(_FONT_LABEL)
        painter.setPen(_TEXT_COLOR)
        painter.drawText(
            QRectF(x, 42, _COMPACT_WIDTH - x * 2, 14),
            Qt.AlignmentFlag.AlignCenter,
            f"Entities: {entities}",
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_stats(self, dt: int) -> None:
        """
        Called every global tick with the elapsed milliseconds since last tick.
        """
        if dt > 0:
            self._fps_samples.append(1000.0 / dt)

        self._repaint_acc += dt
        if self._repaint_acc < _UPDATE_INTERVAL_MS: return
        
        self._repaint_acc = 0
        if self._fps_samples:
            self._display_fps = sum(self._fps_samples) / len(self._fps_samples)
        self._display_entities = len(self.entity_manager.active_entities)
        self.setCacheMode(QGraphicsItem.CacheMode.NoCache)   # bust cache
        self.update()
        self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)


class StatsOverlayWindow(QWidget):
    """
    A standalone, frameless, always-on-top FPS / System Stats window that can be
    dragged freely across multiple monitors and toggled between compact and verbose modes.
    """

    def __init__(self, entity_manager: EntityManager) -> None:
        super().__init__(None)
        self.entity_manager: EntityManager = entity_manager
        self._fps_samples: collections.deque[float] = collections.deque(maxlen=60)
        self._tps_samples: collections.deque[tuple[int, int]] = collections.deque(
            maxlen=60
        )
        self._repaint_acc: int = 0
        self._display_fps: float = 0.0
        self._display_entities: int = 0
        self._verbose: bool = bool(SettingsManager.get().settings.show_fps_verbose)
        self._snapshot: SystemStatsSnapshot = SystemStatsSnapshot()
        self._drag_offset: Optional[QPoint] = None
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._on_settings_changed)
        )

        self.setWindowTitle("System Stats")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._sync_mode_size()
        self.refresh_now()

    def cleanup(self) -> None:
        """Idempotently disconnects settings listeners."""
        conn: Optional[QMetaObject.Connection] = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def _on_settings_changed(self) -> None:
        verbose: bool = bool(SettingsManager.get().settings.show_fps_verbose)
        if verbose != self._verbose:
            self._verbose = verbose
            self._sync_mode_size()
            self.refresh_now()

    def _sync_mode_size(self) -> None:
        if self._verbose:
            self.setFixedSize(int(_VERBOSE_WIDTH) + 4, int(_VERBOSE_HEIGHT) + 2)
            self.setToolTip(
                "System Stats (Verbose) — drag to move (right-click for options)"
            )
        else:
            self.setFixedSize(int(_COMPACT_WIDTH) + 4, int(_COMPACT_HEIGHT) + 2)
            self.setToolTip(
                "FPS / System Stats — drag to move (right-click for options)"
            )
        if self.isVisible():
            screen: Optional[QScreen] = (
                QGuiApplication.screenAt(self.frameGeometry().center())
                or QGuiApplication.primaryScreen()
            )
            if screen is not None:
                avail = screen.availableGeometry()
                nx: int = max(avail.left(), min(self.x(), avail.right() - self.width()))
                ny: int = max(
                    avail.top(), min(self.y(), avail.bottom() - self.height())
                )
                self.move(nx, ny)

    def _collect_snapshot(self) -> SystemStatsSnapshot:
        em: EntityManager = self.entity_manager
        fps: float = (
            sum(self._fps_samples) / len(self._fps_samples)
            if self._fps_samples
            else self._display_fps
        )
        total_ms: int = sum(sample_dt for sample_dt, _ in self._tps_samples)
        total_ticks: int = sum(sample_ticks for _, sample_ticks in self._tps_samples)
        sim_tps: float = (total_ticks * 1000.0 / total_ms) if total_ms > 0 else 0.0

        entities = em.active_entities
        dead_count: int = sum(
            1 for e in entities if bool(getattr(e, "is_dead", False))
        )
        living_count: int = len(entities) - dead_count
        structure_count: int = len(em.active_structures)
        item_count: int = len(em.active_items)

        particle_count: int = 0
        batched_count: int = 0
        sandbox_count: int = 0
        sandbox_using_gpu: bool = False
        emitter_count: int = 0
        any_particles_active: bool = False
        any_sandbox_active: bool = False
        worlds: list[WorldOverlay] = em.active_worlds
        for world in worlds:
            if world.is_particle_system_active:
                any_particles_active = True
                pm: ParticleManager = world.particle_manager
                particle_count += len(pm.active_particles)
                emitter_count += len(pm.active_emitters)
                batched_count += world.batched_particle_count
            if world.is_sandbox_active:
                sb = world.sandbox
                any_sandbox_active = True
                sandbox_count += sb.count
                if sb.count > 0 and "GPU" in sb.active_backend:
                    sandbox_using_gpu = True

        sandbox_backend: str = (
            ("GPU" if sandbox_using_gpu else "CPU") if sandbox_count > 0 else ""
        )
        total_load: int = (
            len(entities)
            + structure_count
            + item_count
            + particle_count
            + batched_count
            + sandbox_count
        )
        accel = evaluate_accel_status(total_load)
        if accel.mode == HardwareAccelerationMode.OFF:
            accel_label: str = "Off"
        elif accel.engaged and sandbox_using_gpu:
            accel_label = "Active (GL 4.3)"
        elif accel.engaged:
            accel_label = (
                "Active (GL)"
                if accel.active_backend == AccelBackendKind.GPU_OPENGL
                else "Active (Batch)"
            )
        else:
            accel_label = f"Auto ({total_load}/{accel.threshold})"

        return SystemStatsSnapshot(
            fps=fps,
            sim_tps=sim_tps,
            living_count=living_count,
            dead_count=dead_count,
            structure_count=structure_count,
            item_count=item_count,
            particle_count=particle_count,
            batched_particle_count=batched_count,
            sandbox_count=sandbox_count,
            sandbox_backend=sandbox_backend,
            particles_active=any_particles_active,
            sandbox_active=any_sandbox_active,
            emitter_count=emitter_count,
            world_count=len(worlds),
            time_scale=float(em.time_scale),
            is_paused=bool(em.is_paused),
            accel_label=accel_label,
            accel_engaged=accel.engaged,
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            path = QPainterPath()
            path.addRoundedRect(rect, _CORNER_RADIUS, _CORNER_RADIUS)
            painter.fillPath(path, _BG_COLOR)
            painter.setPen(QPen(_BORDER_COLOR, 1.0))
            painter.drawPath(path)

            x: float = _PADDING
            w: float = rect.width() - x * 2.0

            if not self._verbose:
                painter.setFont(_FONT_TITLE)
                painter.setPen(_TEXT_COLOR)
                painter.drawText(
                    QRectF(x, 7.0, w, 12.0),
                    Qt.AlignmentFlag.AlignCenter,
                    "SYSTEM STATS",
                )

                painter.setFont(_FONT_VALUE)
                painter.setPen(_fps_color(self._display_fps))
                painter.drawText(
                    QRectF(x, 21.0, w, 18.0),
                    Qt.AlignmentFlag.AlignCenter,
                    f"{self._display_fps:.1f} FPS",
                )

                painter.setFont(_FONT_LABEL)
                painter.setPen(_TEXT_COLOR)
                painter.drawText(
                    QRectF(x, 43.0, w, 14.0),
                    Qt.AlignmentFlag.AlignCenter,
                    f"Entities: {self._display_entities}",
                )
                return

            s: SystemStatsSnapshot = self._snapshot
            painter.setFont(_FONT_TITLE)
            painter.setPen(_MUTED_COLOR)
            painter.drawText(
                QRectF(x, 7.0, w, 13.0),
                Qt.AlignmentFlag.AlignCenter,
                "SYSTEM STATS (VERBOSE)",
            )

            half_w: float = w * 0.5
            painter.setFont(_FONT_VALUE)
            painter.setPen(_fps_color(s.fps))
            painter.drawText(
                QRectF(x, 23.0, half_w, 18.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{s.fps:.1f} FPS",
            )

            if s.is_paused:
                painter.setPen(_WARN_COLOR)
                tps_txt: str = "PAUSED"
            else:
                painter.setPen(
                    _fps_color(s.sim_tps) if s.sim_tps > 0.0 else _MUTED_COLOR
                )
                tps_txt = f"{s.sim_tps:.1f} TPS"
            painter.drawText(
                QRectF(x + half_w, 23.0, half_w, 18.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                tps_txt,
            )

            painter.setPen(QPen(_DIVIDER_COLOR, 1.0))
            painter.drawLine(int(x), 46, int(x + w), 46)

            living_txt: str = (
                f"{s.living_count} ({s.dead_count} dead)"
                if s.dead_count > 0
                else str(s.living_count)
            )
            sim_txt: str = (
                f"{'Paused' if s.is_paused else f'{s.time_scale:.1f}x'} · "
                f"{s.world_count} mon"
            )
            particles_txt: str = (
                str(s.particle_count) if s.particles_active else "Dormant"
            )
            sandbox_txt: str = (
                f"{s.sandbox_count} ({s.sandbox_backend})"
                if s.sandbox_count > 0
                else ("0" if s.sandbox_active else "Dormant")
            )
            rows: tuple[tuple[str, str, QColor], ...] = (
                ("Living:", living_txt, _TEXT_COLOR),
                ("Structures:", str(s.structure_count), _TEXT_COLOR),
                ("Items:", str(s.item_count), _TEXT_COLOR),
                (
                    "Particles:",
                    particles_txt,
                    _TEXT_COLOR if s.particles_active else _MUTED_COLOR,
                ),
                ("Batched Fx:", str(s.batched_particle_count), _TEXT_COLOR),
                (
                    "Sandbox:",
                    sandbox_txt,
                    _FPS_COLOR
                    if (s.sandbox_count > 0 and s.sandbox_backend == "GPU")
                    else (_TEXT_COLOR if s.sandbox_active else _MUTED_COLOR),
                ),
                ("Emitters:", str(s.emitter_count), _TEXT_COLOR),
                (
                    "Accel:",
                    s.accel_label,
                    _FPS_COLOR if s.accel_engaged else _TEXT_COLOR,
                ),
                ("Sim / Worlds:", sim_txt, _MUTED_COLOR),
            )

            y: float = 54.0
            row_h: float = 18.0
            for label_txt, val_txt, val_color in rows:
                painter.setFont(_FONT_LABEL)
                painter.setPen(_MUTED_COLOR)
                painter.drawText(
                    QRectF(x, y, w * 0.48, row_h),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    label_txt,
                )
                painter.setFont(_FONT_ROW_VALUE)
                painter.setPen(val_color)
                painter.drawText(
                    QRectF(x + w * 0.46, y, w * 0.54, row_h),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    val_txt,
                )
                y += row_h
        finally:
            painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._drag_offset is not None and
            (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = QMenu(self)
        verbose_action = menu.addAction("Verbose Mode")
        verbose_action.setCheckable(True)
        verbose_action.setChecked(self._verbose)
        menu.addSeparator()
        hide_action = menu.addAction("Hide FPS Overlay")
        chosen = menu.exec(event.globalPos())
        if chosen is verbose_action:
            SettingsManager.get().update_settings(show_fps_verbose=not self._verbose)
        elif chosen is hide_action:
            SettingsManager.get().update_settings(show_fps=False)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.cleanup()
        super().closeEvent(event)

    def refresh_now(self) -> None:
        """Immediately recomputes displayed stats snapshot and schedules a repaint."""
        snap: SystemStatsSnapshot = self._collect_snapshot()
        self._snapshot = snap
        self._display_fps = snap.fps
        self._display_entities = len(self.entity_manager.active_entities)
        self.update()

    def update_stats(self, dt: int, *, sim_ticks: int = 0) -> None:
        """Called every global tick with elapsed milliseconds and simulation steps."""
        if dt > 0:
            self._fps_samples.append(1000.0 / dt)
            self._tps_samples.append((dt, max(0, int(sim_ticks))))

        self._repaint_acc += dt
        if self._repaint_acc < _UPDATE_INTERVAL_MS:
            return

        self._repaint_acc = 0
        self.refresh_now()
