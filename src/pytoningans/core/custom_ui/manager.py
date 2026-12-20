"""Runtime manager for mod-created custom windows, HUD overlays, and settings panels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from pytoningans.core.api.ui import HUDAnchor, IUIContainer
from .windows import CustomModHUD, CustomModWindow


@dataclass(slots=True)
class RegisteredModPanel:
    """Entry registered by a mod/modpack for display inside the Mod Settings window."""
    mod_id: str
    title: str
    builder: Callable[[IUIContainer], Any]
    owner: Optional[Any] = None


class CustomUIManager:
    """Manages lifetime and ownership cleanup for all mod-created Custom UI."""

    def __init__(self) -> None:
        self._windows: list[tuple[Optional[Any], CustomModWindow]] = []
        self._huds: list[tuple[Optional[Any], CustomModHUD]] = []
        self._panels: dict[str, RegisteredModPanel] = {}

    def create_window(
        self,
        title: str,
        *,
        width: int = 340,
        height: int = 240,
        always_on_top: bool = False,
        owner: Optional[Any] = None,
        on_close: Optional[Callable[[], Any]] = None,
    ) -> CustomModWindow:
        win = CustomModWindow(
            title,
            width=width,
            height=height,
            always_on_top=always_on_top,
            on_close=on_close,
            on_destroy_notify=self._on_window_closed,
        )
        self._windows.append((owner, win))
        return win

    def create_hud(
        self,
        *,
        anchor: HUDAnchor | str = HUDAnchor.TOP_LEFT,
        margin_x: int = 16,
        margin_y: int = 16,
        draggable: bool = True,
        click_through: bool = False,
        owner: Optional[Any] = None,
    ) -> CustomModHUD:
        hud = CustomModHUD(
            anchor=anchor,
            margin_x=margin_x,
            margin_y=margin_y,
            draggable=draggable,
            click_through=click_through,
            on_destroy_notify=self._on_hud_closed,
        )
        self._huds.append((owner, hud))
        return hud

    def register_mod_panel(
        self,
        mod_id: str,
        title: str,
        builder: Callable[[IUIContainer], Any],
        *,
        owner: Optional[Any] = None,
    ) -> None:
        clean_id: str = str(mod_id).strip()
        if not clean_id:
            return
        self._panels[clean_id] = RegisteredModPanel(
            mod_id=clean_id,
            title=str(title).strip() or clean_id,
            builder=builder,
            owner=owner,
        )

    def unregister_mod_panel(self, mod_id: str) -> None:
        self._panels.pop(str(mod_id).strip(), None)

    def get_registered_panels(self) -> list[RegisteredModPanel]:
        return list(self._panels.values())

    def close_owned(self, owner: Any) -> None:
        """Closes all windows/HUDs and removes registered panels owned by `owner`."""
        if owner is None:
            return
        for win_owner, win in list(self._windows):
            if win_owner is owner:
                win.close()
        for hud_owner, hud in list(self._huds):
            if hud_owner is owner:
                hud.close()
        for mod_id in [pid for pid, p in self._panels.items() if p.owner is owner]:
            self._panels.pop(mod_id, None)

    def close_all(self) -> None:
        for _, win in list(self._windows):
            win.close()
        for _, hud in list(self._huds):
            hud.close()
        self._windows.clear()
        self._huds.clear()
        self._panels.clear()

    def _on_window_closed(self, win: CustomModWindow) -> None:
        self._windows = [(o, w) for o, w in self._windows if w is not win]

    def _on_hud_closed(self, hud: CustomModHUD) -> None:
        self._huds = [(o, h) for o, h in self._huds if h is not hud]
