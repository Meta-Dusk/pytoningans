# API Reference

This documentation is **automatically generated** directly from PyToNingans Python source code,
docstrings, type annotations, and method signatures using `mkdocstrings`.

## Package Layout

The `api` package is strictly decoupled from engine internals and Qt dependencies so it works
cleanly in any editor or IDE when you open `Documents/PyToNingans/mods` as a workspace:

- `api.types`: Coordinates, primitives, geometry protocols, color/texture aliases, and state enums.
- `api.components`: Entity and structure component base classes and protocols.
- `api.protocol`: Structural subtyping interfaces for entities, structures, items, managers, worlds, and particles.
- `api.behaviors`: Base hook classes (`BaseEntityBehavior`, `BaseStructureBehavior`, `BaseItemBehavior`) for `behavior.py`.
- `api.modpack`: Shared modpack controller base class (`BaseModPack`) and context menu actions (`PackMenuAction`).
- `api.tags`: `TagContext` dataclass for documenting custom modpack tags in the Mod Editor.
- `api.ui`: Qt-free protocols for floating mod windows, screen-anchored HUD overlays, and **Mod Settings** panels.

## Checking Optional Dependencies at Runtime

Scripts can inspect installed, enabled mods and packs via `IEntityManager`:

```python
if self.entity_manager.has_mod("festivities>=1.0.0"):
    ver = self.entity_manager.get_mod_version("festivities")
    print(f"Festivities integration enabled (v{ver})")
```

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
