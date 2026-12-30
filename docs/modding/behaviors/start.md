# Behavior Scripts

Once you click the button in the **Mod Editor** window, in the collapsible section for the
entity's **Behavior Options**, you can go ahead and open it by clicking the **Open in VS Code**
action button. This will open up :material-microsoft-visual-studio-code: **VS Code**,
and show a workspace with the :material-folder: `mods/` directory as the root.
You will see the :material-folder: `api/` directory there, which is basically
the decoupled, and abstracted definitions, types, and methods that you can use to interface with the
application.

---

## Folder Structure

> The information below just simply expands on what has been discussed in the **Mod Architecture & Config** and
> **Modpacks & Shared Controllers**.

Below is the folder structure of the application's data (example). You can find this inside your temp folder like
(`MY_PC/Documents/PyToNingans`):

```text
PyToNingans/
├───avatars/...
├───cache/...
├───docs/...
├───logs/
│   ├───latest.log
│   └───crash_YYYY-MM-DD_HH-MM-SS.log
├───mods/
│   ├───api/...
│   ├───mods.py
│   ├───just_migu/...
│   ├───just_teto/...
│   └───test_pack/...
│       ├───entities/
│       │   ├───botnets/...
│       │   ├───el_gatito/...
│       │   ├───migu/...
│       │   ├───test/...
│       │   ├───test2/...
│       │   ├───test3/...
│       │   ├───teto/...
│       │   └───the_isaac/...
│       ├───items/
│       │   └───test_item/...
│       └───structures/
│           └───test_struc/...
├───screenshots/...
├───creator_roles_cache.json
└───settings.json
```

=== ":material-folder: `avatars/`"
    These are where user profile avatars are stored if there are any.
    You can delete these, as these are just downloaded for performance.

=== ":material-folder: `cache/`"
    Stores cached thumbnails, downloaded avatars, update installers, and catalog metadata.
    Can be cleared safely from **Settings → Developer → Clear App Cache**.

=== ":material-folder: `docs/`"
    Optional offline documentation bundle viewed via **Control Panel → Menu → Help and Docs** (`F1`).
    Can be installed via the setup wizard, downloaded in-app, or deleted anytime to save space.

=== ":material-folder: `logs/`"
    Stores session logs (`latest.log` and rotated archive files) plus separate
    `crash_*.log` files for unhandled crashes. Managed in **Settings → Developer**.

=== ":material-folder: `mods/`"
    These are where your mods and modpacks are found. The root folder is where
    the :material-code-json: `config.json` and :material-image: `sprite_sheet.png` are found.
    The name of this root folder is the mod's identifier.

=== ":material-folder: `screenshots/`"
    Output folder for the optional window screenshot tool enabled in **Settings → Developer**.

=== ":material-folder: `api/`"
    This folder contains all of the methods, declarations, and types that you can use to
    interface with the backend of the application.

=== ":material-folder: `creator_roles_cache.json`"
    This is just a temporary file for caching in the available creator roles.

=== ":material-folder: `settings.json`"
    This file contains all of the global settings (which are recommended to tweak in-app instead).

As for the workspace that would open if you open it with :material-microsoft-visual-studio-code: VS Code,
it will show this folder structure (as an example):

```text
mods/
├───api/...
├───mods.py
├───just_migu/
│   ├───animations.py
│   ├───behavior.py
│   ├───config.json
│   ├───sprite_sheet.png
│   └───sounds/... (optional)
├───just_teto/
│   ├───animations.py
│   ├───behavior.py
│   ├───config.json
│   └───sprite_sheet.png
└───test_pack/
    ├───entities/...
    ├───items/...
    └───structures/...
```

<!-- markdownlint-disable no-inline-html -->
=== ":material-folder: `api/`"
    Bundled offline copy of the Qt-free PyToNingans modding API. You can restore or update it to
    match the installed app version at any time via **Settings → Developer → Update / Reset Mods API**.

=== ":simple-python: `mods.py`"
    Auto-generated `StrEnum` catalog containing `StandaloneMods` and one enum class per modpack,
    giving you IDE autocomplete when calling `entity_manager.spawn_entity(...)`.

=== ":simple-python: `animations.py`"
    Auto-generated per-mod enums (`Animations`, `Triggers`, and `Hitboxes`) mirroring the mod's
    saved animations, frame triggers, and hitbox tags.

=== ":material-folder: `behavior.py`"
    This contains custom entity behavior that you can implement. It's entirely optional,
    as the engine has default behaviors for all entities. Items and structures are
    recommended to have custom behavior implemented, such as giving creatures the ability
    to pick up items
    (you'll implement this behavior for entries in :material-folder: `entities/` instead).<br>
    Every entity also exposes a code-only `entity.custom_data: dict[str, Any]` dictionary for
    arbitrary runtime state (kept separate from JSON `tags`). You can pre-populate it at spawn time
    with `spawn_entity(..., custom_data={...})`.

=== ":material-code-json: `config.json`"
    This contains the main manifest, stats, and animation definitions.
    It's best to not modify this manually, as the app auto-generates this via the **Mod Editor**.

=== ":material-image: `sprite_sheet.png`"
    Grid of character animation frames. Do note that you can edit how the app renders your sprites
    in the **Mod Editor**.

---

## Multi-File & Package Behavior Scripts

Mod behavior code can be organized in any of three supported layouts:

1. **Default single file**: `behavior.py` inside the mod folder.
2. **Package folder**: `behavior/__init__.py` alongside sibling helper modules.
3. **Custom relative path**: Set `"behavior_script": "scripts/main.py"` in `config.json` (paths are strictly scoped inside the mod's own folder).

---

If you want, you can also set up a Git repository for version control. For community publishing,
each mod or modpack uses its own **public GitHub repository** — click **Prepare / Upgrade** inside
**Mod Browser → Publish Mod/Pack** to scaffold `.gitignore`, `pyproject.toml`, `README.md`, and a
default `icon.png`, then run `uv sync` to pull the mirrored `pytoningans-api` package for IDE typing.
See [Community Hub & GitHub Publishing](../publishing.md) for the full workflow.
