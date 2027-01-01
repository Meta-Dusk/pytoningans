from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..tokens import ThemePalette


def get_overlay_styles(p: ThemePalette) -> str:
    """Returns TitleBar, ToolTip, and SpeechBubble styles."""
    return f"""
QLabel#ToolTipText {{
    color: {p.tooltip_text};
    font-size: 12px;
}}

QWidget#ToolTipLabel {{
    background-color: {p.tooltip_bg};
    border: 1px solid {p.tooltip_border};
    border-radius: 6px;
}}

QToolTip {{
    background-color: {p.tooltip_bg};
    color: {p.tooltip_text};
    border: 1px solid {p.tooltip_border};
    border-radius: 6px;
    padding: 6px 8px;
    font-family: {p.font_family};
    font-size: 12px;
}}

QWidget#CustomTitleBar {{
    background-color: {p.titlebar_bg};
    border: 1px solid {p.titlebar_border};
}}

QLabel#TitleBarText {{
    color: {p.titlebar_text};
    font-weight: bold; 
}}

QLabel#TitleBarVersion {{
    color: {p.titlebar_version};
    font-size: 11px;
    font-weight: normal;
    padding-left: 2px;
}}

#SpeechBubbleLabel {{
    background-color: {p.speech_bubble_bg};
    color: {p.speech_bubble_text};
    border: 2px solid {p.speech_bubble_border};
    border-radius: 8px;
    padding: 8px;
    font-family: 'Pixel Code', monospace;
    font-size: 14px;
}}

QFrame#HintPopupCard {{
    background-color: {p.menu_bg};
    border: 1px solid {p.accent};
    border-radius: 8px;
}}

QLabel#HintPopupTitle {{
    color: {p.text_base};
    font-weight: bold;
    font-size: 13px;
}}

QLabel#HintPopupBody {{
    color: {p.text_base};
    font-size: 12px;
}}

QLabel#HintPopupBullet {{
    color: {p.helper_text};
    font-size: 11px;
}}

QWidget#HintPopupTips {{
    background: transparent;
    border: none;
}}

QFrame#HintPopupDivider {{
    background-color: {p.input_border};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

QFrame#TutorialCard {{
    background-color: {p.menu_bg};
    border: 2px solid {p.accent};
    border-radius: 10px;
}}

QLabel#TutorialTourName {{
    color: {p.helper_text};
    font-size: 11px;
    font-weight: bold;
}}

QLabel#TutorialStepTitle {{
    color: {p.text_base};
    font-size: 14px;
    font-weight: bold;
}}

QLabel#TutorialStepBody {{
    color: {p.text_base};
    font-size: 12px;
}}

QProgressBar#TutorialProgressBar {{
    border: none;
    border-radius: 2px;
    background-color: {p.input_bg};
    max-height: 4px;
    min-height: 4px;
    text-align: center;
}}

QProgressBar#TutorialProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: 2px;
}}
"""

