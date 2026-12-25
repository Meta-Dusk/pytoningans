"""Custom AI script and lifecycle animation panel for living entities."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QPushButton,
    QSpacerItem,
    QVBoxLayout,
)

from pytoningans.core.constants import DeathAnimation

from ...components import CollapsibleSection
from ..base_panel import BaseBehaviorPanel

if TYPE_CHECKING:
    from ...controller import ModEditorController


class BehaviorScriptPanel(BaseBehaviorPanel):
    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(
            controller,
            override=True,
            boilerplate_script=(
                "from typing import TYPE_CHECKING\n"
                "from api import BaseEntityBehavior\n"
                "if TYPE_CHECKING:\n"
                "    from api import IEntity\n\n"
                "class Behavior(BaseEntityBehavior):\n"
                "    def on_spawn(self, entity: IEntity) -> None:\n"
                "        pass\n\n"
                "    def on_update(self, entity: IEntity, dt: int) -> None:\n"
                "        pass\n\n"
                "    def on_decision_tick(self, entity: IEntity) -> bool:\n"
                "        # Return True to override default engine movement/AI\n"
                "        return False\n"
            ),
        )
        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.section = CollapsibleSection("Behavior AI Options")
        form = QFormLayout()

        self.add_btn = QPushButton("Create Custom AI")
        self.edit_btn = QPushButton("Open in VS Code")
        self.delete_btn = QPushButton("Delete Script")

        self.death_anim_combo = QComboBox()
        self.death_anim_combo.addItem("Sprite Sheet (Default)", DeathAnimation.SPRITE)
        self.death_anim_combo.addItem("Rotate Left 90°", DeathAnimation.ROTATE_LEFT)
        self.death_anim_combo.addItem("Rotate Right 90°", DeathAnimation.ROTATE_RIGHT)
        self.death_anim_combo.addItem(
            "Rotate 90° or -90°", DeathAnimation.ROTATE_LEFT_OR_RIGHT
        )

        self.fade_in_check = QCheckBox("Fade In on Spawn")
        self.auto_close_check = QCheckBox("Fade Out and Close on Death")

        form.addWidget(self.add_btn)
        form.addWidget(self.edit_btn)
        form.addWidget(self.delete_btn)
        form.addItem(QSpacerItem(0, 16))
        form.addRow("Death Animation:", self.death_anim_combo)
        form.addRow(self.fade_in_check)
        form.addRow(self.auto_close_check)

        self.section.content_layout.addLayout(form)
        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.add_btn.clicked.connect(self._create_script)
        self.edit_btn.clicked.connect(self._open_script)
        self.delete_btn.clicked.connect(self._delete_script)
        self.death_anim_combo.currentIndexChanged.connect(self._on_death_anim_changed)
        self.fade_in_check.stateChanged.connect(self._on_fade_in_changed)
        self.auto_close_check.stateChanged.connect(self._on_auto_close_changed)

    def load_data(self) -> None:
        exists: bool = self._get_script_path().exists()
        self.add_btn.setEnabled(not exists)
        self.edit_btn.setEnabled(exists)
        self.delete_btn.setEnabled(exists)

        idx: int = self.death_anim_combo.findData(self.controller.manager.death_animation)
        if idx >= 0:
            self.death_anim_combo.setCurrentIndex(idx)

        self.fade_in_check.setChecked(self.controller.manager.fade_in_on_spawn)
        self.auto_close_check.setChecked(self.controller.manager.auto_close_on_death)

    def _on_death_anim_changed(self) -> None:
        self.controller.manager.death_animation = self.death_anim_combo.currentData()

    def _on_fade_in_changed(self, state: int) -> None:
        self.controller.manager.fade_in_on_spawn = bool(state)

    def _on_auto_close_changed(self, state: int) -> None:
        self.controller.manager.auto_close_on_death = bool(state)
