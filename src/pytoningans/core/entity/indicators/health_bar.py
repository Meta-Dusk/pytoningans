from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional, cast, Any

from PySide6.QtWidgets import QGraphicsItem
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QFontMetrics
from PySide6.QtCore import QRectF, Qt

from ...constants import RenderLayer
from ...settings import SettingsManager, HealthBarMode

if TYPE_CHECKING:
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget, QGraphicsScene
    from ...entity import Entity


class HealthBarItem(QGraphicsItem):
    """
    Overhead health bar attached to an Entity.\n
    **Features**:
    - Flashing ghost depletion bar (smoothly drains the subtracted health chunk).
    - Proportional screen shake on damage impact.
    - Centered numeric HP values (current / max).
    - Auto-hide on damage timer or persistent visibility based on settings.
    """

    _NAME_FONT: Optional[QFont] = None
    _NAME_FM: Optional[QFontMetrics] = None
    _HP_FONT: Optional[QFont] = None

    @classmethod
    def _get_name_font_and_metrics(cls) -> tuple[QFont, QFontMetrics]:
        if cls._NAME_FONT is None or cls._NAME_FM is None:
            font = QFont("Pixel Code", 8)
            font.setBold(True)
            cls._NAME_FONT = font
            cls._NAME_FM = QFontMetrics(font)
        return cls._NAME_FONT, cls._NAME_FM

    @classmethod
    def _get_hp_font(cls) -> QFont:
        if cls._HP_FONT is None:
            font = QFont("Pixel Code", 7)
            font.setBold(True)
            cls._HP_FONT = font
        return cls._HP_FONT

    def __init__(self, parent_entity: Entity) -> None:
        super().__init__(None)
        self.entity: Optional[Entity] = parent_entity
        self.passthrough_mouse: bool = True
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)
        self.setZValue(RenderLayer.UI_HEALTH_BAR)

        self.card_w: float = 64.0
        self.card_h: float = 27.0
        self.bar_w: float = 64.0
        self.bar_h: float = 27.0
        self._cached_name_key: tuple[str, float] = ("", -1.0)
        self._cached_card_w: float = 64.0

        init_hp: float = float(parent_entity.current_health)
        self.current_hp: float = init_hp
        self.ghost_hp: float = init_hp

        # Feedback timers (ms)
        self.ghost_delay_left: int = 0
        self.flash_time_left: int = 0

        # Shake state
        self.shake_time_left: int = 0
        self.shake_duration: int = 0
        self.shake_amplitude: float = 0.0

        # Auto-hide and fade timers (ms)
        self.visibility_timer: int = 0
        self.fade_time_left: int = 0
        self.is_hovered: bool = False

        from ...settings import SettingsManager
        SettingsManager.get().settings_changed.connect(self.apply_settings)
        self._signals_connected: bool = True

        self._sync_scene()
        self.update_position()
        self.apply_settings()

    def set_hovered(self, hovered: bool) -> None:
        """Shows or fades out the health bar based on mouse cursor hover state."""
        self.is_hovered = hovered
        if self.entity is None:
            return
        if hovered:
            if not self.entity.is_dead:
                self.update_position()
                self.show()
                self.setOpacity(1.0)
                self.fade_time_left = 0
                self.update()
        else:
            settings = SettingsManager.get().settings
            if (
                settings.health_bar_mode == HealthBarMode.ALWAYS and
                not self.entity.is_dead
            ):
                pass
            elif self.visibility_timer > 0:
                pass
            else:
                self.fade_time_left = 350
            self.update()

    def detach_signals(self) -> None:
        if not self._signals_connected: return
        try:
            SettingsManager.get().settings_changed.disconnect(self.apply_settings)
        except Exception: pass
        finally:
            self._signals_connected = False

    def detach(self) -> None:
        """Tears down signals, scene attachment, and parent circular reference."""
        self.detach_signals()
        self.setParentItem(cast(Any, None))
        if self.scene():
            self.scene().removeItem(self)
        self.entity = None

    def apply_settings(self) -> None:
        if self.entity is None: return
        mode: str = SettingsManager.get().settings.health_bar_mode
        match mode:
            case HealthBarMode.ALWAYS:
                if not self.entity.is_dead:
                    self.update_position()
                    self.show()
                    self.setOpacity(1.0)
                else:
                    self.hide()
            case HealthBarMode.HIDDEN:
                self.hide()
            case HealthBarMode.ON_DAMAGE:
                if self.visibility_timer <= 0 and self.fade_time_left <= 0:
                    self.hide()
        self.update()

    def on_damage_taken(self, damage: int, new_hp: int, old_hp: int) -> None:
        if self.entity is None: return
        settings = SettingsManager.get().settings

        self.current_hp = float(max(0, new_hp))
        if self.ghost_hp < float(old_hp):
            self.ghost_hp = float(old_hp)

        self.ghost_delay_left = 220
        self.flash_time_left = 180

        # Proportional shake calculation
        max_hp: int = max(1, self.entity.mod_manager.max_health if self.entity.mod_manager else 100)
        dmg_ratio: float = max(0.05, min(1.0, damage / max_hp))
        self.shake_duration = int(180 + 220 * dmg_ratio)
        self.shake_time_left = self.shake_duration
        self.shake_amplitude = 2.0 + 6.0 * dmg_ratio

        if settings.health_bar_mode != HealthBarMode.HIDDEN:
            self.visibility_timer = settings.auto_hide_delay_ms
            self.fade_time_left = 0
            self.setOpacity(1.0)
            self.update_position()
            self.show()

        self.update()

    def on_heal(self, heal_amount: int, new_hp: int, old_hp: int) -> None:
        settings = SettingsManager.get().settings

        self.current_hp = float(new_hp)
        self.ghost_hp = float(new_hp)

        if settings.health_bar_mode != HealthBarMode.HIDDEN:
            self.visibility_timer = settings.auto_hide_delay_ms
            self.fade_time_left = 0
            self.setOpacity(1.0)
            self.update_position()
            self.show()

        self.update()

    def on_die(self) -> None:
        self.current_hp = 0.0
        self.hide()
        self.update()

    def on_revive(self) -> None:
        if self.entity is None:
            return
        max_hp: float = float(self.entity.mod_manager.max_health if self.entity.mod_manager else 100)
        self.current_hp = max_hp
        self.ghost_hp = max_hp
        self.apply_settings()
        self.update()

    def tick(self, dt: int) -> None:
        if self.entity is None: return
        settings = SettingsManager.get().settings
        needs_redraw: bool = False

        # Flash timer
        if self.flash_time_left > 0:
            self.flash_time_left -= dt
            needs_redraw = True

        # Ghost bar smooth depletion
        if self.ghost_delay_left > 0:
            self.ghost_delay_left -= dt
        if self.ghost_delay_left <= 0 and self.ghost_hp > self.current_hp:
            max_hp = max(1, self.entity.mod_manager.max_health if self.entity.mod_manager else 100)
            diff = self.ghost_hp - self.current_hp
            drain_rate = max(max_hp * 0.7, diff * 5.0)
            self.ghost_hp = max(self.current_hp, self.ghost_hp - drain_rate * (dt / 1000.0))
            needs_redraw = True

        # Shake timer
        if self.shake_time_left > 0:
            self.shake_time_left -= dt
            needs_redraw = True

        # Visibility handling
        if self.is_hovered and not self.entity.is_dead:
            if not self.isVisible():
                self.update_position()
                self.show()
                needs_redraw = True
            if self.opacity() < 1.0:
                self.setOpacity(1.0)
                needs_redraw = True
            self.fade_time_left = 0
        elif settings.health_bar_mode == HealthBarMode.ALWAYS:
            if self.entity.is_dead:
                if self.isVisible():
                    self.hide()
            else:
                if not self.isVisible():
                    self.update_position()
                    self.show()
                    self.setOpacity(1.0)
                    needs_redraw = True
        else:
            # ON_DAMAGE and HIDDEN modes
            if self.visibility_timer > 0:
                self.visibility_timer -= dt
                if self.visibility_timer <= 0:
                    self.fade_time_left = 400
            elif self.fade_time_left > 0:
                self.fade_time_left -= dt
                opacity: float = max(0.0, self.fade_time_left / 400.0)
                self.setOpacity(opacity)
                if self.fade_time_left <= 0:
                    self.hide()
                needs_redraw = True
            else:
                if self.isVisible():
                    self.hide()

        if self.isVisible():
            self.update_position()
        if needs_redraw:
            self.update()

    def _sync_scene(self) -> None:
        if self.entity is None:
            return
        target_scene: Optional[QGraphicsScene] = self.entity.scene()
        if target_scene is None and self.entity.world is not None:
            target_scene = self.entity.world.scene
        if target_scene is not None and self.scene() is not target_scene:
            if self.scene() is not None:
                self.scene().removeItem(self)
            target_scene.addItem(self)

    def update_position(self) -> None:
        if self.entity is None: return
        self._sync_scene()
        entity_w: float = self.entity.boundingRect().width()
        name_text: str = (
            self.entity.instance_name or self.entity.display_name or "Entity"
        )
        cache_key: tuple[str, float] = (name_text, entity_w)
        if cache_key != self._cached_name_key:
            _, font_met = self._get_name_font_and_metrics()
            name_text_w: float = float(font_met.horizontalAdvance(name_text))
            self._cached_card_w = max(
                64.0, min(entity_w * 0.9, 130.0), min(name_text_w + 14.0, 150.0)
            )
            self._cached_name_key = cache_key

        card_w: float = self._cached_card_w
        self.card_w = card_w
        self.card_h = 27.0
        self.bar_w = card_w
        self.bar_h = 27.0

        target_x: float = self.entity.x() + (entity_w - card_w) / 2.0
        target_y: float = self.entity.y() - self.card_h - 4.0
        if abs(self.x() - target_x) > 0.01 or abs(self.y() - target_y) > 0.01:
            self.setPos(target_x, target_y)

    def boundingRect(self) -> QRectF:
        pad: float = 14.0
        return QRectF(-pad, -pad / 2.0, self.card_w + pad * 2.0, self.card_h + pad)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        /,
        widget: Optional[QWidget] = None,
    ) -> None:
        if not self.isVisible() or self.opacity() <= 0.01 or self.entity is None:
            return

        settings = SettingsManager.get().settings

        # Proportional shake offset
        shake_x: float = 0.0
        if self.shake_time_left > 0 and settings.enable_health_shake:
            progress: float = 1.0 - (self.shake_time_left / max(1, self.shake_duration))
            damping: float = (1.0 - progress) ** 1.3
            shake_x = math.sin(progress * 35.0) * self.shake_amplitude * damping

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if shake_x != 0.0:
            painter.translate(shake_x, 0.0)

        w: float = self.card_w
        total_h: float = self.card_h
        radius: float = 4.0

        # Background container for HUD card
        card_rect = QRectF(0, 0, w, total_h)
        painter.setPen(QPen(QColor(40, 40, 40, 230), 1.2))
        painter.setBrush(QBrush(QColor(18, 18, 18, 225)))
        painter.drawRoundedRect(card_rect, radius, radius)

        #? Instance Name Text (Top row)
        name_text: str = (
            self.entity.instance_name or self.entity.display_name or "Entity"
        )
        name_font, name_fm = self._get_name_font_and_metrics()
        painter.setFont(name_font)
        elided_name: str = name_fm.elidedText(
            name_text, Qt.TextElideMode.ElideRight, int(w - 6)
        )
        name_rect = QRectF(0, 2.0, w, 12.0)

        # Drop shadow + crisp white text
        painter.setPen(QPen(QColor(0, 0, 0, 220)))
        painter.drawText(
            name_rect.translated(0.8, 0.8),
            Qt.AlignmentFlag.AlignCenter, elided_name
        )
        painter.setPen(QPen(QColor(245, 245, 245, 255)))
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, elided_name)

        #? Health Bar Slot (Bottom row)
        bar_x: float = 3.0
        bar_y: float = 15.0
        bar_w: float = max(0.0, w - 6.0)
        bar_h: float = 9.0
        bar_rect = QRectF(bar_x, bar_y, bar_w, bar_h)

        # Inner bar trough
        painter.setPen(QPen(QColor(35, 35, 35, 240), 1.0))
        painter.setBrush(QBrush(QColor(10, 10, 10, 220)))
        painter.drawRoundedRect(bar_rect, 2.5, 2.5)

        inner_pad: float = 1.0
        inner_w: float = max(0.0, bar_w - (inner_pad * 2.0))
        inner_h: float = max(0.0, bar_h - (inner_pad * 2.0))
        max_hp: int = max(1, self.entity.mod_manager.max_health if self.entity.mod_manager else 100)

        # Ghost Depletion Bar (shows subtracted chunk flashing and smoothly draining)
        ghost_ratio: float = max(0.0, min(1.0, self.ghost_hp / max_hp))
        if ghost_ratio > 0:
            ghost_w = inner_w * ghost_ratio
            ghost_rect = QRectF(bar_x + inner_pad, bar_y + inner_pad, ghost_w, inner_h)
            if self.flash_time_left > 0:
                ghost_color = QColor(255, 245, 220, 240)
            else:
                ghost_color = QColor(220, 50, 47, 230)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(ghost_color))
            painter.drawRoundedRect(ghost_rect, 2.0, 2.0)

        # Current Health Bar (immediate fill)
        cur_ratio: float = max(0.0, min(1.0, self.current_hp / max_hp))
        if cur_ratio > 0:
            cur_w = inner_w * cur_ratio
            cur_rect = QRectF(bar_x + inner_pad, bar_y + inner_pad, cur_w, inner_h)
            if cur_ratio > 0.5:
                hp_color = QColor(46, 204, 113)  # Healthy emerald
            elif cur_ratio > 0.25:
                hp_color = QColor(243, 156, 18)  # Warning amber
            else:
                hp_color = QColor(231, 76, 60)   # Critical red
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(hp_color))
            painter.drawRoundedRect(cur_rect, 2.0, 2.0)

        # Numerical Health Text (current / max)
        if settings.show_health_numbers:
            text: str = f"{int(self.current_hp)}/{max_hp}"
            painter.setFont(self._get_hp_font())

            text_rect = bar_rect
            # Drop shadow
            painter.setPen(QPen(QColor(0, 0, 0, 220)))
            painter.drawText(
                text_rect.translated(0.8, 0.8), Qt.AlignmentFlag.AlignCenter, text
            )
            painter.setPen(QPen(QColor(255, 255, 255, 255)))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, text)

        painter.restore()


