"""Theme-aware Python and JSON syntax highlighters for the Mod Inspector."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

if TYPE_CHECKING:
    from PySide6.QtGui import QTextDocument


_PYTHON_KEYWORDS: tuple[str, ...] = (
    "and", "as", "assert", "async", "await", "break", "class", "continue",
    "def", "del", "elif", "else", "except", "finally", "for", "from",
    "global", "if", "import", "in", "is", "lambda", "nonlocal", "not",
    "or", "pass", "raise", "return", "try", "while", "with", "yield",
    "True", "False", "None", "self", "cls", "match", "case",
)

_PYTHON_BUILTINS: tuple[str, ...] = (
    "print", "len", "range", "enumerate", "zip", "map", "filter", "sorted",
    "list", "dict", "set", "tuple", "str", "int", "float", "bool", "bytes",
    "open", "isinstance", "issubclass", "hasattr", "getattr", "setattr",
    "super", "property", "staticmethod", "classmethod", "type", "object",
    "min", "max", "sum", "abs", "round", "pow", "divmod", "all", "any",
    "next", "iter", "reversed", "vars", "locals", "globals", "dir", "repr",
)


def _fmt(
    color: str, *, bold: bool = False, italic: bool = False
) -> QTextCharFormat:
    char_fmt = QTextCharFormat()
    char_fmt.setForeground(QColor(color))
    if bold:
        char_fmt.setFontWeight(QFont.Weight.Bold)
    if italic:
        char_fmt.setFontItalic(True)
    return char_fmt


class PythonSyntaxHighlighter(QSyntaxHighlighter):
    """Theme-aware syntax highlighter supporting multi-line Python strings."""

    def __init__(
        self, document: QTextDocument, *, is_dark: bool = True
    ) -> None:
        super().__init__(document)
        kw_color = "#cba6f7" if is_dark else "#8839ef"
        bi_color = "#89dceb" if is_dark else "#04a5e5"
        dec_color = "#f9e2af" if is_dark else "#df8e1d"
        str_color = "#a6e3a1" if is_dark else "#40a02b"
        num_color = "#fab387" if is_dark else "#fe640b"
        cmt_color = "#6c7086" if is_dark else "#8c8fa1"
        fn_color = "#89b4fa" if is_dark else "#1e66f5"

        kw_fmt = _fmt(kw_color, bold=True)
        bi_fmt = _fmt(bi_color)
        dec_fmt = _fmt(dec_color)
        self._string_fmt = _fmt(str_color)
        num_fmt = _fmt(num_color)
        cmt_fmt = _fmt(cmt_color, italic=True)
        fn_fmt = _fmt(fn_color, bold=True)

        kw_pattern = r"\b(?:" + "|".join(_PYTHON_KEYWORDS) + r")\b"
        bi_pattern = r"\b(?:" + "|".join(_PYTHON_BUILTINS) + r")\b"

        self._rules: list[tuple[re.Pattern[str], QTextCharFormat, int]] = [
            (re.compile(kw_pattern), kw_fmt, 0),
            (re.compile(bi_pattern), bi_fmt, 0),
            (re.compile(r"@\w+"), dec_fmt, 0),
            (re.compile(r"\bdef\s+(\w+)"), fn_fmt, 1),
            (re.compile(r"\bclass\s+(\w+)"), fn_fmt, 1),
            (re.compile(r"\b\d+(?:\.\d+)?\b"), num_fmt, 0),
            (re.compile(r'"(?:\\.|[^"\\])*"'), self._string_fmt, 0),
            (re.compile(r"'(?:\\.|[^'\\])*'"), self._string_fmt, 0),
            (re.compile(r"#[^\n]*"), cmt_fmt, 0),
        ]
        self._triple_double = re.compile(r'"""')
        self._triple_single = re.compile(r"'''")

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt, group in self._rules:
            for match in pattern.finditer(text):
                start, end = match.span(group)
                self.setFormat(start, end - start, fmt)

        self.setCurrentBlockState(0)
        in_double = self._match_multiline(text, self._triple_double, 1)
        if not in_double:
            self._match_multiline(text, self._triple_single, 2)

    def _match_multiline(
        self, text: str, delimiter: re.Pattern[str], state: int
    ) -> bool:
        if self.previousBlockState() == state:
            start = 0
            add = 0
        else:
            match = delimiter.search(text)
            if match is None:
                return False
            start = match.start()
            add = match.end() - match.start()

        while start >= 0:
            end_match = delimiter.search(text, start + add)
            if end_match is not None:
                length = end_match.end() - start
                self.setFormat(start, length, self._string_fmt)
                next_match = delimiter.search(text, end_match.end())
                if next_match is None:
                    self.setCurrentBlockState(0)
                    return True
                start = next_match.start()
                add = next_match.end() - next_match.start()
            else:
                self.setCurrentBlockState(state)
                self.setFormat(start, len(text) - start, self._string_fmt)
                return True
        return False


class JsonSyntaxHighlighter(QSyntaxHighlighter):
    """Theme-aware syntax highlighter for JSON manifests and config files."""

    def __init__(
        self, document: QTextDocument, *, is_dark: bool = True
    ) -> None:
        super().__init__(document)
        key_fmt = _fmt("#89b4fa" if is_dark else "#1e66f5", bold=True)
        str_fmt = _fmt("#a6e3a1" if is_dark else "#40a02b")
        num_fmt = _fmt("#fab387" if is_dark else "#fe640b")
        lit_fmt = _fmt("#cba6f7" if is_dark else "#8839ef", bold=True)

        self._rules: list[tuple[re.Pattern[str], QTextCharFormat, int]] = [
            (re.compile(r'"(?:\\.|[^"\\])*"'), str_fmt, 0),
            (re.compile(r'("(?:\\.|[^"\\])*")\s*:'), key_fmt, 1),
            (re.compile(r"\b-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), num_fmt, 0),
            (re.compile(r"\b(?:true|false|null)\b"), lit_fmt, 0),
        ]

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt, group in self._rules:
            for match in pattern.finditer(text):
                start, end = match.span(group)
                self.setFormat(start, end - start, fmt)
