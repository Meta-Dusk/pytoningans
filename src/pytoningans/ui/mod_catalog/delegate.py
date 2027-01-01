"""Custom QStyledItemDelegate painting Catalogue-style mod and folder cards."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QStyledItemDelegate

from ...core.api.modpack import ModPackType, get_pack_type_display
from ..theme import UiIcon, paint_themed_icon
from .models import (
    COUNT_BADGE_COLOR,
    DISABLED_BADGE_COLOR,
    MISSING_DEP_BADGE_COLOR,
    OUTDATED_BADGE_COLOR,
    PACK_BADGE_COLOR,
    PACK_TYPE_COLORS,
    ROLE_ENTRY,
    ROLE_FOLDER,
    ROLE_KIND,
    TYPE_COLORS,
    VERSION_BADGE_COLOR,
    CatalogFolderInfo,
)
from .previews import load_folder_preview_pixmap, load_mod_preview_pixmap

if TYPE_CHECKING:
    from PySide6.QtCore import QModelIndex, QPersistentModelIndex
    from ...core.mod_manager.discovery import ModEntryInfo


class ModCatalogDelegate(QStyledItemDelegate):
    """Paints compact, Catalogue-inspired visual mod & folder rows without child widgets."""

    _ROW_HEIGHT = 58
    _THUMB_BOX = 42

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
        /,
    ) -> QSize:
        #? Width 0 tells QListWidget to fit items to the viewport width cleanly
        #? (no horizontal scrollbar)
        return QSize(0, self._ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
        /,
    ) -> None:
        kind: str = index.data(ROLE_KIND) or "mod"
        if kind == "folder":
            folder: Optional[CatalogFolderInfo] = index.data(ROLE_FOLDER)
            if folder is not None:
                self._paint_folder(painter, option, folder)
                return
        entry: Optional[ModEntryInfo] = index.data(ROLE_ENTRY)
        if entry is None:
            super().paint(painter, option, index)
            return
        self._paint_mod(painter, option, entry)

    def _draw_row_card(
        self, painter: QPainter, option: QStyleOptionViewItem
    ) -> tuple[QRect, bool, QColor, QColor]:
        rect: QRect = option.rect.adjusted(3, 2, -3, -2)
        is_selected: bool = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered: bool = bool(option.state & QStyle.StateFlag.State_MouseOver)

        palette = option.palette
        is_dark: bool = palette.base().color().lightness() < 128

        if is_selected:
            bg_color = palette.highlight().color()
            border_color = palette.highlight().color().lighter(120)
            title_color = palette.highlightedText().color()
            sub_color = QColor(title_color)
            sub_color.setAlpha(200)
        elif is_hovered:
            bg_color = QColor("#2c2f44") if is_dark else QColor("#eef4fb")
            border_color = QColor("#4a90e2") if is_dark else QColor("#90c2ee")
            title_color = palette.text().color()
            sub_color = QColor("#a6adc8") if is_dark else QColor("#666666")
        else:
            bg_color = QColor("#232533") if is_dark else QColor("#ffffff")
            border_color = QColor("#34374a") if is_dark else QColor("#dcdcdc")
            title_color = palette.text().color()
            sub_color = QColor("#9ca3af") if is_dark else QColor("#666666")

        painter.setPen(QPen(border_color, 1))
        painter.setBrush(QBrush(bg_color))
        painter.drawRoundedRect(rect, 6, 6)
        return rect, is_dark, title_color, sub_color

    def _paint_mod(
        self, painter: QPainter, option: QStyleOptionViewItem, entry: ModEntryInfo
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect, is_dark, title_color, sub_color = self._draw_row_card(painter, option)

        # Left thumbnail box
        thumb_x: int = rect.left() + 8
        thumb_y: int = rect.top() + (rect.height() - self._THUMB_BOX) // 2
        thumb_rect = QRect(thumb_x, thumb_y, self._THUMB_BOX, self._THUMB_BOX)

        thumb_bg = QColor("#181825") if is_dark else QColor("#f3f4f6")
        thumb_border = QColor("#313244") if is_dark else QColor("#d1d5db")
        painter.setPen(QPen(thumb_border, 1))
        painter.setBrush(QBrush(thumb_bg))
        painter.drawRoundedRect(thumb_rect, 5, 5)

        pix: QPixmap = load_mod_preview_pixmap(entry, size=36)
        if not pix.isNull():
            px: int = thumb_rect.left() + (thumb_rect.width() - pix.width()) // 2
            py: int = thumb_rect.top() + (thumb_rect.height() - pix.height()) // 2
            painter.drawPixmap(px, py, pix)
        else:
            painter.setPen(sub_color)
            painter.drawText(thumb_rect, Qt.AlignmentFlag.AlignCenter, "?")

        # Text region
        text_left: int = thumb_rect.right() + 10
        text_right: int = rect.right() - 10
        avail_w: int = max(40, text_right - text_left)

        title_font = QFont(option.font)
        title_font.setBold(True)
        title_font.setPointSize(max(9, title_font.pointSize()))
        painter.setFont(title_font)
        title_fm = QFontMetrics(title_font)

        badge_font = QFont(option.font)
        badge_font.setPointSize(max(7, badge_font.pointSize() - 2))
        badge_font.setBold(True)
        badge_fm = QFontMetrics(badge_font)

        type_label: str = entry.entity_type.capitalize()
        type_w: int = badge_fm.horizontalAdvance(type_label) + 12

        if entry.is_outdated and entry.app_version:
            ver_label: str = f"v{entry.app_version}"
        elif entry.app_version:
            ver_label = f"v{entry.app_version}"
        else:
            ver_label = f"cfg v{entry.config_version}"
        ver_icon_pad: int = 14 if entry.is_outdated else 0
        ver_w: int = badge_fm.horizontalAdvance(ver_label) + 12 + ver_icon_pad

        pack_label: str = entry.pack_name or ""
        pack_w: int = (badge_fm.horizontalAdvance(pack_label) + 12) if pack_label else 0

        if entry.disabled_by_dependency:
            dis_label: str = "Missing Dep"
            dis_color: QColor = MISSING_DEP_BADGE_COLOR
        elif entry.is_disabled:
            dis_label = "Disabled"
            dis_color = DISABLED_BADGE_COLOR
        else:
            dis_label = ""
            dis_color = DISABLED_BADGE_COLOR
        dis_w: int = (badge_fm.horizontalAdvance(dis_label) + 12) if dis_label else 0

        pills_total_w: int = (
            type_w + ver_w + 6 +
            (pack_w + 6 if pack_label else 0) +
            (dis_w + 6 if dis_label else 0) + 8
        )
        name_max_w: int = max(60, avail_w - pills_total_w)
        elided_name: str = title_fm.elidedText(
            entry.display_name, Qt.TextElideMode.ElideRight, name_max_w
        )

        top_y: int = rect.top() + 7
        top_h: int = 20
        if entry.is_disabled:
            painter.setOpacity(0.6)
        painter.setPen(title_color)
        painter.drawText(
            QRect(text_left, top_y, name_max_w, top_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_name,
        )
        if entry.is_disabled:
            painter.setOpacity(1.0)

        # Draw right-aligned pills (Disabled, Pack, Type, Version)
        pill_x: int = text_right
        pill_h: int = 18
        pill_y: int = top_y + (top_h - pill_h) // 2
        painter.setFont(badge_font)

        if dis_label:
            pill_x -= dis_w
            dis_rect = QRect(pill_x, pill_y, dis_w, pill_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(dis_color))
            painter.drawRoundedRect(dis_rect, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(dis_rect, Qt.AlignmentFlag.AlignCenter, dis_label)
            pill_x -= 6

        if pack_label:
            pill_x -= pack_w
            pack_rect = QRect(pill_x, pill_y, pack_w, pill_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(PACK_BADGE_COLOR))
            painter.drawRoundedRect(pack_rect, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(pack_rect, Qt.AlignmentFlag.AlignCenter, pack_label)
            pill_x -= 6

        pill_x -= type_w
        type_rect = QRect(pill_x, pill_y, type_w, pill_h)
        type_color: QColor = TYPE_COLORS.get(entry.entity_type, QColor("#4b5563"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(type_color))
        painter.drawRoundedRect(type_rect, 4, 4)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(type_rect, Qt.AlignmentFlag.AlignCenter, type_label)

        pill_x -= 6 + ver_w
        ver_rect = QRect(pill_x, pill_y, ver_w, pill_h)
        ver_color: QColor = OUTDATED_BADGE_COLOR if entry.is_outdated else VERSION_BADGE_COLOR
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(ver_color))
        painter.drawRoundedRect(ver_rect, 4, 4)
        painter.setPen(QColor("#ffffff"))
        if entry.is_outdated:
            warn_rect = QRect(ver_rect.left() + 4, ver_rect.top(), 12, ver_rect.height())
            paint_themed_icon(painter, warn_rect, UiIcon.WARNING, size=10, color="#ffffff")
            text_rect = QRect(
                ver_rect.left() + 14, ver_rect.top(), ver_rect.width() - 16, ver_rect.height()
            )
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, ver_label)
        else:
            painter.drawText(ver_rect, Qt.AlignmentFlag.AlignCenter, ver_label)

        # Bottom row: mod_id only (tags are displayed in the right-side preview)
        sub_font = QFont(option.font)
        sub_font.setPointSize(max(8, sub_font.pointSize() - 1))
        painter.setFont(sub_font)
        sub_fm = QFontMetrics(sub_font)
        elided_sub: str = sub_fm.elidedText(
            entry.mod_id, Qt.TextElideMode.ElideRight, avail_w
        )
        painter.setPen(sub_color)
        painter.drawText(
            QRect(text_left, rect.top() + 30, avail_w, 18),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_sub,
        )

        painter.restore()

    def _paint_folder(
        self, painter: QPainter, option: QStyleOptionViewItem, folder: CatalogFolderInfo
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect, is_dark, title_color, sub_color = self._draw_row_card(painter, option)

        thumb_x: int = rect.left() + 8
        thumb_y: int = rect.top() + (rect.height() - self._THUMB_BOX) // 2
        thumb_rect = QRect(thumb_x, thumb_y, self._THUMB_BOX, self._THUMB_BOX)

        thumb_bg = QColor("#182232") if is_dark else QColor("#e8f4f8")
        thumb_border = PACK_BADGE_COLOR if not folder.is_standalone else (
            QColor("#45475a") if is_dark else QColor("#cbd5e1")
        )
        painter.setPen(QPen(thumb_border, 1.5))
        painter.setBrush(QBrush(thumb_bg))
        painter.drawRoundedRect(thumb_rect, 6, 6)

        folder_icon = UiIcon.FOLDER if folder.is_standalone else UiIcon.PACK
        pix: QPixmap = load_folder_preview_pixmap(folder, size=34)
        if not pix.isNull():
            px: int = thumb_rect.left() + (thumb_rect.width() - pix.width()) // 2
            py: int = thumb_rect.top() + (thumb_rect.height() - pix.height()) // 2
            painter.drawPixmap(px, py, pix)
        else:
            paint_themed_icon(
                painter, thumb_rect, folder_icon, size=22, color=title_color.name()
            )

        text_left: int = thumb_rect.right() + 10
        text_right: int = rect.right() - 10
        avail_w: int = max(40, text_right - text_left)

        title_font = QFont(option.font)
        title_font.setBold(True)
        title_font.setPointSize(max(9, title_font.pointSize()))
        painter.setFont(title_font)
        title_fm = QFontMetrics(title_font)

        badge_font = QFont(option.font)
        badge_font.setPointSize(max(7, badge_font.pointSize() - 2))
        badge_font.setBold(True)
        badge_fm = QFontMetrics(badge_font)

        show_count: bool = (
            folder.is_standalone
            or folder.pack_type == ModPackType.CONTENT
            or len(folder.entries) > 0
        )
        count_label: str = (
            f"{len(folder.entries)} {'mod' if len(folder.entries) == 1 else 'mods'}"
        )
        count_w: int = (
            badge_fm.horizontalAdvance(count_label) + 12
        ) if show_count else 0

        pack_type_label: str = (
            get_pack_type_display(folder.pack_type)
            if not folder.is_standalone
            else ""
        )
        pack_type_w: int = (
            badge_fm.horizontalAdvance(pack_type_label) + 12
            if pack_type_label
            else 0
        )

        if not folder.is_standalone:
            if folder.app_version:
                app_ver_label: str = f"App v{folder.app_version}"
            else:
                app_ver_label = "Legacy"
        else:
            app_ver_label = ""
        app_ver_icon_pad: int = 14 if (app_ver_label and folder.is_outdated) else 0
        app_ver_w: int = (
            badge_fm.horizontalAdvance(app_ver_label) + 12 + app_ver_icon_pad
            if app_ver_label
            else 0
        )

        ver_label: str = f"v{folder.version}" if folder.version else ""
        ver_w: int = (badge_fm.horizontalAdvance(ver_label) + 12) if ver_label else 0

        if folder.disabled_by_dependency:
            dis_label: str = "Missing Dep"
            dis_color: QColor = MISSING_DEP_BADGE_COLOR
        elif folder.is_disabled:
            dis_label = "Disabled"
            dis_color = DISABLED_BADGE_COLOR
        else:
            dis_label = ""
            dis_color = DISABLED_BADGE_COLOR
        dis_w: int = (badge_fm.horizontalAdvance(dis_label) + 12) if dis_label else 0

        pills_total_w: int = (
            (count_w + 6 if show_count else 0)
            + (pack_type_w + 6 if pack_type_label else 0)
            + (app_ver_w + 6 if app_ver_label else 0)
            + (ver_w + 6 if ver_label else 0)
            + (dis_w + 6 if dis_label else 0)
            + 8
        )
        folder_icon_gap: int = 18
        name_max_w: int = max(48, avail_w - pills_total_w - folder_icon_gap)
        elided_name: str = title_fm.elidedText(
            folder.name, Qt.TextElideMode.ElideRight, name_max_w
        )

        top_y: int = rect.top() + 7
        top_h: int = 20
        if folder.is_disabled:
            painter.setOpacity(0.6)
        paint_themed_icon(
            painter,
            QRect(text_left, top_y, 14, top_h),
            folder_icon,
            size=14,
            color=title_color.name(),
        )
        painter.setPen(title_color)
        painter.drawText(
            QRect(text_left + folder_icon_gap, top_y, name_max_w, top_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_name,
        )
        if folder.is_disabled:
            painter.setOpacity(1.0)

        pill_x: int = text_right
        pill_h: int = 18
        pill_y: int = top_y + (top_h - pill_h) // 2
        painter.setFont(badge_font)

        if dis_label:
            pill_x -= dis_w
            dis_rect = QRect(pill_x, pill_y, dis_w, pill_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(dis_color))
            painter.drawRoundedRect(dis_rect, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(dis_rect, Qt.AlignmentFlag.AlignCenter, dis_label)
            pill_x -= 6

        if show_count:
            pill_x -= count_w
            count_rect = QRect(pill_x, pill_y, count_w, pill_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(COUNT_BADGE_COLOR))
            painter.drawRoundedRect(count_rect, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(count_rect, Qt.AlignmentFlag.AlignCenter, count_label)
            pill_x -= 6

        if pack_type_label:
            pill_x -= pack_type_w
            pt_rect = QRect(pill_x, pill_y, pack_type_w, pill_h)
            pt_color: QColor = PACK_TYPE_COLORS.get(folder.pack_type, PACK_BADGE_COLOR)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(pt_color))
            painter.drawRoundedRect(pt_rect, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(pt_rect, Qt.AlignmentFlag.AlignCenter, pack_type_label)
            pill_x -= 6

        if app_ver_label:
            pill_x -= app_ver_w
            app_ver_rect = QRect(pill_x, pill_y, app_ver_w, pill_h)
            app_ver_color: QColor = (
                OUTDATED_BADGE_COLOR if folder.is_outdated else VERSION_BADGE_COLOR
            )
            painter.setBrush(QBrush(app_ver_color))
            painter.drawRoundedRect(app_ver_rect, 4, 4)
            if folder.is_outdated:
                warn_rect = QRect(
                    app_ver_rect.left() + 4, app_ver_rect.top(), 12, app_ver_rect.height()
                )
                paint_themed_icon(painter, warn_rect, UiIcon.WARNING, size=10, color="#ffffff")
                text_rect = QRect(
                    app_ver_rect.left() + 14,
                    app_ver_rect.top(),
                    app_ver_rect.width() - 16,
                    app_ver_rect.height(),
                )
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, app_ver_label)
            else:
                painter.drawText(app_ver_rect, Qt.AlignmentFlag.AlignCenter, app_ver_label)

        if ver_label:
            pill_x -= 6 + ver_w
            ver_rect = QRect(pill_x, pill_y, ver_w, pill_h)
            painter.setBrush(QBrush(PACK_BADGE_COLOR))
            painter.drawRoundedRect(ver_rect, 4, 4)
            painter.drawText(ver_rect, Qt.AlignmentFlag.AlignCenter, ver_label)

        # Bottom row: pack description (or fallback)
        sub_font = QFont(option.font)
        sub_font.setPointSize(max(8, sub_font.pointSize() - 1))
        painter.setFont(sub_font)
        sub_fm = QFontMetrics(sub_font)
        desc_text: str = (
            folder.description.strip().splitlines()[0]
            if folder.description.strip()
            else (
                "Individual standalone mods"
                if folder.is_standalone else
                "No description"
            )
        )
        elided_desc: str = sub_fm.elidedText(
            desc_text, Qt.TextElideMode.ElideRight, avail_w
        )
        painter.setPen(sub_color)
        painter.drawText(
            QRect(text_left, rect.top() + 30, avail_w, 18),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_desc,
        )

        painter.restore()
