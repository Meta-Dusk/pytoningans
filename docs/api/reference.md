# API Reference

This documentation is **automatically generated** directly from PyToNingans Python source code,
docstrings, type annotations, and method signatures using `mkdocstrings`.

## Package Layout

The `api` package is strictly decoupled from engine internals and Qt dependencies so it works
cleanly in any editor or IDE when you open `Documents/PyToNingans/mods` as a workspace:

- `api.types`: Coordinates, primitives, geometry protocols, color/texture aliases, and state/sound enums (including `ModSoundEvent`).
- `api.components`: Entity and structure component base classes and protocols.
- `api.protocol`: Structural subtyping interfaces for entities, structures, items, managers (including `IAudioManager`), worlds, and particles.
- `api.behaviors`: Base hook classes (`BaseEntityBehavior`, `BaseStructureBehavior`, `BaseItemBehavior`) for `behavior.py`.
- `api.modpack`: Shared modpack controller base class (`BaseModPack`), `ModPackType` enum (`content`, `ui`, `library`, `extension`), and context menu actions (`PackMenuAction`).
- `api.tags`: `TagContext` dataclass for documenting custom modpack tags in the Mod Editor.
- `api.ui`: Qt-free protocols for floating mod windows, screen-anchored HUD overlays, **Mod Settings** panels, and visual swatch grids / collapsible sections.
- `api.sandbox`: Per-world 2D multi-material sandbox simulation (`world.sandbox`, 14 built-in presets across 4 phases, custom materials, emitters, chemistry, and desktop tools).

## Checking Optional Dependencies & Cross-Modpack APIs at Runtime

Scripts can inspect installed, enabled mods and packs via `IEntityManager`,
and integrate with loaded modpacks without duplicating their behavior code:

```python
if self.entity_manager.has_mod("basketball_stuff>=1.1.0"):
    bball_api = self.entity_manager.get_mod_api("basketball_stuff")
    if bball_api is not None:
        bball_api.configure_player(entity, team_side="left")
```

Modpacks can also implement `get_entity_integrations(entity)` and `get_public_api()`
on `BaseModPack`. Attached behaviors are composed automatically alongside an entity's
primary `behavior.py` via `IBaseEntity.attach_behavior()` / `detach_behavior()`.

## Auto-Generated Workspace Helpers

- **`mods/mods.py`**: Auto-generated `StandaloneMods` and per-modpack `StrEnum` classes for type-safe
  `entity_manager.spawn_entity(...)` calls with full IDE autocomplete.
- **`<mod>/animations.py`**: Auto-generated `Animations`, `Triggers`, and `Hitboxes` `StrEnum` classes
  reflecting the animations, frame triggers, and hitbox tags defined for that mod.

## Updating the Local API Folder

The `api/` package is bundled offline with PyToNingans. If you ever modify files inside
`Documents/PyToNingans/mods/api/` or want to restore a clean copy matching your app version, open
**Settings → Developer → Update / Reset Mods API**.

For standalone GitHub-hosted mod repositories, you can install the mirrored `pytoningans-api`
package as a dev dependency with `uv`:

```powershell
uv add --dev "pytoningans-api @ https://github.com/Meta-Dusk/pytoningans-api/archive/refs/heads/main.zip"
```

_(Mirrored automatically from `Meta-Dusk/pytoningans` to `Meta-Dusk/pytoningans-api` on `stable` releases.)_
