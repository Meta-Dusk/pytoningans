# Settings & Developer Tools

The **Application Settings** dialog provides a centralized, categorized control hub for personalizing your desktop experience, configuring boundaries, and accessing developer tools.

---

## Dialog Layout & Navigation

The settings window :smile:

![PyToNingans App Settings](../assets/images/pyto_app_settings.png)

*Note: Screenshot from an earlier version (v0.8.6) — pending updated capture.*

* **Fixed Initial Size & Per-Tab Scrolling**: The dialog opens at a comfortable fixed size so switching between tabs never unexpectedly resizes the window. Tabs with more controls scroll smoothly without clipping inputs or action buttons.
* **Manual Resize Grip**: Drag the handle in the bottom-right corner to resize the dialog to your liking.

> The resize grip is present in most of the windows

---

### Profile Tab

* **Creator Profile**: Manage your local or cloud creator handle and account details.
* **Sign-In Options**: Authenticate with **Google OAuth**, **GitHub OAuth**, email/password, or continue with an offline creator profile (`@LocalCreator`).
* **Cloud Server Settings**: Configure a custom **Supabase Project URL** and **Publishable API Key** if you prefer hosting your own catalog database.

---

### Combat and Visuals Tab

* **Health Bar Display Mode**: Select between *Show On Damage Only*, *Always Visible*, or *Hidden*.
* **Auto-Hide Delay**: Set the timeout (1 to 15 seconds) before health bars fade after taking damage.
* **Floating Damage Numbers**: Toggle popup damage counters on hit.
* **Damage Impact Shake**: Toggle health bar shaking on impacts.
* **Show HP Values**: Toggle numeric `HP / Max HP` text within the bar.
* **Desktop Window Physics**: Toggle solid collision on desktop window title bars.
* **Window Collision Mode**: Choose between *Accurate* (clipped hitboxes reflecting occlusion) or *Unoccluded Only*.
* **Enable Taskbar Physics**: Let entities interact with and get pushed upward by the desktop taskbar.
* **Particles in Front of UI**: Control whether particles render above UI elements or behind them.

> Spawning placement options (**Avoid Desktop Windows** and **Spawn Boundary Area**) are configured directly in **Control Panel → Spawn**.

---

### Developer Tab

Checking **Enable Developer Mode** unlocks diagnostic testing capabilities:

* **Mod Browser Debug Menu**: Adds a `Debug` menu to the Community Mod Browser top bar.
* **Show FPS / System Stats Overlay**: Displays a frameless FPS and entity-count overlay that can be dragged freely across monitors. Right-click the overlay to hide it — the settings checkbox stays automatically in sync.
* **Save Console Logs to File**: Saves timestamped session logs to `Documents/PyToNingans/logs/`.
* **Max Kept Session Logs**: Sets how many archived session log files (`1`–`100`) are retained on disk.
* **Logs Storage & Clearing**: Shows live counts and disk sizes for session and crash logs, with separate **Clear Session Logs** and **Clear Crash Logs** buttons.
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
