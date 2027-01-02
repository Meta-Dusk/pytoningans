"""Container, Tab, Card, and Badge theme style generators."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..tokens import ThemePalette


def get_container_styles(p: ThemePalette) -> str:
    """Returns QSS styles for tabs, cards, status badges, and notification banners."""
    return f"""
/* --- Tab Widget and Bar --- */
QTabWidget::pane {{
    border: 1px solid {p.tab_pane_border};
    border-radius: 6px;
    background-color: {p.tab_pane_bg};
    padding: 10px;
}}

QScrollArea#SettingsTabScroll,
QWidget#SettingsTabViewport,
QWidget#SettingsTabContent {{
    background-color: {p.tab_pane_bg};
    border: none;
}}

QTabBar::tab {{
    background: {p.tab_bg};
    border: 1px solid {p.tab_border};
    color: {p.tab_text};
    padding: 8px 16px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
}}

QTabBar::tab:selected {{
    background: {p.tab_selected_bg};
    color: {p.tab_selected_text};
    font-weight: bold;
    border-bottom: 2px solid {p.accent};
}}

QTabBar::tab:hover {{
    background: {p.tab_hover_bg};
}}


/* --- Vertical Resize Handle & Splitter --- */
VerticalResizeHandle, QFrame#VerticalResizeHandle {{
    background-color: {p.tab_bg};
    border: 1px solid {p.card_border};
    border-top: none;
    border-bottom-left-radius: 4px;
    border-bottom-right-radius: 4px;
}}

VerticalResizeHandle:hover, QFrame#VerticalResizeHandle:hover {{
    background-color: {p.tab_hover_bg};
    border-color: {p.accent};
}}

QSplitter::handle:horizontal {{
    background-color: {p.tab_border};
    width: 6px;
    margin: 0px 2px;
    border-radius: 3px;
}}

QSplitter::handle:horizontal:hover {{
    background-color: {p.accent};
}}

/* --- Card Containers --- */
ModCardWidget, QFrame#CardWidget, QFrame#ModCardWidget {{
    background-color: {p.card_bg};
    border: 1px solid {p.card_border};
    border-radius: 8px;
    padding: 4px;
}}

ModCardWidget:hover, QFrame#CardWidget:hover, QFrame#ModCardWidget:hover {{
    border: 1px solid {p.card_hover_border};
    background-color: {p.card_hover_bg};
}}

/* --- Badges and Status Pills --- */
QLabel#BadgeWarning, QFrame#BadgeWarning {{
    background-color: {p.badge_warning_bg};
    color: {p.badge_warning_text};
    border: 1px solid {p.badge_warning_border};
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 6px;
}}
QFrame#BadgeWarning QLabel {{
    color: {p.badge_warning_text};
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeSuccess, QFrame#BadgeSuccess {{
    background-color: {p.badge_success_bg};
    color: {p.badge_success_text};
    border: 1px solid {p.badge_success_border};
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 6px;
}}
QFrame#BadgeSuccess QLabel {{
    color: {p.badge_success_text};
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeInfo, QFrame#BadgeInfo {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 6px;
}}
QFrame#BadgeInfo QLabel {{
    color: {p.badge_info_text};
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeDanger, QFrame#BadgeDanger {{
    background-color: {p.badge_danger_bg};
    color: {p.badge_danger_text};
    border: 1px solid {p.badge_danger_border};
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 6px;
}}
QFrame#BadgeDanger QLabel {{
    color: {p.badge_danger_text};
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgePack, QFrame#BadgePack {{
    background-color: {p.badge_pack_bg};
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgePack QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeUiPack, QFrame#BadgeUiPack {{
    background-color: #0284c7;
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgeUiPack QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeLibrary, QFrame#BadgeLibrary {{
    background-color: #7c3aed;
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgeLibrary QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeExtension, QFrame#BadgeExtension {{
    background-color: #059669;
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgeExtension QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeStructure, QFrame#BadgeStructure {{
    background-color: {p.badge_structure_bg};
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgeStructure QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeItem, QFrame#BadgeItem {{
    background-color: {p.badge_item_bg};
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgeItem QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeEntity, QFrame#BadgeEntity {{
    background-color: {p.badge_entity_bg};
    color: white;
    font-weight: bold;
    font-size: 11px;
    border-radius: 4px;
    padding: 2px 5px;
}}
QFrame#BadgeEntity QLabel {{
    color: white;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#StatusBadgeOnline, QFrame#StatusBadgeOnline {{
    color: {p.badge_success_text};
    font-weight: bold;
    font-size: 11px;
    background-color: {p.badge_success_bg};
    border-radius: 4px;
    padding: 4px 8px;
}}
QFrame#StatusBadgeOnline QLabel {{
    color: {p.badge_success_text};
    font-weight: bold;
    font-size: 11px;
}}

QLabel#StatusBadgeOffline, QFrame#StatusBadgeOffline {{
    color: {p.badge_info_text};
    font-weight: bold;
    font-size: 11px;
    background-color: {p.badge_info_bg};
    border-radius: 4px;
    padding: 4px 8px;
}}
QFrame#StatusBadgeOffline QLabel {{
    color: {p.badge_info_text};
    font-weight: bold;
    font-size: 11px;
}}

QLabel#BadgeLocal, QFrame#BadgeLocal {{
    background-color: {p.dev_bg};
    color: {p.dev_accent};
    border: 1px solid {p.dev_accent};
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10px;
    font-weight: bold;
}}
QFrame#BadgeLocal QLabel {{
    color: {p.dev_accent};
    font-size: 10px;
    font-weight: bold;
}}

/* --- Banners and Verification Frames --- */
QLabel#UserBanner {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    border-radius: 4px;
    padding: 6px 10px;
    font-size: 11px;
}}

QLabel#ModeBanner {{
    background-color: {p.input_bg};
    color: {p.helper_text};
    border-radius: 4px;
    padding: 4px 8px;
    font-size: 11px;
}}

QLabel#ModeBannerActive {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    border-radius: 4px;
    padding: 4px 8px;
    font-weight: bold;
    font-size: 11px;
}}

QFrame#SecurityClean {{
    background-color: {p.badge_success_bg};
    border: 1px solid {p.badge_success_border};
    border-radius: 4px;
}}

QFrame#SecurityClean QLabel#StatusTitle {{
    color: {p.badge_success_text};
    background: transparent;
    border: none;
}}

QFrame#SecurityWarning {{
    background-color: {p.badge_warning_bg};
    border: 1px solid {p.badge_warning_border};
    border-radius: 4px;
}}

QFrame#SecurityWarning QLabel#StatusTitle {{
    color: {p.badge_warning_text};
    background: transparent;
    border: none;
}}

QFrame#SecurityDangerous {{
    background-color: {p.badge_danger_bg};
    border: 1px solid {p.badge_danger_border};
    border-radius: 4px;
}}

QFrame#SecurityDangerous QLabel#StatusTitle {{
    color: {p.badge_danger_text};
    background: transparent;
    border: none;
}}

QFrame#SecurityInfo {{
    background-color: {p.card_bg};
    border: 1px solid {p.accent};
    border-radius: 4px;
}}

QFrame#SecurityInfo QLabel#StatusTitle {{
    color: {p.text_base};
    background: transparent;
    border: none;
}}

/* --- Progress Bar / Loading Indicator --- */
QProgressBar#IndeterminateBar {{
    border: none;
    border-radius: 2px;
    background-color: {p.input_bg};
    max-height: 4px;
    text-align: center;
}}

QProgressBar#IndeterminateBar::chunk {{
    background-color: {p.accent};
    border-radius: 2px;
}}

/* --- Mod Editor Header Pills & Accents --- */
QLabel#ModContextStandalone {{
    font-size: 10px;
    font-weight: bold;
    color: {p.helper_text};
}}

QLabel#ModContextPack {{
    font-size: 10px;
    font-weight: bold;
    color: #c084fc;
}}

QLabel#PillModName {{
    color: {p.text_base};
    background-color: rgba(148, 163, 184, 0.14);
    border: 1px solid rgba(148, 163, 184, 0.35);
    border-radius: 10px;
    padding: 2px 10px;
    font-weight: bold;
    font-size: 12px;
}}

QLabel#PillEntityType {{
    color: {p.badge_info_text};
    background-color: {p.badge_info_bg};
    border: 1px solid {p.badge_info_border};
    border-radius: 10px;
    padding: 2px 9px;
    font-weight: bold;
    font-size: 11px;
}}

QLabel#PillVersion {{
    color: {p.helper_text};
    background-color: rgba(148, 163, 184, 0.10);
    border: 1px solid rgba(148, 163, 184, 0.28);
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-style: italic;
}}

QLabel#PillVersionLegacy {{
    color: {p.badge_warning_text};
    background-color: {p.badge_warning_bg};
    border: 1px solid {p.badge_warning_border};
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: bold;
}}

QLabel#PillUnsaved {{
    color: {p.badge_warning_text};
    background-color: {p.badge_warning_bg};
    border: 1px solid {p.badge_warning_border};
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: bold;
}}

QCheckBox#CropCheck {{
    font-weight: bold;
    color: #ff4444;
}}

QCheckBox#HoldCheck {{
    color: {p.badge_warning_text};
    font-weight: bold;
}}

QCheckBox#AttackFrameCheck {{
    color: {p.badge_danger_text};
    font-weight: bold;
}}

QLabel#StaticIndicator {{
    color: {p.badge_info_text};
    font-weight: bold;
    font-size: 11px;
}}

/* --- Auth Dialog & Inline Status --- */
QFrame#SessionBanner {{
    background-color: {p.card_bg};
    border: 1px solid {p.accent};
    border-radius: 6px;
}}

QLabel#SessionBannerTitle {{
    font-size: 12px;
    font-weight: bold;
    color: {p.text_base};
}}

QLabel#SessionBannerSub {{
    font-size: 11px;
    color: {p.helper_text};
}}

QLabel#InlineErrorLabel {{
    color: {p.badge_danger_text};
    font-size: 11px;
}}

QLabel#MutedHintLabel {{
    color: {p.helper_text};
    font-size: 11px;
}}

/* --- Mod Manager Hub Switch Banner --- */
QFrame#SwitchHintBanner {{
    background-color: {p.badge_info_bg};
    border: 1px solid {p.badge_info_border};
    border-radius: 6px;
}}

QLabel#SwitchHintText {{
    color: {p.badge_info_text};
    font-weight: bold;
    font-size: 12px;
}}

/* --- Mod Card Typography & Tag Chips --- */
QLabel#CardTitle {{
    font-size: 14px;
    font-weight: bold;
    color: {p.text_base};
}}

QLabel#CardMeta {{
    font-size: 11px;
    color: {p.helper_text};
}}

QLabel#CardDesc {{
    font-size: 12px;
    color: {p.text_base};
}}

QLabel#TagChip {{
    background-color: {p.tag_badge_bg};
    color: {p.tag_badge_text};
    border: 1px solid {p.tag_badge_border};
    border-radius: 3px;
    padding: 1px 5px;
    font-size: 10px;
}}

/* --- Custom Mod HUD Overlay --- */
QFrame#CustomHUDFrame {{
    background-color: rgba(20, 20, 28, 215);
    border: 1px solid {p.card_border};
    border-radius: 8px;
}}

/* --- Compact Pill Badges & Banner Strips --- */
QWidget#PillGroupWidget {{
    background: transparent;
    border: none;
}}

QFrame#BannerStrip {{
    background-color: {p.banner_bg};
    border: 1px solid {p.table_border};
    border-radius: 4px;
}}

QLabel#PillTagNeutral {{
    background-color: rgba(148, 163, 184, 0.14);
    color: {p.text_base};
    border: 1px solid rgba(148, 163, 184, 0.35);
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
}}

QLabel#PillTagMuted {{
    background-color: rgba(148, 163, 184, 0.08);
    color: {p.helper_text};
    border: 1px solid rgba(148, 163, 184, 0.28);
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
}}

QLabel#PillTagInfo {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagSuccess {{
    background-color: {p.badge_success_bg};
    color: {p.badge_success_text};
    border: 1px solid {p.badge_success_border};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagWarning {{
    background-color: {p.badge_warning_bg};
    color: {p.badge_warning_text};
    border: 1px solid {p.badge_warning_border};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagDanger {{
    background-color: {p.badge_danger_bg};
    color: {p.badge_danger_text};
    border: 1px solid {p.badge_danger_border};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagEntity {{
    background-color: {p.badge_entity_bg};
    color: white;
    border: none;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagStructure {{
    background-color: {p.badge_structure_bg};
    color: white;
    border: none;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagItem {{
    background-color: {p.badge_item_bg};
    color: white;
    border: none;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagPack {{
    background-color: {p.badge_pack_bg};
    color: white;
    border: none;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagKeycap {{
    background-color: {p.input_bg};
    color: {p.text_base};
    border: 1px solid {p.input_border};
    border-bottom: 2px solid {p.accent};
    border-radius: 4px;
    padding: 1px 6px;
    font-family: {p.font_family};
    font-size: 10px;
    font-weight: bold;
}}

QLabel#PillTagMenu {{
    background-color: {p.badge_info_bg};
    color: {p.badge_info_text};
    border: 1px solid {p.badge_info_border};
    border-radius: 6px;
    padding: 1px 7px;
    font-size: 10px;
    font-weight: bold;
}}
"""

