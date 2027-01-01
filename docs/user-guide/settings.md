# Settings & Developer Tools

The **Application Settings** dialog provides a centralized, categorized control hub for personalizing your desktop experience, configuring boundaries, and accessing developer tools.

---

## Dialog Layout & Navigation

The settings window :smile:

![PyToNingans App Settings](../assets/images/app-settings.png)

* **Fixed Initial Size & Per-Tab Scrolling**: The dialog opens at a comfortable fixed size so switching between tabs never unexpectedly resizes the window. Tabs with more controls scroll smoothly without clipping inputs or action buttons.
* **Manual Resize Grip**: Drag the handle in the bottom-right corner to resize the dialog to your liking.

> The resize grip is present in most of the windows

---

### Profile Tab

* **Creator Profile**: Manage your local or cloud creator handle and account details.
* **Sign-In Options**: Authenticate with **Google OAuth**, **GitHub OAuth**, email/password, or continue with an offline creator profile (`@LocalCreator`).
* **Cloud Server Settings**: Configure a custom **Supabase Project URL** and **Publishable API Key** if you prefer hosting your own catalog database.

---

### Combat Tab

* **Health Bar Display Mode**: Select between *Show On Damage Only*, *Always Visible*, or *Hidden*.
* **Auto-Hide Delay**: Set the timeout (1 to 15 seconds) before health bars fade after taking damage.
* **Floating Damage Numbers**: Toggle popup damage counters on hit.
* **Damage Impact Shake**: Toggle health bar shaking on impacts.
* **Show HP Values**: Toggle numeric `HP / Max HP` text within the bar.
* **Desktop Window Physics**: Toggle solid collision on desktop window title bars.
* **Occlusion Mode**: Choose between *Accurate (Adjust for Partial Occlusion)* or *Unoccluded Windows Only*.
* **Entities React to Raising Taskbar**: Let entities interact with and get pushed upward by the desktop taskbar.

> Spawning placement options (**Avoid Desktop Windows** and **Spawn Boundary Area**) are configured directly in **Control Panel → Spawn**.

---

### Graphics Tab

* **Visual and UI Effects**:
  * **Render Particles in Front of UI Elements**: Control whether particles render above speech bubbles, health bars, and damage numbers, or behind them.
  * **Enable Startup Logo Animation**: Toggle the brief animated logo intro before the loading screen on launch (click anywhere to skip).
  * **Enable Shutdown Logo Animation**: Toggle the brief farewell logo splash while the shutdown chime finishes before exiting (click anywhere to skip).
  * **Enable UI Micro-Animations**: Toggle subtle press/release button squish feedback and dialog fade-in transitions.
* **Performance and Spawn Limits**:
  * **Max Living Entities / Max Structures / Max Items**: Per-type hard caps (`0` = Unlimited). When a cap is reached, spawning stops cleanly with a warning banner in the Control Panel.
  * **Maximize Menu Performance**: Preloads **Settings**, **Mod Settings**, **Mod Manager Hub**, **Mod Editor**, **Mod Browser**, and the **Mod Selector** on the startup loading screen so menus open instantly, paired with persistent mod-discovery and sprite-thumbnail caches.
* **Hardware Acceleration (High-Density Simulation)**:
  * **Acceleration Mode**: Choose between *Smart Auto (Kick in at High Load)*, *Disabled (Standard CPU Only)*, and *Always Active (Experimental)*. Everyday desktop loads stay lightest on CPU; *Smart Auto* engages the batched high-density pipeline (`SpatialHashGrid` and `BatchedParticleField`) only when active objects reach the threshold.
  * **Auto Threshold**: Configure how many total active entities, structures, items, and particles (`50`–`5000` objects) trigger *Smart Auto*.
  * **Detected Pipeline**: Live pill readout showing the detected pipeline capabilities on your system.
* **System Benchmark**:
  * **Run System Benchmark...**: Opens an isolated off-screen simulation test across `5–1000` synthetic entities (`5`, `20`, `50`, `200`, `500`, `1000`) without affecting active desktop entities, plus side-by-side **Standard vs. Accelerated** pipeline benchmarks (`500` entities with Spatial Hash and `1000` particles with Batched Field) with speedup factors. Classifies your system tier (`Ultra`, `High`, `Balanced`, or `Lite`) and offers one-click **Apply Recommended Settings**.

---

### Audio Tab

* **Audio Engine (Optional)**:
  * **Enable Optional Audio Engine**: Turn the lightweight audio engine on or off globally. Disabling releases all audio memory and skips initializing QtMultimedia.
  * **Mute All Audio**: Silence all audio immediately without unloading the engine.
  * **Enable UI Click Sounds**: Play subtle click feedback on buttons, checkboxes, tabs, dropdowns, and menu actions.
* **Volume Mixer**: Independent sliders for **Master Volume**, **System and UI Volume**, **Mod SFX Volume**, and **Music Volume**, plus **Max Simultaneous Voices** (`1`–`32`).
* **System Sound Previews**: Test buttons for **Startup**, **Shutdown**, **UI Click**, **Notification**, **Warning**, **Create**, **Edit / Save**, and **Delete** cues. These cues also play consistently across CRUD editors and Interactive Tutorials.
* **Audio Cache and Assets**: Live counter showing cached sounds, pooled voices, and estimated memory usage, with **Stop All Sounds**, **Clear Audio Cache**, and **Open Audio Folder** (`assets/audio`).

---

### Keybinds Tab

Customize application shortcuts across 4 scopes, inspect live conflicts, and filter actions visually:

* **Interactive Visual Keyboard Map**: A QWERTY + Function-row map highlighting keys as **Available**, **Bound**, or **Conflict**. Hover any key to see its bound actions and click a key to filter the list below.
* **Search, Scope Filter & Recording**: Filter by keyword or scope (*Global & Control Panel*, *Dialogue Editor*, *Sprite Editor*, *Mod Inspector*), then click any shortcut button and press your new key combination to record it.
* **Conflict Detection & Resolution**: Conflicting bindings show a red summary banner and highlighted badges. Assigning a conflicting chord opens a resolution dialog offering **Swap**, **Overwrite**, **Keep Both**, or **Cancel**.
* **Reset & Unbind**: Use per-action **Unbind** / **Reset** buttons or **Reset All Keybinds** to restore defaults.

#### Default Keyboard Shortcuts

| Scope | Default Shortcut | Action |
| :--- | :--- | :--- |
| Global & Control Panel | `F1` | Contextual Tip / Help *(app-wide)* |
| Global & Control Panel | `Ctrl+P` | Pause / Resume Simulation |
| Global & Control Panel | `Ctrl+M` | Mute / Unmute Audio |
| Global & Control Panel | `Ctrl+,` | Open Settings |
| Global & Control Panel | `Esc` | Cancel Placement / Grab |
| Dialogue Editor | `Ctrl+G` | Toggle Group Tag (`<g>`) |
| Dialogue Editor | `Ctrl+Shift+G` | Strip Group Tags |
| Dialogue Editor | `Ctrl+Enter` | Save Dialogue Line / Trigger |
| Dialogue Editor | `Delete` | Delete Selected Entry |
| Sprite Editor | `Ctrl+Z` | Undo Sprite Edit |
| Sprite Editor | `Ctrl+Y` | Redo Sprite Edit |
| Sprite Editor | `B` | Pencil Tool |
| Sprite Editor | `E` | Eraser Tool |
| Sprite Editor | `G` | Fill Bucket Tool |
| Sprite Editor | `I` | Color Picker Tool |
| Sprite Editor | `L` | Line Tool |
| Sprite Editor | `R` | Rectangle Tool |
| Sprite Editor | `X` | Swap Colors |
| Mod Inspector | `Ctrl+F` | Find in Code |

---

### Developer Tab

Checking **Enable Developer Mode** unlocks diagnostic testing capabilities:

* **Mod Browser Debug Menu**: Adds a `Debug` menu to the Community Mod Browser top bar.
* **Show FPS / System Stats Overlay**: Displays a frameless FPS and entity-count overlay that can be dragged freely across monitors. Right-click the overlay to toggle **Verbose System Stats** or hide it — the settings checkboxes stay automatically in sync.
  * **Verbose System Stats (TPS, per-type counts, particles, accel)**: Expands the overlay to display simulation TPS, living/dead entities, structures, items, particles, batched particles, emitters, and live Smart Acceleration status.
* **Save Console Logs to File**: Saves timestamped session logs to `Documents/PyToNingans/logs/`.
* **Max Kept Session Logs**: Sets how many archived session log files (`1`–`100`) are retained on disk.
* **Logs Storage & Clearing**: Shows live counts and disk sizes (scanned asynchronously off the UI thread) for session and crash logs, with separate **Clear Session Logs** and **Clear Crash Logs** buttons.
* **App Cache Storage & Clearing**: Displays disk usage (scanned asynchronously) across cached media/thumbnails, update installers, catalog metadata, and persistent startup mod-discovery and sprite-thumbnail caches, with a **Clear App Cache** button that preserves settings, mods, collections, logs, and your custom avatar.
* **Window Screenshot Tool**: Enable **Show Window Screenshot Button in Title Bar** to add a camera button to window title bars (auto-hides during capture; right-click for delayed capture, *Save As*, or *Copy*). Choose the default **Screenshot Action** (*Save PNG to Screenshots folder*, *Save PNG and copy to clipboard*, *Copy to clipboard only*, or *Always ask where to save*) and jump straight to `Documents/PyToNingans/screenshots` with **Open Folder**.
* **Open Developer Console**: Opens the in-app timestamped log viewer and interactive command console.
* **Load Demo / Seed Catalog**: Injects built-in sample demo mods into your local catalog cache for offline testing.
* **Clear Catalog Cache**: Wipes local catalog items to test empty state handling.
* **Quick Folder Access**: One-click shortcuts to open the **App Data Folder**, **Local Assets Folder**, **Mods Folder in VS Code**, and **Logs Folder**.
* **Update / Reset Mods API**: Shows the installed local `api/` version alongside the app version and restores a clean copy of the bundled modding API.

---

### Discord Tab

* **Enable Discord Rich Presence**: Off by default (offline-first). When enabled, displays your PyToNingans activity on your Discord profile via local IPC.
* **Live Status & Retry Connection**: Shows the current connection state. If Discord isn't running, the app won't retry in the background until you click **Retry Connection**.
* **Application Client ID**: Optional custom Discord Application Client ID override.

---

### Updates Tab

* **Check for stable updates on startup**: Off by default (offline-first). When enabled, checks GitHub Releases once after launch (ignoring drafts and pre-releases).
* **Skipped Version**: Shows any version you chose to skip and lets you clear it to re-enable notifications.
* **Check for Updates Now / Open Releases Page**: Manually check GitHub or open the Releases page in your browser.

---

## Developer Console, Logging & Notifications

### In-App Developer Console

Open the **Developer Console** from **Control Panel → Menu → Developer Console** or **Settings → Developer**. It provides:

* Timestamped live log output with level filtering.
* Live command syntax hints and `Tab` autocomplete.
* Command history navigation.

#### Built-In Console Commands

| Command | Description |
| :--- | :--- |
| `help [command]` | List commands or show help for one command. |
| `status` | Show active world, entity, FPS, debug, and log file status. |
| `list [entities\|items\|structures\|mods\|packs]` | List active objects, installed mods, or loaded packs. |
| `spawn <mod_id> [count]` | Spawn 1 to 20 instances of a mod. |
| `clear [all\|entities\|items\|structures]` | Remove entities, items, structures, or all active objects. |
| `killall` | Kill all living entities. |
| `reviveall` | Revive all dead entities. |
| `fps [on\|off]` | Toggle or set the FPS overlay. |
| `debug [on\|off]` | Toggle or set Developer Mode. |
| `timescale [0.1..3.0]` | Get or set the simulation speed multiplier. |
| `pause` | Toggle pausing simulation ticks. |
| `reload` | Clear caches and rescan available mods. |
| `logs` | Print the logs folder and active log path. |
| `echo <message>` | Print a message back to the console. |
| `cls` | Clear the Developer Console output view. |
| `exit` | Close the Developer Console window. |
| `quit` | Close PyToNingans cleanly. |

### Log Files

When file logging is enabled, logs are written under `Documents/PyToNingans/logs/`:

* **`latest.log`**: The current (or most recent) session log.
* **Archived session logs**: Automatically rotated according to **Max Kept Session Logs**.
* **`crash_YYYY-MM-DD_HH-MM-SS.log`**: Saved separately for unhandled crashes so they aren't lost during routine session cleanup.

### Title-Bar Notification Indicator

The **Notification Bell** in the Control Panel title bar tracks warnings and errors in real time with separate severity counts. Click it to open the Notification Viewer dialog and review recent messages without leaving the app.

---

## Built-In Help, Hints & Interactive Tutorials

Open the **Help and Docs** viewer anytime from **Control Panel → Menu → Help and Docs** or by pressing `F1`:

* **Clickable `?` Hint Popups & Global `F1`**: Click any circular `?` button next to a section header or control to inspect bulleted tips, live keycap chips, and deep links to **Help and Docs**, or press `F1` anywhere to look up the hovered or focused control.
* **Interactive Tutorials**: Spotlight-guided walkthroughs cover all 7 main windows (**Control Panel**, **Mod Manager Hub**, **Mod Editor**, **Sprite Editor**, **Mod Browser**, **Application Settings**, and **Mod Settings**). Replay them from any title-bar compass icon, **Control Panel → Menu → Interactive Tutorials**, **Settings**, or **Help and Docs**.
* **Always-Available Quick Help**: Curated guides covering quickstart steps, shortcuts, physics, mod management, the Mod Editor, the Sprite Editor, security audits, and troubleshooting are bundled directly inside the app and require no internet connection.
* **Optional Offline Documentation Bundle**: The full Markdown documentation (`Documents/PyToNingans/docs`) can be included during installation, downloaded or updated inside the Help viewer when online, or deleted anytime to free disk space.
