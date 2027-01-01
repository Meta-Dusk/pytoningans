from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..tokens import ThemePalette


def get_button_styles(p: ThemePalette) -> str:
    """Returns QPushButton and variant (Danger, TitleBar, RowBtn) styles."""
    return f"""
QPushButton {{
    background-color: {p.btn_bg};
    border: 1px solid {p.btn_border};
    border-radius: 6px;
    padding: 6px 16px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {p.btn_hover_bg};
    border: 1px solid {p.btn_hover_border};
}}

QPushButton:pressed {{
    background-color: {p.btn_pressed_bg};
}}

QPushButton:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#RowBtn {{
    padding: 3px 10px;
    font-size: 12px;
}}

QPushButton#DangerBtn {{
    background-color: {p.danger_btn_bg};
    border: 1px solid {p.danger_btn_border};
    color: {p.danger_btn_text};
    font-weight: 500;
}}

QPushButton#DangerBtn:hover {{
    background-color: {p.danger_btn_hover_bg};
    border: 1px solid {p.danger_btn_hover_border};
    color: #ffffff;
}}

QPushButton#DangerBtn:pressed {{
    background-color: {p.danger_btn_pressed_bg};
}}

QPushButton#DangerBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#PrimaryBtn {{
    background-color: {p.primary_btn_bg};
    border: 1px solid {p.primary_btn_border};
    color: {p.primary_btn_text};
    font-weight: bold;
    border-radius: 4px;
    padding: 5px 12px;
    font-size: 12px;
}}


QPushButton#PrimaryBtn:hover {{
    background-color: {p.primary_btn_hover_bg};
    border: 1px solid {p.primary_btn_hover_border};
}}

QPushButton#PrimaryBtn:pressed {{
    background-color: {p.primary_btn_pressed_bg};
}}

QPushButton#PrimaryBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#SuccessBtn {{
    background-color: {p.success_btn_bg};
    border: 1px solid {p.success_btn_border};
    color: {p.success_btn_text};
    font-weight: bold;
    border-radius: 4px;
    padding: 5px 12px;
    font-size: 12px;
}}

QPushButton#SuccessBtn:hover {{
    background-color: {p.success_btn_hover_bg};
    border: 1px solid {p.success_btn_hover_border};
}}

QPushButton#SuccessBtn:pressed {{
    background-color: {p.success_btn_pressed_bg};
}}

QPushButton#SuccessBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#InfoBtn {{
    background-color: {p.info_btn_bg};
    border: 1px solid {p.info_btn_border};
    color: {p.info_btn_text};
    font-weight: bold;
    border-radius: 4px;
    padding: 5px 12px;
    font-size: 12px;
}}

QPushButton#InfoBtn:hover {{
    background-color: {p.info_btn_hover_bg};
    border: 1px solid {p.info_btn_hover_border};
}}

QPushButton#InfoBtn:pressed {{
    background-color: {p.info_btn_pressed_bg};
}}

QPushButton#InfoBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#SecondaryBtn {{
    background-color: {p.secondary_btn_bg};
    border: 1px solid {p.secondary_btn_border};
    color: {p.secondary_btn_text};
    font-weight: bold;
    border-radius: 4px;
    padding: 5px 12px;
    font-size: 12px;
}}


QPushButton#SecondaryBtn:hover {{
    background-color: {p.secondary_btn_hover_bg};
    border: 1px solid {p.secondary_btn_hover_border};
}}

QPushButton#SecondaryBtn:pressed {{
    background-color: {p.secondary_btn_pressed_bg};
}}

QPushButton#SecondaryBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#LinkBtn {{
    background: transparent;
    border: none;
    color: {p.link_btn_text};
    font-size: 11px;
    text-decoration: underline;
    padding: 4px;
}}

QPushButton#LinkBtn:hover {{
    color: {p.link_btn_hover_text};
}}

QPushButton#LinkBtn:disabled {{
    color: {p.btn_disabled_text};
    text-decoration: none;
}}


QPushButton#TitleBarBtn {{ 
    background: transparent; 
    border: none; 
    color: {p.titlebar_btn_color}; 
    border-radius: 0px; 
    padding: 0px; 
    font-size: 14px; 
    font-family: 'Pixel Code', monospace;
}}

QPushButton#TitleBarBtn:hover {{ 
    background-color: {p.btn_hover_bg};
    color: {p.titlebar_btn_hover_color}; 
}}

QPushButton#TitleBarBtn:pressed {{
    background-color: {p.btn_pressed_bg};
    color: {p.titlebar_btn_hover_color};
}}

QPushButton#TitleBarBtn:disabled {{
    color: {p.btn_disabled_text};
}}

QPushButton#TitleBarCloseBtn {{ 
    background: transparent; 
    border: none; 
    color: {p.titlebar_btn_color}; 
    border-radius: 0px; 
    padding: 0px; 
    font-size: 14px; 
    font-family: 'Pixel Code', monospace;
}}

QPushButton#TitleBarCloseBtn:hover {{ 
    background-color: #e81123; 
    color: white; 
}}

QPushButton#TitleBarCloseBtn:pressed {{
    background-color: #c50f1f;
    color: white;
}}

QPushButton#TitleBarCloseBtn:disabled {{
    color: {p.btn_disabled_text};
}}

QPushButton#AuthBtnDev {{
    background-color: {p.dev_bg};
    color: {p.dev_accent};
    border: 1px solid {p.dev_accent};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#AuthBtnDev:hover {{
    background-color: {p.dev_hover_bg};
}}

QPushButton#AuthBtnDev:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#AuthBtnUser {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#AuthBtnUser:hover {{
    border-color: {p.accent};
}}

QPushButton#AuthBtnUser:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#AuthBtnProfile {{
    background-color: {p.secondary_btn_bg};
    color: {p.secondary_btn_text};
    border: 1px solid {p.secondary_btn_border};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#AuthBtnProfile:hover {{
    background-color: {p.secondary_btn_hover_bg};
}}

QPushButton#AuthBtnProfile:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#CompactSecondaryBtn {{
    background-color: {p.secondary_btn_bg};
    color: {p.secondary_btn_text};
    border: 1px solid {p.secondary_btn_border};
    border-radius: 4px;
    padding: 3px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QPushButton#CompactSecondaryBtn:hover {{
    background-color: {p.secondary_btn_hover_bg};
}}

QPushButton#CompactSecondaryBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#CloudPillOnline {{
    background-color: {p.badge_success_bg};
    color: {p.badge_success_text};
    border: 1px solid {p.badge_success_border};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#CloudPillOnline:hover {{
    border-color: {p.accent};
}}

QPushButton#CloudPillOnline:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#CloudPillOffline {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#CloudPillOffline:hover {{
    border-color: {p.accent};
}}

QPushButton#CloudPillOffline:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#ToolbarIconBtn {{
    background-color: {p.secondary_btn_bg};
    color: {p.secondary_btn_text};
    border: 1px solid {p.secondary_btn_border};
    border-radius: 4px;
    padding: 4px;
}}

QPushButton#ToolbarIconBtn:hover {{
    background-color: {p.secondary_btn_hover_bg};
    border-color: {p.secondary_btn_hover_border};
}}

QPushButton#ToolbarIconBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#CardIconBtn {{
    background-color: {p.btn_bg};
    color: {p.text_base};
    border: 1px solid {p.btn_border};
    border-radius: 5px;
    padding: 4px;
}}

QPushButton#CardIconBtn:hover {{
    background-color: {p.btn_hover_bg};
    border-color: {p.btn_hover_border};
}}

QPushButton#CardIconBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#CardDangerIconBtn {{
    background-color: {p.danger_btn_bg};
    color: {p.danger_btn_text};
    border: 1px solid {p.danger_btn_border};
    border-radius: 5px;
    padding: 4px;
}}

QPushButton#CardDangerIconBtn:hover {{
    background-color: {p.danger_btn_hover_bg};
    border-color: {p.danger_btn_hover_border};
    color: white;
}}

QPushButton#CardDangerIconBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#BakeBtn {{
    background-color: #aa0000;
    border: 1px solid #880000;
    color: white;
    font-weight: bold;
}}

QPushButton#BakeBtn:hover {{
    background-color: #cc0000;
}}

QPushButton#BakeBtn:disabled {{
    background-color: {p.btn_disabled_bg};
    border: 1px solid {p.btn_disabled_border};
    color: {p.btn_disabled_text};
}}

QPushButton#MagicPropagateBtn {{
    color: #a855f7;
    font-weight: bold;
    font-family: {p.font_family};
}}

QPushButton#MagicPropagateBtn:disabled {{
    color: {p.btn_disabled_text};
}}

QPushButton#HintIconBtn {{
    background-color: rgba(148, 163, 184, 0.14);
    border: 1px solid {p.input_border};
    border-radius: 10px;
    padding: 0px;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}}

QPushButton#HintIconBtn:hover {{
    background-color: {p.badge_info_bg};
    border: 1px solid {p.accent};
}}

QPushButton#HintIconBtn:pressed {{
    background-color: {p.btn_pressed_bg};
    border: 1px solid {p.accent};
}}

QPushButton#HintIconBtn:focus {{
    border: 1px solid {p.accent};
}}

QPushButton#HintPopupCloseBtn {{
    background: transparent;
    border: none;
    border-radius: 4px;
    padding: 2px;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}}

QPushButton#HintPopupCloseBtn:hover {{
    background-color: {p.btn_hover_bg};
}}

QPushButton#HintPopupCloseBtn:pressed {{
    background-color: {p.btn_pressed_bg};
}}

QPushButton#KeybindBtn {{
    background-color: {p.input_bg};
    color: {p.text_base};
    border: 1px solid {p.input_border};
    border-bottom: 2px solid {p.input_border};
    border-radius: 5px;
    padding: 4px 10px;
    min-width: 112px;
    font-family: {p.font_family};
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#KeybindBtn:hover {{
    border: 1px solid {p.accent};
    border-bottom: 2px solid {p.accent};
    background-color: {p.btn_hover_bg};
}}

QPushButton#KeybindBtnModified {{
    background-color: {p.input_bg};
    color: {p.accent};
    border: 1px solid {p.accent};
    border-bottom: 2px solid {p.accent};
    border-radius: 5px;
    padding: 4px 10px;
    min-width: 112px;
    font-family: {p.font_family};
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#KeybindBtnModified:hover {{
    background-color: {p.badge_info_bg};
}}

QPushButton#KeybindBtnRecording {{
    background-color: {p.primary_btn_bg};
    color: {p.primary_btn_text};
    border: 1px solid {p.accent};
    border-bottom: 2px solid {p.accent};
    border-radius: 5px;
    padding: 4px 10px;
    min-width: 112px;
    font-family: {p.font_family};
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#KeybindBtnConflict {{
    background-color: {p.badge_danger_bg};
    color: {p.badge_danger_text};
    border: 1px solid {p.badge_danger_border};
    border-bottom: 2px solid {p.danger_icon};
    border-radius: 5px;
    padding: 4px 10px;
    min-width: 112px;
    font-family: {p.font_family};
    font-size: 11px;
    font-weight: bold;
}}

QPushButton#KeybindBtnConflict:hover {{
    border: 1px solid {p.danger_icon};
}}
"""

