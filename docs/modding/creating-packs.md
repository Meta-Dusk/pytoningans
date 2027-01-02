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
  "app_version": "0.18.0",
  "pack_type": "content",
  "author": "MikuFan99",
  "description": "A delightful bundle containing Hatsune Miku, Rin, and Len!",
  "shared_script": "pack.py",
  "tags": [],
  "dependencies": ["basketball_stuff>=1.0.0"],
  "optional_dependencies": ["festivities~=1.0"],
  "sub_mods": [
    "hatsune_miku",
    "kagamine_rin",
    "kagamine_len"
  ]
}
```

### Pack Types (`pack_type`) & Load Ordering

Modpacks support four first-class `pack_type` values:

* **`content`** *(default)*: Standard bundles containing entities, items, or structures.
* **`ui`**: UI / Tool packs adding custom floating windows, HUDs, or **Mod Tools** actions without requiring spawnable entities.
* **`library`**: Shared Python API packs loaded before dependent packs.
* **`extension`**: System extension packs hooking into world, entity, or sandbox simulation APIs (`world.sandbox`).

PyToNingans loads packs in **topological dependency order**, calls `on_pack_unloaded()` on shutdown, and exposes any `get_menu_actions()` entries under **Control Panel → Menu → Mod Tools**. In the **Mod Manager Hub** (which defaults to **Folders** view), non-content packs are visually distinguished with custom icons, accent bars, `"No Entities"` badges, and **`Sort: Pack Type`**.

### Required & Optional Dependencies

Both `pack.json` and standalone `config.json` support PEP 440-style version specifiers in
`dependencies` (required) and `optional_dependencies` (optional):

* Supported operators: `==`, `!=`, `>=`, `<=`, `>`, `<`, `~=`, comma-separated ranges
  (e.g. `"my_pack>=1.0.0, <2.0.0"`), and wildcards (`"core_lib==1.2.*"`).
* Namespaced sub-mod IDs are also supported (e.g. `"my_pack:entities/hero>=1.0.0"`).
* If a **required** dependency is missing, mismatched, or disabled, the mod or modpack is
  automatically disabled (its `pack.py` is not executed) until the dependency is detected
  and enabled.
* Configure dependencies visually in **Mod Editor → General → Dependencies**.

!!! note "Derived Compatibility"
    A modpack's effective compatibility is derived from its sub-mods — if every sub-mod is up to
    date for the running app version, the pack is treated as up to date even if `pack.json` lacks
    an `app_version` field.

---

## The Shared Controller (`pack.py`)

Every Modpack can define a `pack.py` script that extends `BaseModPack`:

```python
"""Shared controller for Vocaloid Desktop Companions."""
from api import BaseModPack, IBaseEntity, IUIContainer, PackMenuAction, TagContext

class PackController(BaseModPack):
    """Coordinates behavior and shared abilities across all pack members."""

    def on_pack_loaded(self) -> None:
        self.shared_state["duet_count"] = 0

    def on_update(self, dt: int) -> None:
        # Called on every global engine tick with elapsed milliseconds `dt`
        pass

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

    def get_entity_integrations(self, entity: IBaseEntity) -> list[BaseBehavior]:
        """Optionally attaches behavior hooks to any spawning entity in the world."""
        return []

    def get_public_api(self) -> Optional[Any]:
        """Optionally exposes an API object via `entity_manager.get_mod_api(pack_id)`."""
        return None

    def get_tag_contexts(self) -> list[TagContext]:
        """Documents custom tags used by this modpack inside the Mod Editor."""
        return [
            TagContext(
                tag="singer",
                description="Marks characters eligible for synchronized duets.",
                applies_to=("entity",),
            )
        ]

    def _trigger_duet_routine(self) -> None:
        self.shared_state["duet_count"] += 1
```

## Multi-File & Subfolder Pack Scripts

Larger modpacks can organize helper modules inside subfolders (for example, `scripts/models.py` or
`scripts/scoring.py`) alongside `pack.py` or submod behavior scripts. PyToNingans isolates imports
per modpack namespace so two different packs can use the same subfolder/module names without
collisions.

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

---

## Mod Collections vs. Modpacks

While a **Modpack** bundles related entities, items, structures, and a shared `pack.py` controller into a single installable folder, a **Mod Collection** is a curated loadout that groups multiple modpacks and standalone mods into a switchable desktop experience.

Open **Mod Collections** from the **Library** section of the **Mod Manager Hub** to:

* **Create or Snapshot**: Build a collection manually or click **Snapshot Current Setup** to save all currently enabled packs and standalone mods. You can also right-click any pack or mod in the hub and choose **Add to Collection...**.
* **Activate (`Switch` or `Additive`)**:
  * *Switch to Collection* enables the collection (plus any installed transitive required dependencies) and disables other installed packs and standalone mods.
  * *Enable Collection Only* enables the collection alongside whatever you already have active.
* **Share via JSON**: Export collections to `.json` files and import them on another machine. If any listed mods or modpacks are not installed locally, click **Install Missing from Browser** to download available items from the community catalog.
* **Community Collections**: Switch to the **Community Collections** tab (or click **Collections** in the Mod Browser) to browse shared collections, save them locally with one click, and publish your own collections to Supabase Cloud (requires signing in; no GitHub repository required for collections).
