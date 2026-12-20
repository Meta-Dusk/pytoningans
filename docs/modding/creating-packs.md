# Modpacks & Shared Controllers

In addition to single-character mods, PyToNingans supports **Modpacks**; multi-entity bundles capable
of executing coordinated behaviors, shared mechanics, and synchronized events.

---

## Modpack Directory Layout

A Modpack bundles multiple entities under a shared controller. Below is an example:

```text
mods/
└── vocaloid_crew_pack/
    ├── pack.json
    ├── pack.py
    ├── entities/
    │   ├── hatsune_miku/
    │   │   ├── config.json
    │   │   └── sprite_sheet.png
    │   ├── kagamine_rin/
    │   │   ├── config.json
    │   │   └── sprite_sheet.png
    │   └── kagamine_len/
    │       ├── config.json
    │       └── sprite_sheet.png
    ├── items/
    │   └── leek/
    │       ├── config.json
    │       └── sprite_sheet.png
    └── structures/
        └── stage/
            ├── behavior.py
            ├── config.json
            └── sprite_sheet.png
```

=== ":material-code-json: `pack.json`"
    The modpack manifest and entity roster. Refer to the example below.

=== ":simple-python: `pack.py`"
    This is the shared controller inheriting the `BaseModPack` class. Refer to the example below.

=== ":material-folder: `entities/`"
    Contains the entity subdirectories.

=== ":material-folder: `items/`"
    Contains the item subdirectories.

=== ":material-folder: `structures/`"
    Contains the structure subdirectories.

---

## The `pack.json` Manifest

Below is an example:

```json
{
  "id": "vocaloid_crew_pack",
  "name": "Vocaloid Desktop Companions",
  "version": "1.2.0",
  "author": "MikuFan99",
  "description": "A delightful bundle containing Hatsune Miku, Rin, and Len!",
  "is_pack": true,
  "config_version": 11,
  "sub_mods": [
    "hatsune_miku",
    "kagamine_rin",
    "kagamine_len"
  ]
}
```

---

## The Shared Controller (`pack.py`)

Every Modpack can define a `pack.py` script that extends `BaseModPack`:

```python
"""Shared controller for Vocaloid Desktop Companions."""
from api import BaseModPack, IBaseEntity, IUIContainer, PackMenuAction

class PackController(BaseModPack):
    """Coordinates behavior and shared abilities across all pack members."""

    def on_pack_loaded(self) -> None:
        self.shared_state["duet_count"] = 0

    def on_entity_spawned(self, entity: IBaseEntity) -> None:
        # Called whenever any entity, item, or structure in this pack spawns
        pass

    def get_context_menu_actions(self, entity: IBaseEntity) -> list[PackMenuAction]:
        """Provides custom context menu actions shown when right-clicking a pack member."""
        return [
            PackMenuAction(
                label="Sing Duet",
                callback=self._trigger_duet_routine,
                tooltip="Synchronize dancing and singing animations"
            )
        ]

    def build_settings_ui(self, ui: IUIContainer) -> None:
        """Populates this pack's section inside Control Panel → Mod Settings."""
        ui.add_label("Vocaloid Crew", bold=True)
        ui.add_button("Sing Duet", on_click=self._trigger_duet_routine)

    def _trigger_duet_routine(self) -> None:
        self.shared_state["duet_count"] += 1
```

!!! tip "Spawning from `pack.py`"
    `BaseModPack.entity_manager` is automatically bound when the app initializes or opens **Mod Settings**,
    so your controller can inspect active monitors (`world.screen_name`, `world.bounds`, `world.screen_rect`,
    `world.scene_to_global(...)`) and spawn entities or click-through HUDs (`world.ui.create_hud(..., click_through=True)`).

## Accessing `pack.py` from Submod Behaviors

Submods inside a modpack (`entities/`, `items/`, or `structures/`) can access their parent pack's
controller and shared live module in three supported ways:

### **Via `entity.pack`**

> (recommended for shared state)

   ```python
   if entity.pack is not None:
       entity.pack.shared_state["score"] = entity.pack.shared_state.get("score", 0) + 1
   ```

### **Direct `pack` import**

> (automatically bound while loading the submod's `behavior.py`)

   ```python
   import pack
   # or: from pack import SOME_HELPER, SHARED_CONST
   ```

### **Qualified package import**

> (shares the exact same live module instance as `pack.py`)

   ```python
   from vocaloid_crew_pack.pack import SOME_HELPER
   ```

!!! info
    Refer to the [BaseModPack](../api/modpack.md#pytoningans.core.api.BaseModPack) class for
    additional information regarding the methods you can hook into!
