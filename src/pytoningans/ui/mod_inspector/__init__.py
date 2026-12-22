"""Modular VS Code-style Mod and Modpack Inspector package."""
from .dialog import ModInspectorDialog
from .highlighters import JsonSyntaxHighlighter, PythonSyntaxHighlighter

__all__ = [
    "JsonSyntaxHighlighter",
    "ModInspectorDialog",
    "PythonSyntaxHighlighter",
]
