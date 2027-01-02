# Custom UI API

The Custom UI API (`world.ui` and `BaseModPack.build_settings_ui`) lets mods and modpacks build
themed floating tool windows, lightweight screen-anchored HUD overlays, and custom **Mod Settings**
panels without importing PySide6/Qt directly.

## Quick Example

```python
from api import BaseModPack, HUDAnchor, IUIContainer


class PackController(BaseModPack):
    def build_settings_ui(self, ui: IUIContainer) -> None:
        ui.add_label("Minigame Controls", bold=True)
        ui.add_button("Start Game", on_click=self._start_game)
        ui.add_checkbox("Auto Spawn", checked=True, on_change=self._toggle_auto)


def create_overlay(world, owner) -> None:
    hud = world.ui.create_hud(anchor=HUDAnchor.TOP_RIGHT, owner=owner)
    hud.add_label("Score: 0", bold=True)
    hud.show()

    win = world.ui.create_window("Inspector", width=320, height=200, owner=owner)
    win.add_slider(0, 100, 50, label="Volume")
    win.show()
```

> Passing `owner=entity` ensures any windows, HUDs, or registered Mod Settings panels owned by that
> entity are automatically closed and cleaned up when the entity is destroyed.

Visual studio-style controls are also available on any `IUIContainer` via `add_grid()`,
`add_swatch_button()`, `add_collapsible_section()`, and toggleable `IUIButton.set_selected()`.

---

::: pytoningans.core.api.IUIManager

::: pytoningans.core.api.IUIContainer

::: pytoningans.core.api.ICustomWindow

::: pytoningans.core.api.ICustomHUD

::: pytoningans.core.api.IUIWidget

::: pytoningans.core.api.IUILabel

::: pytoningans.core.api.IUIButton

::: pytoningans.core.api.IUICheckbox

::: pytoningans.core.api.IUISlider

::: pytoningans.core.api.IUIProgressBar

::: pytoningans.core.api.IUITextInput

::: pytoningans.core.api.IUINumberInput

::: pytoningans.core.api.IUIDropdown

::: pytoningans.core.api.SwatchStyle

::: pytoningans.core.api.IUISwatchButton

::: pytoningans.core.api.IUICollapsibleSection
