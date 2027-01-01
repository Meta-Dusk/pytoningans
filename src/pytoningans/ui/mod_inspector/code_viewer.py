"""Read-only code viewer with line-number gutter, issue markers, and Ctrl+F find."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QMetaObject, QObject, QRect, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QShortcut,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...core.keybinds import KeybindAction, KeybindManager
from ...core.mod_manager.security import SecuritySeverity
from ...core.settings import SettingsManager
from ..theme import UiIcon, apply_button_icon, get_active_palette
from .highlighters import JsonSyntaxHighlighter, PythonSyntaxHighlighter

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtGui import (
        QPaintEvent,
        QResizeEvent,
        QSyntaxHighlighter,
        QTextBlock,
        QTextDocument
    )
    from ...core.mod_manager.security import SecurityIssue
    from ..theme.tokens import ThemePalette


_LANGUAGE_LABELS: dict[str, str] = {
    ".py": "Python",
    ".json": "JSON",
    ".toml": "TOML",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".ini": "INI",
    ".cfg": "Config",
    ".md": "Markdown",
    ".txt": "Plain Text",
}


class _LineNumberArea(QWidget):
    def __init__(self, editor: _CodeTextEdit) -> None:
        super().__init__(editor)
        self._editor: _CodeTextEdit = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        self._editor.paint_line_numbers(event)


class _CodeTextEdit(QPlainTextEdit):
    """Read-only monospace editor with a synced line-number gutter."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFrameShape(QFrame.Shape.NoFrame)

        mono_font = QFont("Pixel Code", 10)
        mono_font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(mono_font)

        self._issue_severity_by_line: dict[int, SecuritySeverity] = {}
        self._line_area = _LineNumberArea(self)

        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter_area)
        self.cursorPositionChanged.connect(self.refresh_highlights)
        self._update_gutter_width(0)

    def set_issue_lines(self, issues: list[SecurityIssue]) -> None:
        severity_rank: dict[SecuritySeverity, int] = {
            SecuritySeverity.INFO: 1,
            SecuritySeverity.WARNING: 2,
            SecuritySeverity.DANGER: 3,
        }
        mapped: dict[int, SecuritySeverity] = {}
        for issue in issues:
            prev: Optional[SecuritySeverity] = mapped.get(issue.line)
            if prev is None or severity_rank[issue.severity] > severity_rank[prev]:
                mapped[issue.line] = issue.severity
        self._issue_severity_by_line = mapped
        self.refresh_highlights()
        self._line_area.update()

    def line_number_area_width(self) -> int:
        digits: int = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_gutter_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_area.scroll(0, dy)
        else:
            self._line_area.update(
                0, rect.y(), self._line_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width(0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        cr: QRect = self.contentsRect()
        self._line_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def paint_line_numbers(self, event: QPaintEvent) -> None:
        pal: ThemePalette = get_active_palette()
        is_dark: bool = QColor(pal.bg_base).lightness() < 128
        gutter_bg = QColor("#181825" if is_dark else "#f0f2f5")
        num_color = QColor("#6c7086" if is_dark else "#8c8fa1")
        active_color = QColor(pal.text_base)

        painter = QPainter(self._line_area)
        painter.fillRect(event.rect(), gutter_bg)
        painter.setFont(self.font())

        cur_block_num: int = self.textCursor().blockNumber()
        block: QTextBlock = self.firstVisibleBlock()
        block_num: int = block.blockNumber()
        top: int = round(
            self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        )
        bottom: int = top + round(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                line_no: int = block_num + 1
                sev: Optional[SecuritySeverity] = (
                    self._issue_severity_by_line.get(line_no)
                )
                if sev == SecuritySeverity.DANGER:
                    painter.fillRect(
                        0, top, 3, self.fontMetrics().height(), QColor("#ef4444")
                    )
                elif sev == SecuritySeverity.WARNING:
                    painter.fillRect(
                        0, top, 3, self.fontMetrics().height(), QColor("#f59e0b")
                    )
                elif sev == SecuritySeverity.INFO:
                    painter.fillRect(
                        0, top, 3, self.fontMetrics().height(), QColor("#38bdf8")
                    )
                painter.setPen(active_color if block_num == cur_block_num else num_color)
                painter.drawText(
                    0,
                    top,
                    self._line_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    str(line_no),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_num += 1

    def refresh_highlights(self) -> None:
        pal: ThemePalette = get_active_palette()
        is_dark: bool = QColor(pal.bg_base).lightness() < 128
        selections: list[QTextEdit.ExtraSelection] = []

        # Highlight flagged security lines
        for line_no, sev in self._issue_severity_by_line.items():
            block: QTextBlock = self.document().findBlockByLineNumber(max(0, line_no - 1))
            if not block.isValid():
                continue
            sel = QTextEdit.ExtraSelection()
            if sev == SecuritySeverity.DANGER:
                tint = QColor(239, 68, 68, 48 if is_dark else 36)
            elif sev == SecuritySeverity.WARNING:
                tint = QColor(245, 158, 11, 45 if is_dark else 34)
            else:
                tint = QColor(56, 189, 248, 38 if is_dark else 28)
            sel.format.setBackground(tint)
            sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            cursor = QTextCursor(block)
            cursor.clearSelection()
            sel.cursor = cursor
            selections.append(sel)

        # Highlight active line
        cur_sel = QTextEdit.ExtraSelection()
        cur_tint = QColor(255, 255, 255, 16) if is_dark else QColor(0, 0, 0, 12)
        cur_sel.format.setBackground(cur_tint)
        cur_sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        cur_cursor = self.textCursor()
        cur_cursor.clearSelection()
        cur_sel.cursor = cur_cursor
        selections.append(cur_sel)

        self.setExtraSelections(selections)


class CodeViewerWidget(QWidget):
    """VS Code-style read-only source viewer with find bar and issue highlights."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._file_path: Optional[Path] = None
        self._highlighter: Optional[QSyntaxHighlighter] = None
        self._match_cursors: list[QTextCursor] = []
        self._match_index: int = -1
        self._setup_ui()

    @property
    def file_path(self) -> Optional[Path]:
        return self._file_path

    def line_count(self) -> int:
        return max(1, self.editor.blockCount())

    def language_label(self) -> str:
        if self._file_path is None:
            return "Text"
        return _LANGUAGE_LABELS.get(self._file_path.suffix.lower(), "Plain Text")

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Compact inline security notice strip (only visible when file has issues)
        self.issue_strip = QLabel("")
        self.issue_strip.setContentsMargins(10, 4, 10, 4)
        self.issue_strip.setStyleSheet(
            "background-color: rgba(245, 158, 11, 0.16); color: #fbbf24; "
            "font-size: 11px; border-bottom: 1px solid rgba(245, 158, 11, 0.35);"
        )
        self.issue_strip.hide()
        layout.addWidget(self.issue_strip)

        # Collapsible Ctrl+F Find Bar
        self.find_bar = QFrame()
        self.find_bar.setObjectName("ActionRow")
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(8, 4, 8, 4)
        find_layout.setSpacing(6)

        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("Find in file...")
        self.find_input.setClearButtonEnabled(True)
        self.find_input.textChanged.connect(self._recompute_matches)
        self.find_input.returnPressed.connect(lambda: self._step_match(1))
        find_layout.addWidget(self.find_input, stretch=1)

        self.find_count_lbl = QLabel("0 / 0")
        self.find_count_lbl.setObjectName("HelperText")
        find_layout.addWidget(self.find_count_lbl)

        self.find_prev_btn = QPushButton("")
        self.find_prev_btn.setFixedSize(24, 24)
        self.find_prev_btn.setStyleSheet("padding: 0px;")
        apply_button_icon(self.find_prev_btn, UiIcon.ARROW_UP, size=11)
        self.find_prev_btn.setToolTip("Previous match")
        self.find_prev_btn.clicked.connect(lambda: self._step_match(-1))
        find_layout.addWidget(self.find_prev_btn)

        self.find_next_btn = QPushButton("")
        self.find_next_btn.setFixedSize(24, 24)
        self.find_next_btn.setStyleSheet("padding: 0px;")
        apply_button_icon(self.find_next_btn, UiIcon.ARROW_DOWN, size=11)
        self.find_next_btn.setToolTip("Next match")
        self.find_next_btn.clicked.connect(lambda: self._step_match(1))
        find_layout.addWidget(self.find_next_btn)

        self.find_close_btn = QPushButton("")
        self.find_close_btn.setFixedSize(24, 24)
        self.find_close_btn.setStyleSheet("padding: 0px;")
        apply_button_icon(self.find_close_btn, UiIcon.CROSS, size=10)
        self.find_close_btn.setToolTip("Close find bar (Esc)")
        self.find_close_btn.clicked.connect(self.hide_find_bar)
        find_layout.addWidget(self.find_close_btn)

        self.find_bar.hide()
        layout.addWidget(self.find_bar)

        self.editor = _CodeTextEdit(self)
        layout.addWidget(self.editor, stretch=1)

        self._find_shortcut = QShortcut(QKeySequence(), self)
        self._find_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._find_shortcut.activated.connect(self.show_find_bar)
        self._sync_find_shortcut()
        self._keybind_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._sync_find_shortcut)
        )
        self.destroyed.connect(self._disconnect_keybind_settings)

        esc_sc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        esc_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc_sc.activated.connect(self.hide_find_bar)

    def _sync_find_shortcut(self) -> None:
        self._find_shortcut.setKey(
            KeybindManager.get().get_qkeysequence(KeybindAction.INSPECTOR_FIND)
        )

    def _disconnect_keybind_settings(self) -> None:
        conn: Optional[QMetaObject.Connection] = self._keybind_conn
        if conn is not None:
            self._keybind_conn = None
            QObject.disconnect(conn)

    def show_find_bar(self) -> None:
        self.find_bar.show()
        self.find_input.setFocus()
        self.find_input.selectAll()

    def hide_find_bar(self) -> None:
        self.find_bar.hide()
        self.editor.setFocus()

    def set_file(
        self, file_path: Path, content: str, issues: list[SecurityIssue]
    ) -> None:
        self._file_path = file_path
        pal: ThemePalette = get_active_palette()
        is_dark: bool = QColor(pal.bg_base).lightness() < 128

        if self._highlighter is not None:
            self._highlighter.setDocument(None)  # type: ignore[arg-type]
            self._highlighter = None

        suffix: str = file_path.suffix.lower()
        doc: QTextDocument = self.editor.document()
        if suffix == ".py":
            self._highlighter = PythonSyntaxHighlighter(doc, is_dark=is_dark)
        elif suffix == ".json":
            self._highlighter = JsonSyntaxHighlighter(doc, is_dark=is_dark)

        self.editor.setPlainText(content)
        self.editor.set_issue_lines(issues)

        if issues:
            lines_preview: str = ", ".join(str(i.line) for i in issues[:6])
            noun: str = "flag" if len(issues) == 1 else "flags"
            self.issue_strip.setText(
                f"Security audit: {len(issues)} {noun} in this file "
                f"(line {lines_preview})"
            )
            self.issue_strip.show()
        else:
            self.issue_strip.hide()

        self.editor.moveCursor(QTextCursor.MoveOperation.Start)
        if self.find_bar.isVisible():
            self._recompute_matches()

    def goto_line(self, line: int) -> None:
        target: int = max(0, min(self.editor.blockCount() - 1, line - 1))
        block: QTextBlock = self.editor.document().findBlockByLineNumber(target)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.editor.refresh_highlights()
        self.editor.setFocus()

    def _recompute_matches(self) -> None:
        query: str = self.find_input.text()
        self._match_cursors.clear()
        self._match_index = -1
        if not query:
            self.find_count_lbl.setText("0 / 0")
            return
        doc: QTextDocument = self.editor.document()
        cursor = doc.find(query, 0)
        while not cursor.isNull() and len(self._match_cursors) < 500:
            self._match_cursors.append(QTextCursor(cursor))
            cursor = doc.find(query, cursor.selectionEnd())
        if not self._match_cursors:
            self.find_count_lbl.setText("0 / 0")
            return
        self._match_index = 0
        self._apply_active_match()

    def _step_match(self, delta: int) -> None:
        if not self._match_cursors:
            return
        self._match_index = (self._match_index + delta) % len(self._match_cursors)
        self._apply_active_match()

    def _apply_active_match(self) -> None:
        cursor: QTextCursor = self._match_cursors[self._match_index]
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.find_count_lbl.setText(
            f"{self._match_index + 1} / {len(self._match_cursors)}"
        )
