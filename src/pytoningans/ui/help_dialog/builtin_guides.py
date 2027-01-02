"""Curated offline-first Quick Help topics bundled directly inside PyToNingans."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ...core.docs_manager import DOCS_SITE_URL


@dataclass(frozen=True, slots=True, kw_only=True)
class HelpTopic:
    """Single help guide or offline Markdown documentation entry."""

    topic_id: str
    category: str
    title: str
    markdown_body: str
    online_url: str
    keywords: tuple[str, ...] = ()
    file_path: Optional[Path] = None
    source: str = "builtin"  # "builtin" | "offline"
    rel_path: str = ""


def get_builtin_help_topics() -> list[HelpTopic]:
    """Returns built-in Quick Help topics that are always available offline."""
    return [
        HelpTopic(
            topic_id="builtin:quickstart",
            category="Quick Help",
            title="Welcome and Quickstart",
            online_url=f"{DOCS_SITE_URL}getting-started/quickstart/",
            keywords=("start", "intro", "spawn", "control panel", "first steps"),
            markdown_body="""# Welcome to PyToNingans

PyToNingans is an **offline-first** desktop entities platform with custom mods, modpacks, physics, dialogue triggers, and built-in visual editors.

## Getting Started in 3 Steps

1. **Choose a Mod or Pack:** In the **Control Panel**, click **Browse** under the *Spawn* tab to pick an installed entity, item, or structure.
2. **Pick a Spawn Mode:**
   - **Spawn Random** spawns objects inside the selected area (Full Screen, Ground, Sky, or Custom Region).
   - **Place with Cursor** lets you click directly on your desktop to place objects while avoiding open windows if enabled.
3. **Control Live Objects:** Switch to the **Live Controls** tab to inspect counts, pause/resume the simulation, or clear living entities, objects, or everything.

!!! tip "Offline-First Philosophy"
    Core features, local modding, and these Quick Help guides always work without an internet connection. Download the full **Offline Documentation** bundle above anytime you are online if you want the complete guides and API reference offline.
""",
        ),
        HelpTopic(
            topic_id="builtin:controls",
            category="Quick Help",
            title="Controls, Shortcuts and Window Tools",
            online_url=f"{DOCS_SITE_URL}user-guide/settings/",
            keywords=("shortcuts", "f1", "esc", "screenshot", "camera", "shutdown", "theme", "light", "dark"),
            markdown_body="""# Controls, Shortcuts and Window Tools

## Keyboard Shortcuts

| Shortcut | Context | Action |
| --- | --- | --- |
| {key:global.context_hint} | Any Window | Show a tip popup for the hovered/focused control, or open Help and Docs for the current window |
| {key:global.toggle_pause} | Control Panel | Pause or resume the simulation |
| {key:global.toggle_mute} | Control Panel | Mute or unmute all application audio |
| {key:global.open_settings} | Control Panel | Open Application Settings |
| {key:global.cancel_interactive} | Control Panel / World | Cancel placement/region selection or release grabbed entities |
| {key:dialogue.group_tag} | Dialogue Editor | Toggle `<g>...</g>` group tags around selected text |
| {key:dialogue.strip_tags} | Dialogue Editor | Strip `<g>` / `<nobr>` tags from the dialogue line |
| {key:dialogue.submit} | Dialogue Editor | Save and close the dialogue line or trigger dialog |
| {key:dialogue.delete} | Dialogue Lists | Remove the selected dialogue line or window trigger |
| {key:sprite.undo} / {key:sprite.redo} | Sprite Editor | Undo or redo sprite edits |
| {key:sprite.tool_pencil} / {key:sprite.tool_eraser} / {key:sprite.tool_bucket} / {key:sprite.tool_eyedropper} / {key:sprite.tool_line} / {key:sprite.tool_rect} / {key:sprite.swap_colors} | Sprite Editor | Select Pencil, Eraser, Fill Bucket, Color Picker, Line, Rectangle, or Swap Colors |
| {key:inspector.find} | Mod Inspector | Open the find bar in the code viewer |

## Customizing Keybinds

Open {menu:Control Panel > Menu > Settings > Keybinds} to rebind any shortcut above, inspect live conflict highlights, filter bindings using the interactive keyboard map, or reset actions back to defaults.

## Interactive Tips and Guided Tours

- **Clickable `?` Hint Buttons:** Click any circular {ui:?} button next to a section header or control to open a structured tip popup with bulleted tips, live keycap chips, and a deep link to **Help and Docs**.
- **Interactive Tutorials:** Click the **compass** icon on any window's title bar (right-click for all tours), or open {menu:Control Panel > Menu > Interactive Tutorials} to replay guided spotlight walkthroughs across all 7 main windows. You can also access them from {ui:Settings} and {ui:Help and Docs}.

## Title Bar Power Tools

- **Right-click Close (`X`):** Opens a context menu with **Close Window** and **Shut Down PyToNingans...** (with a confirmation prompt before closing the entire app).
- **Theme Toggle:** Open **Menu** in the Control Panel and choose **Switch to Light Mode** or **Switch to Dark Mode**.
- **Window Screenshots (Optional):** Enable **Window Screenshot Button** in {menu:Settings > Developer} to show a camera button on every window title bar. Right-click the camera button for delayed capture, *Save As...*, *Copy to Clipboard*, or opening your screenshots folder.
""",
        ),
        HelpTopic(
            topic_id="builtin:physics_limits",
            category="Quick Help",
            title="Desktop Physics, Combat and Hard Limits",
            online_url=f"{DOCS_SITE_URL}user-guide/desktop-physics/",
            keywords=("physics", "windows", "taskbar", "health", "damage", "limit", "cap", "max", "performance"),
            markdown_body="""# Desktop Physics, Combat and Hard Limits

## Desktop Environment Physics

- **Window Collision:** Entities and items can stand, walk, and land on non-maximized desktop windows. Choose between **Accurate** (clips occluded areas) and **Unoccluded Windows Only** in {menu:Settings > Combat}.
- **Taskbar Physics:** Rising auto-hide or docked taskbars can push up and bounce grounded objects near the screen edge.
- **Avoid Desktop Windows:** Toggle on the *Spawn* tab to prevent objects from spawning inside active windows.

## Combat Indicators

Customize health bar visibility (`Show On Damage Only`, `Always Visible`, or `Hidden`), auto-hide delay, floating damage numbers, impact shake, and HP labels in {menu:Settings > Combat}.

## Graphics, Animations and Spawn Limits

Open {menu:Settings > Graphics} to configure particle layering, skippable startup/shutdown logo animations, subtle UI micro-animations, startup menu preloading, and **Run System Benchmark...** (isolated 5–1000 entity and hardware-acceleration comparison test with one-click recommended presets).

### Smart Hardware Acceleration & 2D Sandbox GPU Compute

Choose **Smart Auto**, **Disabled**, or **Always Active** in {menu:Settings > Graphics}, with a configurable **Auto Threshold** (`50` to `5000` objects). At high density, PyToNingans automatically engages its spatial-hash broad-phase grid, batched-particle rendering pipeline, and OpenGL 4.3 Compute GPU backend for the **2D Multi-Material Sandbox** (`world.sandbox`, with automatic CPU fallback).

To keep your desktop responsive, set per-type hard caps:

- **Max Living Entities** (`0` = Unlimited)
- **Max Structures** (`0` = Unlimited)
- **Max Items** (`0` = Unlimited)

When a cap is reached, spawning stops cleanly and displays a warning banner in the Control Panel.

## Audio and Quick Mute

Configure the optional audio engine, UI click sounds, independent mixer channels, system sound previews, and audio cache in {menu:Settings > Audio}. You can also mute or stop all active sounds quickly using the speaker button on the Control Panel live status strip.
""",
        ),
        HelpTopic(
            topic_id="builtin:mod_manager",
            category="Quick Help",
            title="Mod Manager Hub, Packs and Collections",
            online_url=f"{DOCS_SITE_URL}modding/creating-packs/",
            keywords=("hub", "modpack", "collection", "zip", "enable", "disable", "upgrade", "dependencies"),
            markdown_body="""# Mod Manager Hub, Packs and Collections

Open {menu:Menu > Manage Mods} in the Control Panel to organize your local library.

## Key Actions

- **Folders View & Pack-Type Sorting:** The Mod Manager Hub opens in **Folders** view by default (toggleable to Flat) with **`Sort: Pack Type`** and distinct icons, left accent bars, and `"No Entities"` badges for `ui`, `library`, and `extension` packs.
- **Mod Tools Submenu:** Packs that register menu actions appear automatically under {menu:Control Panel > Menu > Mod Tools}.
- **Edit / Open:** Double-click any mod to open it in the **Mod Editor**, or open a pack/standalone folder.
- **New Mod / Import .zip:** Create a fresh entity, item, or structure mod, or safely extract a `.zip` package with built-in zip-slip and size checks.
- **Enable All / Disable All:** Quickly toggle your entire library without creating a collection.
- **Force Upgrade Outdated:** Re-save outdated mod configs to the latest schema and app version.
- **Mod Collections:** Group mods and packs into switchable presets, export them locally, or share them online.

## Dependencies

If a mod lists required dependencies that are missing or disabled, PyToNingans automatically keeps it disabled until those dependencies are enabled. Right-click any mod row for **Inspect**, **Export**, **Collections**, and **Open in VS Code** options.
""",
        ),
        HelpTopic(
            topic_id="builtin:mod_editor",
            category="Quick Help",
            title="Mod Editor and Dialogue Editor",
            online_url=f"{DOCS_SITE_URL}modding/mod-structure/",
            keywords=("editor", "animation", "sprite", "hitbox", "dialogue", "kaomoji", "trigger", "alias"),
            markdown_body="""# Mod Editor and Dialogue Editor

The **Mod Editor** provides live sprite preview, grid slicing, grouped state-to-animation mapping, hitbox/anchor editing, and dialogue tools.

## Animation Preview

- Switch between **Live Mode** (plays animation at configured FPS with a live frame readout) and **Manual Mode** (step frame-by-frame to edit anchors and hitboxes).
- Switching tabs automatically collapses expanded sections and hides debug/physics overlays so you never lose track of what is visible.

## Dialogue Editor

- **Grouping Tags:** Select text (like a kaomoji) and press {key:dialogue.group_tag} to wrap or unwrap {tag:<g>...</g>} so it stays together during speech bubble wrapping. Press {key:dialogue.strip_tags} to strip tags.
- **Live Preview & Kaomoji:** Use the built-in snippet menu and live preview box to verify how dialogue tokens will wrap before saving ({key:dialogue.submit}).
- **Privacy-Safe Window Triggers:** Add trigger aliases using the offline preset dropdown (Coding, Browsers, Chat/Gaming, Art/Media, Productivity). Window title matching happens locally on your PC and is never uploaded.

## Sound Effects and Unsaved Changes

- **Sound Effects Panel:** Declare reusable `.wav`, `.ogg`, `.mp3`, or `.flac` sounds, map them to built-in hooks (`spawn`, `click`, `drag`, `attack`, `hurt`, etc.), tune looping, overlap, playback speed/variance, and per-file weights, and test them with the seekable audio preview bar.
- **Unsaved-Changes Tracking:** Any pending edits show `*` in the window title and an **Unsaved** pill badge, prompting **Save / Discard / Cancel** before closing or switching mods.

## Sprite Editor

Open the dedicated **Sprite Editor** to prepare and touch up sprite sheets:

- **Combine Sheets:** Stitch multiple strips or frame sheets into a single grid.
- **Sheet Tools:** Resize (Nearest-Neighbor or Bilinear), auto-trim empty borders, pad/crop cell canvases, flip horizontally/vertically, and bake mod crop and stride values.
- **Per-Pixel Drawing:** Edit frames directly with cell isolation, undo/redo ({key:sprite.undo} / {key:sprite.redo}), tool shortcuts, middle-mouse pan, and scroll-wheel zoom.
""",
        ),
        HelpTopic(
            topic_id="builtin:community_security",
            category="Quick Help",
            title="Community Browser, Publishing and Security Audit",
            online_url=f"{DOCS_SITE_URL}modding/publishing/",
            keywords=("browser", "cloud", "publish", "audit", "ast", "security", "profile", "privacy", "size"),
            markdown_body="""# Community Browser, Publishing and Security Audit

Online features are **optional and opt-in** via **Cloud Mode** in the Community Mod Browser.

## Publishing and Profiles

- **Creator Profiles:** Click any author's avatar or name in the Mod Browser, Changelog dialog, or Mod Collections to view their bio and GitHub link.
- **Mod Size Indicators:** Cards display package sizes color-coded by tier (normal `< 25 MB`, warning `25–100 MB`, large `>= 100 MB`).
- **Approval Workflow:** Uploaded mods require sign-in and admin approval before public listing. Authors can unpublish their own uploads.

## Security Audit (Inspector)

Before running untrusted Python behavior scripts, use **Inspect** to run the static AST security audit. It flags dangerous imports and calls such as `subprocess`, `socket`, `ctypes`, `urllib`, `pickle`, `importlib`, and obfuscated `getattr`/`open` patterns.
""",
        ),
        HelpTopic(
            topic_id="builtin:troubleshooting",
            category="Quick Help",
            title="Troubleshooting, Updates, Logs and Cache",
            online_url=f"{DOCS_SITE_URL}user-guide/settings/",
            keywords=("logs", "cache", "update", "reset", "offline docs", "wifi", "delete", "storage"),
            markdown_body="""# Troubleshooting, Updates, Logs and Cache

## Logs and Cache Management

Open {menu:Settings > Developer} to:

- Inspect **Log Files** storage usage and adjust how many log files are kept (`1–100`).
- Toggle **Show FPS / System Stats Overlay** and **Verbose System Stats** (or right-click the floating overlay) to inspect live TPS, per-type entity counts, particles, and Smart Acceleration status.
- Check **App Cache** storage (thumbnails, downloaded avatars, cached update installers, catalog metadata, and persistent startup mod-discovery / sprite-thumbnail caches) and click **Clear App Cache** safely without losing settings, logs, custom avatars, or mods.

## App Updates

Automatic startup update checks are **disabled by default**. You can enable them in {menu:Settings > Updates} or trigger a manual check via {menu:Menu > Check for Updates}. Only stable releases are checked.

## Offline Documentation

The optional offline documentation bundle is stored in `Documents/PyToNingans/docs`. You can include it during installation, download/update it from this Help window when connected to the internet, or delete it anytime to free disk space.
""",
        ),
    ]
