"""First-launch Welcome & Interactive Tour launcher dialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...utils import get_main_icon
from ..theme import (
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    format_ui_rich_text,
    get_active_palette,
    get_themed_pixmap,
    resolve_shortcut_pills,
)
from ..title_bar import CustomTitleBar
from .models import TourId
from .tours import list_all_tours

if TYPE_CHECKING:
    from PySide6.QtGui import QScreen


class TutorialWelcomeDialog(QDialog):
    """Friendly first-launch welcome prompt offering guided tours of all app windows."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to PyToNingans")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self._start_requested: bool = False
        self._selected_tour_id: TourId = TourId.CONTROL_PANEL
        self._setup_ui()
        self._center_window()

    @property
    def start_requested(self) -> bool:
        return self._start_requested

    @property
    def selected_tour_id(self) -> TourId:
        return self._selected_tour_id

    def _setup_ui(self) -> None:
        self.setMinimumWidth(480)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self,
            "Welcome to PyToNingans",
            show_version=True,
            can_minimize=False,
            can_maximize=False,
        )
        root.addWidget(self.title_bar)

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Header intro row
        hero_row = QHBoxLayout()
        hero_row.setSpacing(10)
        icon_lbl = QLabel(content)
        icon_lbl.setFixedSize(28, 28)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(
            get_themed_pixmap(
                UiIcon.COMPASS, size=24, color=get_active_palette().accent
            )
        )
        hero_row.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

        intro_col = QVBoxLayout()
        intro_col.setSpacing(4)
        heading = QLabel("Take a quick guided tour?", content)
        heading.setObjectName("SectionHeader")
        intro_col.addWidget(heading)

        desc = QLabel(
            "PyToNingans is an offline-first desktop entity sandbox with custom mods, "
            "physics, dialogue triggers, and built-in visual editors. "
            "Pick a window below to walk through its controls step-by-step.",
            content,
        )
        desc.setObjectName("HelperText")
        desc.setWordWrap(True)
        intro_col.addWidget(desc)
        hero_row.addLayout(intro_col, 1)
        layout.addLayout(hero_row)

        # Feature pills
        highlights = PillGroupWidget(content, h_spacing=6, v_spacing=4)
        highlights.set_pills([
            ("Control Panel", PillTone.INFO),
            ("Mod Manager", PillTone.PACK),
            ("Mod Editor", PillTone.ENTITY),
            ("Sprite Editor", PillTone.STRUCTURE),
            ("Tips", PillTone.SUCCESS),
            *resolve_shortcut_pills(["{key:global.context_hint}"]),
        ])
        layout.addWidget(highlights)

        # Helpful tip banner
        tip_banner = QFrame(content)
        tip_banner.setObjectName("BannerStrip")
        tip_layout = QHBoxLayout(tip_banner)
        tip_layout.setContentsMargins(10, 8, 10, 8)
        tip_layout.setSpacing(8)

        bulb_lbl = QLabel(tip_banner)
        bulb_lbl.setFixedSize(16, 16)
        bulb_lbl.setPixmap(
            get_themed_pixmap(
                UiIcon.LIGHTBULB,
                size=15,
                color=get_active_palette().info_icon,
            )
        )
        tip_layout.addWidget(bulb_lbl, 0, Qt.AlignmentFlag.AlignTop)

        tip_text = QLabel(
            format_ui_rich_text(
                "Click any {ui:?} button beside headers for interactive tip popups, "
                "or press {key:global.context_hint} anywhere to inspect the hovered "
                "control or open {ui:Help & Docs}."
            ),
            tip_banner,
        )
        tip_text.setObjectName("HelperText")
        tip_text.setTextFormat(Qt.TextFormat.RichText)
        tip_text.setWordWrap(True)
        tip_layout.addWidget(tip_text, 1)
        layout.addWidget(tip_banner)

        # Tour selector
        tour_row = QHBoxLayout()
        tour_row.setSpacing(8)
        tour_lbl = QLabel("Choose a Guided Tour:", content)
        tour_row.addWidget(tour_lbl)

        self.tour_combo = QComboBox(content)
        for tour in list_all_tours():
            label: str = (
                f"{tour.title} (Recommended)"
                if tour.tour_id == TourId.CONTROL_PANEL
                else tour.title
            )
            self.tour_combo.addItem(label, userData=tour.tour_id.value)
        tour_row.addWidget(self.tour_combo, 1)
        layout.addLayout(tour_row)

        re_run_note = QLabel(
            format_ui_rich_text(
                "Replay any tour later from {menu:Control Panel > Menu > Interactive Tutorials}, {ui:Settings}, {ui:Help & Docs}, or the compass button on window title bars."
            ),
            content,
        )
        re_run_note.setObjectName("MutedHintLabel")
        re_run_note.setTextFormat(Qt.TextFormat.RichText)
        re_run_note.setWordWrap(True)
        layout.addWidget(re_run_note)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.skip_btn = QPushButton("Skip for Now", content)
        self.skip_btn.setObjectName("RowBtn")
        self.skip_btn.clicked.connect(self.reject)
        footer.addWidget(self.skip_btn)

        footer.addStretch()

        self.start_btn = QPushButton("Start Guided Tour", content)
        self.start_btn.setObjectName("PrimaryBtn")
        apply_button_icon(
            self.start_btn,
            UiIcon.COMPASS,
            size=13,
            color_token="primary_btn_text",
        )
        self.start_btn.clicked.connect(self._on_start_clicked)
        footer.addWidget(self.start_btn)
        layout.addLayout(footer)

        root.addWidget(content)
        self.adjustSize()

    def _on_start_clicked(self) -> None:
        raw_id: object = self.tour_combo.currentData()
        if isinstance(raw_id, str):
            try:
                self._selected_tour_id = TourId(raw_id)
            except ValueError:
                self._selected_tour_id = TourId.CONTROL_PANEL
        self._start_requested = True
        self.accept()

    def _center_window(self) -> None:
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom: QRect = self.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        self.move(geom.topLeft())
