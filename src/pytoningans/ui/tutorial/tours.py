"""Declarative guided tour definitions covering all 7 major PyToNingans windows."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QScrollArea, QTabWidget, QWidget
from shiboken6 import isValid

from .models import TourDefinition, TourId, TourStep


def ensure_widget_visible(widget: QWidget) -> None:
    """Scrolls any enclosing `QScrollArea` so `widget` is visible for spotlighting."""
    cur: Optional[QWidget] = widget.parentWidget()
    while cur is not None and isValid(cur):
        if isinstance(cur, QScrollArea):
            cur.ensureWidgetVisible(widget, 16, 24)
        cur = cur.parentWidget()


def _attr_widget(win: QWidget, *path: str) -> Optional[QWidget]:
    cur: object = win
    for part in path:
        if cur is None:
            return None
        cur = getattr(cur, part, None)
    if isinstance(cur, QWidget) and isValid(cur):
        return cur
    return None


def _select_tab_attr(win: QWidget, attr_name: str, index: int) -> None:
    tabs: object = getattr(win, attr_name, None)
    if isinstance(tabs, QTabWidget) and isValid(tabs) and 0 <= index < tabs.count():
        tabs.setCurrentIndex(index)


def _select_settings_tab(win: QWidget, index: int) -> None:
    setter: object = getattr(win, "set_tab", None)
    if callable(setter):
        setter(index)
        return
    _select_tab_attr(win, "tabs", index)


def _summary_strip(win: QWidget) -> Optional[QWidget]:
    lbl: Optional[QWidget] = _attr_widget(win, "strip_alive_lbl")
    if lbl is not None and lbl.parentWidget() is not None:
        return lbl.parentWidget()
    return lbl


def _build_control_panel_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.CONTROL_PANEL,
        title="Control Panel Tour",
        subtitle="Spawning, live controls, quick mute, tools menu, and tips",
        help_topic="builtin:quickstart",
        steps=(
            TourStep(
                step_id="cp_summary_strip",
                title="Live Status Strip",
                body=(
                    "Track active alive, dead, structure, and item counts at a glance. "
                    "Use the speaker button to mute quickly (right-click for more audio "
                    "actions) or pause the simulation anytime."
                ),
                target_getter=_summary_strip,
                tips=("Right-click speaker icon for Stop All Sounds",),
            ),
            TourStep(
                step_id="cp_mod_selector",
                title="Choose a Mod or Pack",
                body=(
                    "Click Browse to open the searchable mod picker, preview sprites "
                    "and tags, or click the refresh icon to rescan your "
                    "local mods folder."
                ),
                target_getter=lambda w: _attr_widget(
                    w, "spawn_panel", "mod_selector_frame"
                ),
                prepare=lambda w: _select_tab_attr(w, "tabs", 0),
                tips=("Supports Entities, Structures & Items",),
            ),
            TourStep(
                step_id="cp_spawn_area",
                title="Spawn Area and Window Avoidance",
                body=(
                    "Choose whether new objects appear across Full Screen, Ground Level, "
                    "Sky, or a Custom Region. Toggle 'Avoid Desktop Windows' to prevent "
                    "objects from spawning inside open apps."
                ),
                target_getter=lambda w: _attr_widget(w, "spawn_panel", "area_combo"),
                prepare=lambda w: _select_tab_attr(w, "tabs", 0),
            ),
            TourStep(
                step_id="cp_spawn_actions",
                title="Spawn Random or Place with Cursor",
                body=(
                    "Set a count and click {ui:Spawn Random}, or pick "
                    "{ui:Place with Cursor} to drop objects exactly where you "
                    "click on the desktop."
                ),
                target_getter=lambda w: _attr_widget(w, "spawn_panel", "place_btn"),
                prepare=lambda w: _select_tab_attr(w, "tabs", 0),
                tips=("{key:global.cancel_interactive}", "Cancels placement mode"),
            ),
            TourStep(
                step_id="cp_live_controls",
                title="Live Controls and Time Speed",
                body=(
                    "Revive, kill, or clear active objects, adjust simulation speed "
                    "(0.25x - 2x), single-step while paused, or stop all playing sounds."
                ),
                target_getter=lambda w: _attr_widget(w, "live_controls_panel"),
                prepare=lambda w: _select_tab_attr(w, "tabs", 1),
                tips=("Great for testing physics & audio",),
            ),
            TourStep(
                step_id="cp_tools_menu",
                title="Tools Menu",
                body=(
                    "Open Mod Browser, Manage Mods, Mod Settings, Application Settings, "
                    "App Updates, Help & Docs, Interactive Tutorials, Light/Dark theme "
                    "switching, and Shutdown right from here."
                ),
                target_getter=lambda w: _attr_widget(w, "menu_btn"),
                prepare=lambda w: _select_tab_attr(w, "tabs", 0),
            ),
            TourStep(
                step_id="cp_notifications_tips",
                title="Notifications and Instant Tips",
                body=(
                    "The bell alerts you to updates, mod warnings, and system notices. "
                    "Click any {ui:?} button for structured tip popups, or press "
                    "{key:global.context_hint} anywhere to inspect the hovered control "
                    "or open {ui:Help & Docs}."
                ),
                target_getter=lambda w: _attr_widget(w, "notification_indicator"),
                tips=("{key:global.context_hint}", "Right-click X to Shut Down"),
            ),
        ),
    )


def _build_mod_manager_hub_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.MOD_MANAGER_HUB,
        title="Mod Manager Hub Tour",
        subtitle="Organizing mods, modpacks, collections, and bulk tools",
        help_topic="builtin:mod_manager",
        steps=(
            TourStep(
                step_id="hub_catalog",
                title="Searchable Mod Catalog",
                body=(
                    "Browse every installed mod and modpack in a flat or folder-grouped "
                    "view. Search, sort, and double-click any mod to open it "
                    "in Mod Editor."
                ),
                target_getter=lambda w: _attr_widget(w, "catalog_table"),
                tips=("Double-click to edit", "Right-click for power menu"),
            ),
            TourStep(
                step_id="hub_preview",
                title="Live Preview Card",
                body=(
                    "Inspect the selected mod or pack's sprite preview, type badge, "
                    "version status, and dependency warnings before editing or spawning."
                ),
                target_getter=lambda w: _attr_widget(w, "preview_card"),
            ),
            TourStep(
                step_id="hub_selected_actions",
                title="Selected Mod Actions",
                body=(
                    "Edit, rename, enable/disable, or delete the selected mod or modpack. "
                    "Disabling a pack or dependency updates dependent mods safely."
                ),
                target_getter=lambda w: _attr_widget(w, "edit_btn"),
            ),
            TourStep(
                step_id="hub_library",
                title="Library and Creation Tools",
                body=(
                    "Jump to the Online Mod Browser, manage curated Collections, launch "
                    "the Sprite Editor, create a New Mod, or import a .zip package."
                ),
                target_getter=lambda w: _attr_widget(w, "browser_btn"),
                tips=("Zip imports include safety checks",),
            ),
            TourStep(
                step_id="hub_bulk",
                title="Bulk Enable, Disable and Upgrades",
                body=(
                    "Toggle your entire library in one click, or run Force Upgrade Outdated "
                    "to re-save older mod configs to the latest schema."
                ),
                target_getter=lambda w: _attr_widget(w, "enable_all_btn"),
            ),
            TourStep(
                step_id="hub_folder",
                title="Mods Folder and Power Menu",
                body=(
                    "Open your local mods directory in File Explorer, or right-click any "
                    "row for Inspect, Export, Collections, and Open in VS Code options."
                ),
                target_getter=lambda w: _attr_widget(w, "open_mods_folder_btn"),
            ),
        ),
    )


def _build_mod_editor_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.MOD_EDITOR,
        title="Mod Editor Tour",
        subtitle="Sprite preview, slicing, hitboxes, dialogue, audio, and saving",
        help_topic="builtin:mod_editor",
        steps=(
            TourStep(
                step_id="ed_header",
                title="Active Mod and Unsaved Indicator",
                body=(
                    "See which mod or modpack you are editing, switch quickly back to "
                    "the Hub, and watch for the Unsaved badge (plus * in the title) "
                    "whenever changes are pending."
                ),
                target_getter=lambda w: _attr_widget(w, "switch_mod_btn"),
                tips=("Prompts Save / Discard / Cancel on close",),
            ),
            TourStep(
                step_id="ed_preview",
                title="Live Sprite Viewer",
                body=(
                    "Preview animations in real time with zoom, scroll, middle-drag pan, "
                    "and Expand. Switch to Manual Mode to scrub individual frames."
                ),
                target_getter=lambda w: _attr_widget(w, "anim_sys", "preview_panel"),
                tips=("Drag bar below preview to resize",),
            ),
            TourStep(
                step_id="ed_sheet_btns",
                title="Sprite Sheet Actions",
                body=(
                    "Replace or resize the active sprite sheet, or launch the dedicated "
                    "Sprite Editor directly with this mod preloaded."
                ),
                target_getter=lambda w: _attr_widget(w, "open_sprite_editor_btn"),
            ),
            TourStep(
                step_id="ed_general",
                title="General Configuration",
                body=(
                    "Edit the Display Name, random Instance Names pool, searchable tags, "
                    "required/optional dependencies, and modpack controller links."
                ),
                target_getter=lambda w: _attr_widget(w, "category_tabs"),
                prepare=lambda w: _select_tab_attr(w, "category_tabs", 0),
            ),
            TourStep(
                step_id="ed_animations",
                title="Animations and State Mapping",
                body=(
                    "Configure grid columns and rows, slice animations cleanly, and map "
                    "each entity state to its corresponding animation clip."
                ),
                target_getter=lambda w: _attr_widget(w, "category_tabs"),
                prepare=lambda w: _select_tab_attr(w, "category_tabs", 1),
            ),
            TourStep(
                step_id="ed_physics",
                title="Physics, Anchors and Hitboxes",
                body=(
                    "Adjust anchors, collision hitboxes, attack frames, and "
                    "extra hitboxes with live interactive overlays drawn directly on "
                    "the sprite viewer."
                ),
                target_getter=lambda w: _attr_widget(w, "category_tabs"),
                prepare=lambda w: _select_tab_attr(w, "category_tabs", 2),
                tips=("Copy & paste physics between frames",),
            ),
            TourStep(
                step_id="ed_behavior_save",
                title="Behavior, Dialogue, Audio and Save",
                body=(
                    "Tune stats, Lua/Python hooks, Dialogue ({key:dialogue.group_tag} "
                    "for grouping tags), and Sound Effects with weights and looping. "
                    "Click {ui:Save config.json} or {ui:Publish / Export} when ready."
                ),
                target_getter=lambda w: _attr_widget(w, "save_btn"),
                prepare=lambda w: _select_tab_attr(w, "category_tabs", 3),
                tips=("{key:dialogue.group_tag}", "{tag:<g>...</g>}"),
            ),
        ),
    )


def _build_sprite_editor_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.SPRITE_EDITOR,
        title="Sprite Editor Tour",
        subtitle="Pixel drawing, sheet combining, resizing, and mod saving",
        help_topic="builtin:mod_editor",
        steps=(
            TourStep(
                step_id="se_canvas",
                title="Interactive Sprite Canvas",
                body=(
                    "Inspect and paint sprite sheets at crisp zoom levels. Use the "
                    "scroll wheel to zoom and hold the middle mouse button to pan."
                ),
                target_getter=lambda w: _attr_widget(w, "canvas"),
                tips=("Scroll to zoom", "Middle-drag to pan"),
            ),
            TourStep(
                step_id="se_header",
                title="Undo, Redo and Zoom Controls",
                body=(
                    "Every draw stroke and sheet transform supports Undo/Redo. Use "
                    "the zoom dropdown or {ui:Fit} button to frame your sheet quickly."
                ),
                target_getter=lambda w: _attr_widget(w, "undo_btn"),
                tips=("{key:sprite.undo}", "{key:sprite.redo}"),
            ),
            TourStep(
                step_id="se_draw",
                title="Per-Pixel Draw Tab",
                body=(
                    "Paint with Pencil, Eraser, Bucket, Eyedropper, Line, and Rectangle "
                    "tools, manage swatches, or isolate a single animation cell safely."
                ),
                target_getter=lambda w: _attr_widget(w, "right_tabs"),
                prepare=lambda w: _select_tab_attr(w, "right_tabs", 0),
                tips=(
                    "{key:sprite.tool_pencil}",
                    "{key:sprite.tool_eraser}",
                    "{key:sprite.swap_colors}",
                ),
            ),
            TourStep(
                step_id="se_combine",
                title="Combine Sheets Tab",
                body=(
                    "Stitch multiple PNG sprite strips or animation rows together into "
                    "one unified sheet without leaving PyToNingans."
                ),
                target_getter=lambda w: _attr_widget(w, "right_tabs"),
                prepare=lambda w: _select_tab_attr(w, "right_tabs", 1),
            ),
            TourStep(
                step_id="se_tools",
                title="Sheet Tools Tab",
                body=(
                    "Update grid columns/rows, toggle cell labels, resize with crisp "
                    "Nearest-Neighbor scaling, auto-trim borders, flip frames, or bake "
                    "crop and stride settings."
                ),
                target_getter=lambda w: _attr_widget(w, "right_tabs"),
                prepare=lambda w: _select_tab_attr(w, "right_tabs", 2),
            ),
            TourStep(
                step_id="se_io",
                title="Import, Export and Save to Mod",
                body=(
                    "Import or export standalone PNG files anytime, revert unsaved "
                    "edits, or click Save to Mod to update the active mod's "
                    "sprite sheet directly."
                ),
                target_getter=lambda w: _attr_widget(w, "export_btn"),
            ),
        ),
    )


def _build_mod_browser_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.MOD_BROWSER,
        title="Mod Browser Tour",
        subtitle="Offline-first mode, filtering, collections, and publishing",
        help_topic="builtin:mod_manager",
        steps=(
            TourStep(
                step_id="mb_cloud",
                title="Offline-First and Cloud Sync",
                body=(
                    "Browse cached and local mods offline by default. Toggle this pill "
                    "to connect to the online community catalog whenever you want."
                ),
                target_getter=lambda w: _attr_widget(w, "cloud_btn"),
                tips=("Offline-first by default",),
            ),
            TourStep(
                step_id="mb_publish",
                title="Account, Collections and Publishing",
                body=(
                    "Sign in to sync ratings and your creator profile, browse curated "
                    "community Collections, or publish your own GitHub-hosted mod."
                ),
                target_getter=lambda w: _attr_widget(w, "publish_btn"),
            ),
            TourStep(
                step_id="mb_filters",
                title="Search and Filters",
                body=(
                    "Filter community mods by keyword, entity type, modpack status, "
                    "tags, and sort order to find content quickly."
                ),
                target_getter=lambda w: _attr_widget(w, "filter_bar"),
            ),
            TourStep(
                step_id="mb_cards",
                title="Catalog Cards and Safe Installs",
                body=(
                    "Review security scan badges, ratings, dependencies, and pack "
                    "contents before installing or updating mods directly into "
                    "your workspace."
                ),
                target_getter=lambda w: _attr_widget(w, "scroll_area"),
            ),
        ),
    )


def _build_settings_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.SETTINGS,
        title="Application Settings Tour",
        subtitle="Profile, combat physics, graphics, audio, dev tools, and updates",
        help_topic="builtin:physics_limits",
        steps=(
            TourStep(
                step_id="st_profile",
                title="Creator Profile",
                body=(
                    "Set your creator handle, bio, and avatar used when authoring or "
                    "publishing mods, and manage optional cloud sign-in."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 0),
            ),
            TourStep(
                step_id="st_combat",
                title="Combat and Desktop Physics",
                body=(
                    "Customize health bar visibility, floating damage numbers, impact "
                    "shake, desktop window collision accuracy, and taskbar physics."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 1),
            ),
            TourStep(
                step_id="st_graphics",
                title="Graphics, Caps and Benchmark",
                body=(
                    "Control startup/shutdown and UI animations, per-type spawn limits, "
                    "startup menu preloading, Smart Hardware Acceleration, and run the "
                    "isolated System Performance Benchmark."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 2),
                tips=("Run Benchmark for tailored caps",),
            ),
            TourStep(
                step_id="st_audio",
                title="Optional Audio Engine",
                body=(
                    "Enable or disable QtMultimedia completely, toggle UI click sounds, "
                    "balance independent mixer channels, adjust max voices, and preview "
                    "built-in system chimes."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 3),
            ),
            TourStep(
                step_id="st_keybinds",
                title="Customizable Keybinds",
                body=(
                    "Rebind shortcuts across every scope, spot conflicts highlighted "
                    "in red, and click keys on the interactive visual keyboard map "
                    "to filter actions. Hint popups and {ui:Help & Docs} update live."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 4),
                tips=("{menu:Settings > Keybinds}", "{key:global.context_hint}"),
            ),
            TourStep(
                step_id="st_developer",
                title="Developer Tools and Stats Overlay",
                body=(
                    "Unlock Developer Console, enable the compact or verbose FPS/TPS "
                    "stats overlay, manage session logs, clear caches, and toggle the "
                    "title bar screenshot button."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 5),
            ),
            TourStep(
                step_id="st_updates",
                title="Discord and Updates",
                body=(
                    "Configure optional Discord Rich Presence in the Discord tab and "
                    "opt-in GitHub Releases update checks here."
                ),
                target_getter=lambda w: _attr_widget(w, "tabs"),
                prepare=lambda w: _select_settings_tab(w, 7),
                tips=("Use Interactive Tours button below anytime",),
            ),
        ),
    )


def _build_mod_settings_tour() -> TourDefinition:
    return TourDefinition(
        tour_id=TourId.MOD_SETTINGS,
        title="Mod Settings Tour",
        subtitle="Custom settings panels registered by active mods and modpacks",
        help_topic="builtin:mod_manager",
        steps=(
            TourStep(
                step_id="ms_list",
                title="Registered Mod Panels",
                body=(
                    "Select any active mod or modpack in this list to view custom "
                    "configuration panels and actions provided by its scripts."
                ),
                target_getter=lambda w: _attr_widget(w, "panel_list"),
            ),
            TourStep(
                step_id="ms_content",
                title="Custom Mod Controls",
                body=(
                    "Mod-specific sliders, toggles, and action buttons render here "
                    "automatically using the PyToNingans UI API."
                ),
                target_getter=lambda w: _attr_widget(w, "content_container", "widget"),
            ),
            TourStep(
                step_id="ms_refresh",
                title="Refresh Panels",
                body=(
                    "Click Refresh after enabling, disabling, or editing a modpack "
                    "script to rebuild the list of registered panels."
                ),
                target_getter=lambda w: _attr_widget(w, "refresh_btn"),
            ),
        ),
    )


_ALL_TOURS: tuple[TourDefinition, ...] = (
    _build_control_panel_tour(),
    _build_mod_manager_hub_tour(),
    _build_mod_editor_tour(),
    _build_sprite_editor_tour(),
    _build_mod_browser_tour(),
    _build_settings_tour(),
    _build_mod_settings_tour(),
)
_TOURS_BY_ID: dict[TourId, TourDefinition] = {
    tour.tour_id: tour for tour in _ALL_TOURS
}


def get_tour_definition(tour_id: TourId) -> TourDefinition:
    """Returns the `TourDefinition` for `tour_id`."""
    return _TOURS_BY_ID[tour_id]


def list_all_tours() -> tuple[TourDefinition, ...]:
    """Returns all registered interactive tours in presentation order."""
    return _ALL_TOURS
