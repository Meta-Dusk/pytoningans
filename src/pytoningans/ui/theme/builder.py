from __future__ import annotations

from .components import (
    get_base_styles,
    get_button_styles,
    get_context_menu_styles,
    get_menu_styles,
    get_overlay_styles,
    get_table_styles,
    get_container_styles,
)
from .tokens import ThemePalette


def _get_focus_styles(palette: ThemePalette) -> str:
    """Crisp keyboard focus rings replacing Qt's faint dotted outline."""
    accent: str = palette.accent
    return f"""
        QPushButton, QToolButton, QCheckBox, QRadioButton,
        QComboBox, QLineEdit, QTextEdit, QPlainTextEdit,
        QSpinBox, QDoubleSpinBox, QTabBar::tab {{
            outline: none;
        }}
        QPushButton:focus, QToolButton:focus,
        QComboBox:focus, QLineEdit:focus, QTextEdit:focus,
        QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
            border: 2px solid {accent};
        }}
        QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
            border: 2px solid {accent};
        }}
        QCheckBox:focus, QRadioButton:focus {{
            color: {accent};
        }}
        QTabBar::tab:focus {{
            border-bottom: 2px solid {accent};
        }}
        QLabel#ThumbPreviewBox {{
            background-color: {palette.input_bg};
            border: 1px solid {palette.input_border};
            border-radius: 6px;
            color: {palette.helper_text};
        }}
        QPushButton#TitleBarMenuBtn {{
            background-color: transparent;
            color: {palette.titlebar_text};
            border: 1px solid {palette.titlebar_border};
            border-radius: 4px;
            padding: 2px 9px;
            font-size: 12px;
        }}
        QPushButton#TitleBarMenuBtn:hover {{
            background-color: {palette.btn_hover_bg};
        }}
        QPushButton#TitleBarMenuBtn:focus {{
            border: 1px solid {palette.accent};
        }}
    """


def build_theme(palette: ThemePalette) -> str:
    """Builds a complete QSS stylesheet string for the specified theme palette."""
    return "\n".join([
        get_base_styles(palette),
        get_button_styles(palette),
        get_table_styles(palette),
        get_menu_styles(palette),
        get_overlay_styles(palette),
        get_context_menu_styles(palette),
        get_container_styles(palette),
        _get_focus_styles(palette),
    ])


