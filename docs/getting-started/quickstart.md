# Quickstart Guide

It's a lot more efficient if you just hover over items that you're unfamiliar with, as there's a good amount of documentation included with the tooltips available.

---

## The Control Panel

When PyToNingans launches, the compact tabbed **Control Panel** appears so you can keep it open on your desktop without taking up too much space:

* **Title Bar**:
  * **Menu** dropdown: Quick access to **Mod Browser**, **Manage Mods**, **Mod Settings**, **Mod Tools** (shown when active packs register tool actions), **Settings**, **Interactive Tutorials**, **Check for Updates**, **Help and Docs** (`F1`), **Developer Console**, the Light/Dark theme toggle, and **Shutdown**.
  * **Interactive Tour Compass**: Click the compass icon on any window title bar to start that window's spotlight-guided tour (right-click to jump to any of the 7 window tours).
  * **Notification Bell**: Displays live warning and error counts and opens the interactive Notification Viewer.
  * **Window Screenshot Button** _(optional)_: Enable in **Settings → Developer** to show a camera button on window title bars (right-click for delayed capture, _Save As_, or _Copy_).
  * **Right-click Close (`X`)**: Opens a context menu to either **Close Window** or **Shut Down PyToNingans...** (with a confirmation prompt).
* **Update Banner**: Appears automatically when a newer stable GitHub Release is detected (only if you opt in to startup checks in **Settings → Updates**), linking straight to release notes and one-click installer download.
* **Live Status Strip**: Shows active `Alive`, `Dead`, `Structs`, and `Items` counters alongside quick **Mute / Unmute** (right-click for **Mute/Unmute All Audio**, **Stop All Sounds**, or **Open Audio Settings**) and **Pause / Resume** buttons.
* **Spawn Tab**: Filter by category, pick a target monitor, select a mod via the **Browse** picker (or refresh the list), review any legacy/outdated compatibility warnings, choose a spawn area or **Avoid Desktop Windows**, set a count, and spawn with **Spawn Random** or **Place with Cursor**.
* **Live Controls Tab**: Manage per-category actions (**Kill All**, **Revive All**, **Close All**), adjust **Time Control** (Pause/Resume, Step Frame, and speed multiplier from `0.25x` to `2.0x`), or trigger global cleanup (**Clear All Entities** for living entities, **Clear All Objects** for items and structures, and **Clear All** for everything).

![PyToNingans Control Panel](../assets/images/control-panel.png)

---

## First-Launch Welcome & Interactive Tutorials

On your first launch, a welcome prompt offers to walk you through PyToNingans with a short spotlight-guided tour. Interactive tours are available for all 7 main windows:

* **Control Panel**, **Mod Manager Hub**, **Mod Editor**, **Sprite Editor**, **Mod Browser**, **Application Settings**, and **Mod Settings**.

Replay any tour anytime by clicking the **compass** icon on a window's title bar (right-click to pick any tour), opening **Control Panel → Menu → Interactive Tutorials**, or launching them from **Settings** and **Help and Docs**.

---

## Clickable `?` Hints & Contextual `F1` Tips

* **Clickable `?` Buttons**: Click any circular `?` button next to a section header or control to open a structured tip popup with bulleted tips, live shortcut keycap pills, and a direct link to **Help and Docs**.
* **Global `F1` Lookup**: Press `F1` in any window to show a contextual tip popup for the hovered or focused control. If no specific control hint is attached, PyToNingans opens **Help and Docs** directly to the matching guide for that window.

---

## Quick Control Panel Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+P` | Pause or resume the simulation |
| `Ctrl+M` | Mute or unmute all application audio |
| `Ctrl+,` | Open **Application Settings** |
| `Esc` | Cancel active placement, region selection, or grabbed entity |
| `F1` | Show a contextual tip popup or open **Help and Docs** |

All shortcuts can be customized, filtered on an interactive keyboard map, or reset in [**Settings → Keybinds**](../user-guide/settings.md#keybinds-tab).
