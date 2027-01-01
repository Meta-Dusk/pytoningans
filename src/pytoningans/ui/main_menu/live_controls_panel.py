from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...core.audio import AudioManager
from ...core.settings import SettingsManager
from ..hints import HintSpec, create_section_header_with_hint
from ..theme import UiIcon, apply_button_icon

if TYPE_CHECKING:
    from pytoningans.core.entity_manager import EntityManager


class LiveControlsPanel(QWidget):
    """
    Panel displaying active world statistics and providing entity/structure life-cycle controls.
    """

    def __init__(self, manager: EntityManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.manager: EntityManager = manager
        self._setup_ui()

    def _create_separator(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine); sep.setObjectName("MenuSeparator")
        return sep

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)

        # Section Header
        live_label = QLabel("Live Controls:")
        live_label.setObjectName("SectionHeader")
        layout.addWidget(live_label)

        # Row 1: Alive Entities
        alive_frame = QFrame()
        alive_frame.setObjectName("ActionRow")
        alive_layout = QHBoxLayout(alive_frame)
        alive_layout.setContentsMargins(10, 5, 10, 5); alive_layout.setSpacing(6)

        self.alive_count_label = QLabel("Alive: 0")
        self.alive_count_label.setObjectName("StatAliveLabel")
        alive_layout.addWidget(self.alive_count_label)
        alive_layout.addStretch()

        self.kill_alive_btn = QPushButton("Kill All")
        self.kill_alive_btn.setObjectName("RowBtn")
        self.kill_alive_btn.setToolTip("Trigger death animation for alive entities")
        self.kill_alive_btn.clicked.connect(self._on_kill_alive_clicked)
        alive_layout.addWidget(self.kill_alive_btn)

        self.close_alive_btn = QPushButton("Close All")
        self.close_alive_btn.setObjectName("RowBtn")
        self.close_alive_btn.setToolTip("Close all alive entities immediately")
        self.close_alive_btn.clicked.connect(self._on_close_alive_clicked)
        alive_layout.addWidget(self.close_alive_btn)

        layout.addWidget(alive_frame)

        # Row 2: Dead Entities
        dead_frame = QFrame()
        dead_frame.setObjectName("ActionRow")
        dead_layout = QHBoxLayout(dead_frame)
        dead_layout.setContentsMargins(10, 5, 10, 5); dead_layout.setSpacing(6)

        self.dead_count_label = QLabel("Dead: 0")
        self.dead_count_label.setObjectName("StatDeadLabel")
        dead_layout.addWidget(self.dead_count_label)
        dead_layout.addStretch()

        self.revive_dead_btn = QPushButton("Revive All")
        self.revive_dead_btn.setObjectName("RowBtn")
        self.revive_dead_btn.setToolTip("Revive all dead entities back to life")
        self.revive_dead_btn.clicked.connect(self._on_revive_dead_clicked)
        dead_layout.addWidget(self.revive_dead_btn)

        self.close_dead_btn = QPushButton("Close All")
        self.close_dead_btn.setObjectName("RowBtn")
        self.close_dead_btn.setToolTip("Remove all dead entities from the screen")
        self.close_dead_btn.clicked.connect(self._on_close_dead_clicked)
        dead_layout.addWidget(self.close_dead_btn)

        layout.addWidget(dead_frame)

        # Row 3: Structures
        struct_frame = QFrame()
        struct_frame.setObjectName("ActionRow")
        struct_layout = QHBoxLayout(struct_frame)
        struct_layout.setContentsMargins(10, 5, 10, 5); struct_layout.setSpacing(6)

        self.struct_count_label = QLabel("Structures: 0")
        self.struct_count_label.setObjectName("StatStructLabel")
        struct_layout.addWidget(self.struct_count_label)
        struct_layout.addStretch()

        self.close_struct_btn = QPushButton("Close All")
        self.close_struct_btn.setObjectName("RowBtn")
        self.close_struct_btn.setToolTip("Close all active structures")
        self.close_struct_btn.clicked.connect(self._on_close_structures_clicked)
        struct_layout.addWidget(self.close_struct_btn)

        layout.addWidget(struct_frame)

        # Row 4: Items
        item_frame = QFrame()
        item_frame.setObjectName("ActionRow")
        item_layout = QHBoxLayout(item_frame)
        item_layout.setContentsMargins(10, 5, 10, 5); item_layout.setSpacing(6)

        self.item_count_label = QLabel("Items: 0")
        self.item_count_label.setObjectName("StatItemLabel")
        item_layout.addWidget(self.item_count_label)
        item_layout.addStretch()

        self.close_item_btn = QPushButton("Close All")
        self.close_item_btn.setObjectName("RowBtn")
        self.close_item_btn.setToolTip("Close all active items")
        self.close_item_btn.clicked.connect(self._on_close_items_clicked)
        item_layout.addWidget(self.close_item_btn)

        layout.addWidget(item_frame)

        layout.addWidget(self._create_separator())

        # Time Control Section
        layout.addWidget(
            create_section_header_with_hint(
                "Time Control:",
                HintSpec(
                    title="Simulation Time Control",
                    summary=(
                        "Pause, single-step, or adjust the global simulation speed "
                        "multiplier for all active entities and particles."
                    ),
                    tips=(
                        "Use Step while paused to inspect hitboxes or frame animations.",
                        "Lower speeds (0.25x - 0.5x) are great for testing physics.",
                    ),
                    category="Controls",
                    help_topic="builtin:controls",
                ),
            )
        )

        time_frame = QFrame()
        time_frame.setObjectName("ActionRow")
        time_layout = QHBoxLayout(time_frame)
        time_layout.setContentsMargins(10, 5, 10, 5)
        time_layout.setSpacing(6)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setObjectName("RowBtn")
        self.pause_btn.setToolTip("Pause or resume simulation ticks")
        apply_button_icon(self.pause_btn, UiIcon.PAUSE, size=12)
        self.pause_btn.clicked.connect(self._on_toggle_pause)
        time_layout.addWidget(self.pause_btn)

        self.step_btn = QPushButton("Step")
        self.step_btn.setObjectName("RowBtn")
        self.step_btn.setToolTip("Advance one simulation frame while paused")
        self.step_btn.clicked.connect(lambda: self.manager.step_once(16))
        time_layout.addWidget(self.step_btn)

        time_layout.addStretch()

        self.speed_combo = QComboBox()
        self._speed_presets: tuple[float, ...] = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0)
        for val in self._speed_presets:
            self.speed_combo.addItem(f"{val:g}x", val)
        self.speed_combo.setCurrentIndex(self._speed_presets.index(1.0))
        self.speed_combo.setToolTip("Simulation speed multiplier")
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        time_layout.addWidget(self.speed_combo)

        layout.addWidget(time_frame)

        layout.addWidget(self._create_separator())

        # Audio Controls Section
        layout.addWidget(
            create_section_header_with_hint(
                "Audio Controls:",
                HintSpec(
                    title="Live Audio Controls",
                    summary=(
                        "Quickly mute all application audio or immediately cut off "
                        "every active sound effect, music loop, and preview."
                    ),
                    tips=(
                        "Right-click the speaker icon on the top status strip for quick audio actions.",
                        "Tune mixer volumes and max voices in {menu:Settings > Audio}.",
                    ),
                    shortcuts=("{key:global.toggle_mute}",),
                    category="Audio",
                    help_topic="builtin:physics_limits",
                ),
            )
        )

        audio_frame = QFrame()
        audio_frame.setObjectName("ActionRow")
        audio_layout = QHBoxLayout(audio_frame)
        audio_layout.setContentsMargins(10, 5, 10, 5)
        audio_layout.setSpacing(6)

        self.audio_mute_btn = QPushButton("Mute")
        self.audio_mute_btn.setObjectName("RowBtn")
        self.audio_mute_btn.setToolTip("Mute or unmute all application audio")
        self.audio_mute_btn.setProperty("_pyto_silent_click", True)
        self.audio_mute_btn.clicked.connect(self._on_toggle_mute)
        audio_layout.addWidget(self.audio_mute_btn)

        self.stop_audio_btn = QPushButton("Stop All Sounds")
        self.stop_audio_btn.setObjectName("RowBtn")
        self.stop_audio_btn.setToolTip(
            "Immediately stop all active sound effects, music loops, and previews"
        )
        apply_button_icon(self.stop_audio_btn, UiIcon.STOP, size=10)
        self.stop_audio_btn.clicked.connect(AudioManager.get().stop_all)
        audio_layout.addWidget(self.stop_audio_btn)
        audio_layout.addStretch()

        layout.addWidget(audio_frame)

        layout.addWidget(self._create_separator())

        # Global Actions Section
        global_label = QLabel("Global Actions:")
        global_label.setObjectName("SectionHeader")
        layout.addWidget(global_label)

        global_layout = QHBoxLayout()
        global_layout.setSpacing(8)

        self.clear_all_entities_btn = QPushButton("Clear All Entities")
        self.clear_all_entities_btn.setToolTip(
            "Clear all living entities (alive and dead)"
        )
        self.clear_all_entities_btn.clicked.connect(
            self._on_clear_all_entities_clicked
        )

        self.clear_all_objects_btn = QPushButton("Clear All Objects")
        self.clear_all_objects_btn.setToolTip(
            "Clear all items and structures across all screens"
        )
        self.clear_all_objects_btn.clicked.connect(
            self._on_clear_all_objects_clicked
        )

        global_layout.addWidget(self.clear_all_entities_btn, stretch=1)
        global_layout.addWidget(self.clear_all_objects_btn, stretch=1)
        layout.addLayout(global_layout)

        self.clear_all_btn = QPushButton("Clear All")
        self.clear_all_btn.setToolTip(
            "Clear all entities, items, and structures across all screens"
        )
        self.clear_all_btn.clicked.connect(self._on_clear_all_clicked)
        layout.addWidget(self.clear_all_btn)

        self.update_stats()

    def update_stats(self) -> None:
        """Refreshes live entity counts and updates button enabled states."""
        total_entities: int = len(self.manager.active_entities)
        dead_entities: int = sum(1 for p in self.manager.active_entities if p.is_dead)
        alive_entities: int = total_entities - dead_entities
        total_structs: int = len(self.manager.active_structures)
        total_items: int = len(self.manager.active_items)

        self.alive_count_label.setText(f"Alive: {alive_entities}")
        self.dead_count_label.setText(f"Dead: {dead_entities}")
        self.struct_count_label.setText(f"Structures: {total_structs}")
        self.item_count_label.setText(f"Items: {total_items}")

        self.kill_alive_btn.setEnabled(alive_entities > 0)
        self.close_alive_btn.setEnabled(alive_entities > 0)

        self.revive_dead_btn.setEnabled(dead_entities > 0)
        self.close_dead_btn.setEnabled(dead_entities > 0)

        self.close_struct_btn.setEnabled(total_structs > 0)
        self.close_item_btn.setEnabled(total_items > 0)

        total_objects: int = total_structs + total_items
        self.clear_all_entities_btn.setEnabled(total_entities > 0)
        self.clear_all_objects_btn.setEnabled(total_objects > 0)
        self.clear_all_btn.setEnabled(total_entities > 0 or total_objects > 0)

        is_paused: bool = self.manager.is_paused
        self.pause_btn.setText("Resume" if is_paused else "Pause")
        apply_button_icon(
            self.pause_btn,
            UiIcon.PLAY if is_paused else UiIcon.PAUSE,
            size=12,
        )
        self.step_btn.setEnabled(is_paused)

        current_scale: float = self.manager.time_scale
        best_idx: int = min(
            range(len(self._speed_presets)),
            key=lambda i: abs(self._speed_presets[i] - current_scale),
        )
        if self.speed_combo.currentIndex() != best_idx:
            self.speed_combo.blockSignals(True)
            self.speed_combo.setCurrentIndex(best_idx)
            self.speed_combo.blockSignals(False)

        cfg = SettingsManager.get().settings
        audio_enabled: bool = bool(cfg.enable_audio)
        audio_muted: bool = bool(cfg.audio_muted)
        self.audio_mute_btn.setEnabled(audio_enabled)
        self.stop_audio_btn.setEnabled(audio_enabled)
        self.audio_mute_btn.setText("Unmute" if audio_muted else "Mute")
        apply_button_icon(
            self.audio_mute_btn,
            UiIcon.VOLUME_OFF if (
                audio_muted or not audio_enabled
            ) else UiIcon.VOLUME_ON,
            size=12,
        )

    def _on_toggle_mute(self) -> None:
        sm = SettingsManager.get()
        sm.update_settings(audio_muted=not sm.settings.audio_muted)
        self.update_stats()

    def _on_toggle_pause(self) -> None:
        self.manager.toggle_pause()
        self.update_stats()

    def _on_speed_changed(self, index: int) -> None:
        if 0 <= index < len(self._speed_presets):
            self.manager.set_time_scale(self._speed_presets[index])

    def _on_kill_alive_clicked(self) -> None:
        """Triggers the death state/animation for all currently alive entities."""
        for entity in list(self.manager.active_entities):
            if not entity.is_dead:
                entity.die()

    def _on_close_alive_clicked(self) -> None:
        """Immediately destroys all currently alive entities."""
        for entity in list(self.manager.active_entities):
            if not entity.is_dead:
                entity.destroy()

    def _on_revive_dead_clicked(self) -> None:
        """Revives all dead entities."""
        for entity in list(self.manager.active_entities):
            if entity.is_dead:
                entity.revive()

    def _on_close_dead_clicked(self) -> None:
        """Immediately destroys all dead entities."""
        for entity in list(self.manager.active_entities):
            if entity.is_dead:
                entity.destroy()

    def _on_close_structures_clicked(self) -> None:
        """Destroys all active structures."""
        for struct in list(self.manager.active_structures):
            struct.destroy()

    def _on_close_items_clicked(self) -> None:
        """Destroys all active items."""
        for item in list(self.manager.active_items):
            item.destroy()

    def _on_clear_all_entities_clicked(self) -> None:
        """Destroys all living entities regardless of alive/dead state."""
        for entity in list(self.manager.active_entities):
            entity.destroy()

    def _on_clear_all_objects_clicked(self) -> None:
        """Destroys all items and structures across all worlds."""
        for struct in list(self.manager.active_structures):
            struct.destroy()
        for item in list(self.manager.active_items):
            item.destroy()

    def _on_clear_all_clicked(self) -> None:
        """Destroys all entities, structures, and items across all worlds."""
        for entity in list(self.manager.active_entities):
            entity.destroy()
        for struct in list(self.manager.active_structures):
            struct.destroy()
        for item in list(self.manager.active_items):
            item.destroy()

