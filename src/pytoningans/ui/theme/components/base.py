from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..tokens import ThemePalette


def get_base_styles(p: ThemePalette) -> str:
    """Returns base QWidget, inputs, checkboxes, and label styles."""
    return f"""
QWidget {{
    background-color: {p.bg_base};
    color: {p.text_base};
    font-family: {p.font_family};
    font-size: {p.font_size};
}}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background-color: {p.input_bg};
    border: 1px solid {p.input_border};
    border-radius: 4px;
    padding: 4px 8px;
    min-height: 20px;
}}

QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{
    border: 1px solid {p.accent};
}}

QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{
    border: 1px solid {p.accent};
}}

QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QLineEdit#ReadOnlyInput {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.helper_text};
}}

QLineEdit#ReadOnlyInput:hover, QLineEdit#ReadOnlyInput:focus {{
    border: 1px solid {p.btn_disabled_border};
}}

QLabel#LiveFrameReadout {{
    background-color: {p.input_bg};
    border: 1px solid {p.input_border};
    border-radius: 4px;
    padding: 4px 8px;
    color: {p.text_base};
    min-height: 20px;
}}

QTextBrowser#HelpDocBrowser {{
    background-color: {p.table_bg};
    color: {p.text_base};
    border: 1px solid {p.table_border};
    border-radius: 6px;
    padding: 10px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.menu_bg};
    color: {p.menu_item_text};
    border: 1px solid {p.input_border};
    border-radius: 4px;
    selection-background-color: {p.menu_item_selected_bg};
    selection-color: {p.menu_item_selected_text};
    padding: 4px;
    outline: none;
}}

QComboBox QAbstractItemView::item {{
    min-height: 24px;
    padding: 4px 8px;
    border-radius: 3px;
}}

QComboBox QAbstractItemView::item:selected {{
    background-color: {p.menu_item_selected_bg};
    color: {p.menu_item_selected_text};
}}

QCheckBox {{
    color: {p.checkbox_text};
    spacing: 8px;
    font-size: 13px;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {p.checkbox_indicator_border};
    border-radius: 4px;
    background-color: {p.checkbox_indicator_bg};
}}

QCheckBox::indicator:hover {{
    border: 1px solid {p.accent};
}}

QCheckBox::indicator:checked {{
    background-color: {p.checkbox_checked_bg};
    border: 1px solid {p.checkbox_checked_bg};
}}

QCheckBox:disabled {{
    color: {p.btn_disabled_text};
}}

QCheckBox::indicator:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
}}

QLabel {{
    color: {p.text_base};
    background: transparent;
    border: none;
}}

IconLabel {{
    background: transparent;
    border: none;
}}

QScrollArea#TransparentScrollArea {{
    background: transparent;
    border: none;
}}

QWidget#TransparentScrollContent {{
    background: transparent;
}}

QLabel#HelperText {{
    color: {p.helper_text};
    font-style: italic;
}}

QLabel#BannerText {{
    font-weight: bold; 
    color: {p.banner_text}; 
    background-color: {p.banner_bg}; 
    padding: 5px;
}}

QLabel#PreviewTitle {{
    font-weight: bold; 
    color: {p.preview_title};
}}

QLabel#SectionHeader {{
    font-weight: bold;
    color: {p.section_header};
    font-size: 14px;
}}

QLabel#StatAliveLabel {{
    color: {p.stat_alive};
    font-weight: bold;
    font-size: 13px;
}}

QLabel#StatDeadLabel {{
    color: {p.stat_dead};
    font-weight: bold;
    font-size: 13px;
}}

QLabel#StatStructLabel {{
    color: {p.stat_struct};
    font-weight: bold;
    font-size: 13px;
}}

QScrollBar:vertical {{
    background: {p.scrollbar_track};
    width: 10px;
    margin: 0px;
    border-radius: 5px;
}}

QScrollBar::handle:vertical {{
    background: {p.scrollbar_handle};
    min-height: 28px;
    border-radius: 5px;
    margin: 2px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p.scrollbar_handle_hover};
}}

QScrollBar::handle:vertical:pressed {{
    background: {p.scrollbar_handle_pressed};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    border: none;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: {p.scrollbar_track};
    height: 10px;
    margin: 0px;
    border-radius: 5px;
}}

QScrollBar::handle:horizontal {{
    background: {p.scrollbar_handle};
    min-width: 28px;
    border-radius: 5px;
    margin: 2px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {p.scrollbar_handle_hover};
}}

QScrollBar::handle:horizontal:pressed {{
    background: {p.scrollbar_handle_pressed};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    border: none;
    width: 0px;
}}
"""

