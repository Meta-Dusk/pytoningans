<!-- markdownlint-disable no-inline-html -->
# Example Mod Pack Behavior Scripts

For now, you can only see the pack script (:simple-python: `pack.py`)
if you open the folder containing it. It's usually found inside the root
:material-folder: folder (which is the name of the modpack).

An example file structure would be:

```text
test_pack/
├───entities/
│   ├───botnets/...
│   ├───el_gatito/...
│   ├───migu/...
│   ├───test/...
│   ├───test2/...
│   ├───test3/...
│   ├───teto/...
│   └───the_isaac/...
├───items/
│   └───test_item/...
├───structures/
│   └───test_struc/...
├───pack.json
└───pack.py
```

## Starting Script

```python
"""Shared runtime controller for modpack 'Test Pack'."""
from api import BaseModPack, IBaseEntity, IUIContainer, PackMenuAction, TagContext

class PackController(BaseModPack):
    def on_pack_loaded(self) -> None:
        # Initialize shared variables across all pack entities
        self.shared_state["status"] = "Active"
        self.shared_state["mode"] = "Normal"

    def on_update(self, dt: int) -> None:
        # Called on every global engine tick with elapsed milliseconds `dt`
        pass

    def on_entity_spawned(self, entity: IBaseEntity) -> None:
        # Called when any entity belonging to this pack spawns
        pass

    def get_context_menu_actions(self, entity: IBaseEntity) -> list[PackMenuAction]:
        # Return custom desktop context menu actions for pack entities
        return []

    def build_settings_ui(self, ui: IUIContainer) -> None:
        # Populates this pack's section in Control Panel → Mod Settings
        ui.add_label("Test Pack Controls", bold=True)
        ui.add_dropdown(
            ["Normal", "Party", "Sleep"],
            selected=self.shared_state["mode"],
            on_change=lambda mode: self.shared_state.__setitem__("mode", mode),
        )
        ui.add_button(
            "Check Status",
            on_click=lambda: print(f"Status: {self.shared_state['status']}"),
        )

    def get_tag_contexts(self) -> list[TagContext]:
        # Optional: describe custom tags for the Mod Editor
        return []
```

!!! info
    The example above is what you would usually find if you create a modpack from the
    :material-window-open: **Mod Editor** window. Larger packs can split helpers into
    subfolders (such as `scripts/`) imported from `pack.py` or submod behavior scripts.

!!! tip
    Submod `behavior.py` scripts inside this pack can read and update `self.shared_state` via
    `entity.pack`, or import helpers directly using `import pack` / `from <pack_id>.pack import ...`.<br>
    See [Accessing `pack.py` from Submod Behaviors](../creating-packs.md#accessing-packpy-from-submod-behaviors)
    for details.
