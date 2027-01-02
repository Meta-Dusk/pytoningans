# Mod Architecture & Configuration

PyToNingans is built from the ground up for modding. Each entity is a self-contained :material-folder: directory
containing its :material-code-json: configuration, :material-image: spritesheet, and
:simple-python: optional behavior script.

---

## Mod Directory Structure

A standalone entity mod is organized as follows:

```text
mods/
└── my_cool_character/
    ├── animations.py (auto-generated)
    ├── behavior.py (optional)
    ├── config.json
    ├── sprite_sheet.png
    └── sounds/ (optional)
        └── hello.wav
```

> Do note that the file names below needs to be exactly the same!

=== ":material-code-json: `config.json`"
    This contains the main manifest, stats, and animation definitions.
    It's best to not modify this manually, as the app auto-generates this via the **Mod Editor**.

=== ":material-image: `sprite_sheet.png`"
    Grid of character animation frames. Do note that you can edit how the app renders your sprites
    in the **Mod Editor**.

=== ":simple-python: `behavior.py`"
    Custom entity behavior. You can easily create one by clicking the **Create...** action button
    found in the **Behavior ... Options** dropdown section in the **Mod Editor**. For more details on this,
    you can refer to the **Creating Custom Behaviors** section found in the **Modding** category of the
    documentation!

=== ":simple-python: `animations.py`"
    Auto-generated helper containing `Animations`, `Triggers`, and `Hitboxes` `StrEnum` classes
    matching the animations, frame triggers, and tagged hitboxes defined for this mod. Do not edit
    this file manually; it is regenerated when saving in the **Mod Editor**.

---

## The `config.json` Manifest

Below is a simplified example matching the current schema (`v14`):

```json
{
  "name": "Bouncing Slime Knight",
  "entity_type": "entity",
  "is_static": false,
  "tags": ["friendly"],
  "dependencies": ["basketball_stuff>=1.0.0"],
  "optional_dependencies": ["festivities~=1.0"],
  "version": 14,
  "app_version": "0.18.0",
  "columns": 4,
  "rows": 4,
  "scale": 1.0,
  "smooth_scaling": false,
  "behavior_script": "",
  "behavior": {
    "type": "neutral",
    "can_drag": true,
    "rotate_on_drag": true,
    "drag_rotation_angle": 22.0,
    "rotate_hitboxes": false,
    "rotate_flying_hitboxes": false,
    "bounciness": 0.4,
    "can_roll": false,
    "slipperiness": 0.0,
    "solid_collision": false,
    "allow_wall_climb": true,
    "repeatable_use": false,
    "min_fall_distance": 32,
    "max_health": 100,
    "attack_damage": 10,
    "attack_range": 50,
    "move_speed": 2.0,
    "fade_in_on_spawn": false,
    "instance_names": []
  },
  "animations": {
    "idle": {
      "row": 0,
      "start_frame": 0,
      "end_frame": 3
    }
  },
  "state_animations": {
    "idle": "idle"
  },
  "sounds": {
    "spawn_chime": {
      "files": ["sounds/hello.wav", "sounds/rare_hello.ogg"],
      "weights": [10.0, 1.0],
      "volume": 0.9,
      "cooldown_ms": 80,
      "loop": false,
      "allow_overlap": true,
      "playback_rate": 1.0,
      "playback_rate_variance": 0.05
    }
  },
  "sound_mappings": {
    "spawn": "spawn_chime"
  }
}
```

---

## Config & App Versioning

PyToNingans tracks compatibility with both the numeric config schema (`version`, defined by
`CURRENT_CONFIG_VERSION = 14`) and the target app version (`app_version`, e.g. `"0.18.0"`).

* If a mod or modpack targets an older schema or lacks `app_version`, the app flags it with an
  outdated/legacy warning badge.
* For **modpacks**, effective compatibility is derived from their sub-mods — if all sub-mods are
  up to date, the pack is treated as up to date.
* You can upgrade legacy manifests non-destructively via **Mod Browser → Publish Mod/Pack →
  Prepare / Upgrade**.

---

## Notable Runtime and API Config Features

### Physics, Drag, and Behavior Fields

* `bounciness` (`0.0`–`1.0`): Restitution factor for rebounds off floors, windows, and screen edges.
* `can_roll` & `slipperiness` (`0.0`–`1.0`): Enables rolling motion with a decaying `ROLLING` state (ideal for balls and round items).
* `rotate_on_drag` & `drag_rotation_angle`: Tilts entities dynamically based on where you grabbed them while dragging.
* `rotate_hitboxes` & `rotate_flying_hitboxes`: Enables Oriented Bounding Box (OBB) collision matching visual rotation.
* `min_fall_distance`: Vertical drop distance (default `32` px) before living entities enter the falling state.
* `solid_collision`: Marks structures or entities as solid obstacles that block/support others.
* `allow_wall_climb`: Toggle on solid structures to control whether wall*climbing entities can climb them.
* `repeatable_use`: For items; when enabled, a `used` animation returns to `idle`/`held` instead of staying consumed.
* `fade_in_on_spawn`: Fades the entity in smoothly when spawned.
* `instance_names`: Optional pool of random display names assigned on spawn.
* `BehaviorType.BERSERK`: Hostile disposition that attacks **all** living entities, including other instances of the same mod.

### Multiple, Tagged, and Shaped Hitboxes (`extra_hitboxes`)

Animations and individual frames can attach additional compound `"body"` / `"attack"` shapes as well as
custom named hitbox tags (for example, `"hoop"` or `"shield"`). Each hitbox supports either
`HitboxShapeKind.RECT` (rectangular) or `HitboxShapeKind.ELLIPSE` (elliptical/circular). All discovered
tags are exposed in the mod's auto-generated `animations.py` under `Hitboxes`.

### Tag Context System

Tags describe both built-in engine behaviors and custom modpack semantics:

* **Built-in Engine Tags**:
  * `consumable` *(item)*: Automatically calls `item.use()` on collision with a living entity (unless suppressed by `on_collision()`).
  * `healing` *(item)*: Combined with `consumable`, injured living entities (< 50% HP) actively seek and consume the item for +25 HP.
* **Preset Tags**: Common semantic tags such as `food`, `potion`, `weapon`, `armor`, `currency`, `key`, `boss`, `friendly`, `hostile`, `portal`, `interactable`, and `collectible`.
* **Custom Modpack Tags**: Modpacks can document their own tags via `BaseModPack.get_tag_contexts()` (returning `list[TagContext]`). The Mod Editor displays these descriptions and automatically flags conflicts with engine tags or other modpacks.

### Per-Frame Animation Triggers (`triggers`)

Frames can emit named trigger events handled via `on_animation_trigger(...)` or `bind_animation_trigger(...)`,
exposed under `Triggers` in `animations.py`.

### Grouped Dialogue Tags

Wrap kaomoji or phrases in `<g>...</g>` or `<nobr>...</nobr>` inside dialogue strings to prevent mid-token
line breaks in speech bubbles (for example, `<g>φ(゜▽゜*)♪</g>`).

### Mod Sound Effects & Audio Hooks (`sounds` & `sound_mappings`)

Mods can declare reusable audio definitions under `sounds` and bind them to built-in lifecycle hooks
under `sound_mappings` (or trigger them directly from `behavior.py` / `pack.py`):

* **Supported Formats**: `.wav` *(recommended for lowest latency)*, `.ogg`, `.mp3`, and `.flac`.
* **Built-In `ModSoundEvent` Hooks**: `spawn`, `click`, `drag`, `interact`, `attack`, `hurt`, `death`,
  `revive`, `use`, `pickup`, `drop`, and `bounce`.
* **Per-Sound Options**:
  * `files`: One or more relative audio paths inside the mod folder.
  * `weights`: Relative random-selection weights aligned with `files` (e.g. `[10.0, 1.0]` makes the first file 10× more likely).
  * `volume` (`0.0`–`1.0`) and `cooldown_ms` (`0`–`60000`).
  * `loop`: Loops playback via the **Music** mixer channel.
  * `allow_overlap`: When `true`, repeated triggers layer overlapping voices; when `false`, playback restarts cleanly.
  * `playback_rate` (`0.25`–`2.50`) and `playback_rate_variance` (`0.0`–`0.50`) for pitch/speed variety.
* **Script Usage**: Call `entity.play_sound("spawn_chime")` (or a relative path like `"sounds/custom.wav"`),
  `entity.stop_sounds()`, or use `world.audio` (`IAudioManager`) for direct playback control.

### Mod Editor & Mod Manager Hub

* The **Mod Editor** organizes editing into 4 tabs (**General**, **Animations**, **Physics**, and **Behavior and Scripts**).
  * **Live Preview & Frame Readout**: Switch seamlessly between Live Mode (with real-time frame/FPS readout) and Manual Mode stopped on the exact same frame.
  * **Grouped State → Animation Mapping**: Clean collapsible state mapping inside **Animations**.
  * **Reworked Dialogue Editor**: Includes `<g>...</g>` grouping tags (`Ctrl+G` / `Ctrl+Shift+G`), live wrapping preview, and offline preset window triggers.
  * **Sound Effects Panel**: Declare sounds, bind `ModSoundEvent` hooks, tweak weights/speed/loop/overlap, and test with the unified seekable audio preview bar.
  * **Unsaved-Changes Tracking**: Displays `*` in the window title and an `Unsaved` pill badge, prompting **Save / Discard / Cancel** before closing or switching mods.
* The **Mod Manager Hub** lets you **enable or disable** installed mods (plus **Enable All** / **Disable All** bulk actions), **transfer** standalone mods into or out of modpacks, browse icon-tagged right-click context menus, and displays a smooth loading screen while scanning large libraries.

### Sprite Editor

Open the dedicated **Sprite Editor** from the **Mod Editor** or **Mod Manager Hub** to build and touch up sprite sheets:

* **Combine Sheets**: Stitch multiple strip or frame PNGs into a single sprite sheet grid.
* **Sheet Tools**: Resize with *Nearest-Neighbor* (crisp pixel art) or *Bilinear* resampling, auto-trim empty borders, pad/crop cell canvases, flip horizontally or vertically, and bake mod crop and stride values.
* **Per-Pixel Drawing**: Draw directly on frames with **Pencil** (`B`), **Eraser** (`E`), **Fill Bucket** (`G`), **Color Picker** (`I`), **Line** (`L`), **Rectangle** (`R`), and **Swap Colors** (`X`). Supports cell isolation mode, 20-step Undo/Redo (`Ctrl+Z` / `Ctrl+Y`), middle-mouse panning, and scroll-wheel zooming. All shortcuts are customizable in **Settings → Keybinds**.

### Force Upgrading Configs

To migrate legacy mod or modpack configurations without opening every entity in the Mod Editor:

* Right-click a **mod** and choose **Force Upgrade Config**.
* Right-click a **modpack** (or empty space inside a pack) and choose **Force Upgrade Pack Configs**.
* Click **Force Upgrade Outdated** in the **Library** section (or right-click empty space) to batch-upgrade every outdated standalone mod and modpack.

Force upgrading runs the same schema migration and `animations.py` regeneration pipeline as opening and saving in the Mod Editor, while skipping Python behavior script execution (`behavior.py` / `pack.py`) and preserving standalone metadata keys (`mod_version`, `author`, `description`).
