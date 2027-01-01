from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .window import ModEditorWindow as ModEditorWindow

__all__ = ["ModEditorWindow"]


def __getattr__(name: str) -> Any:
    if name == "ModEditorWindow":
        from .window import ModEditorWindow

        return ModEditorWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
