# Settings & Developer Tools

The **Application Settings** dialog provides a centralized, categorized control hub for personalizing your desktop experience, configuring boundaries, and accessing developer tools.

---

## Dialog Layout & Navigation

The settings window :smile:

![PyToNingans App Settings](../assets/images/pyto_app_settings.png)

* **Auto-Resizing & Scroll Protection**: The dialog dynamically auto-sizes based on content and DPI scaling.
If your monitor or scaling prevents displaying everything at once, each tab smoothly scrolls without clipping
controls or action buttons.
* **Manual Resize Grip**: Drag the handle in the bottom-right corner to resize the dialog to your liking.

> The resize grip is present in most of the windows

---

### Combat & Visuals Tab

* **Health Bar Display Mode**: Select between *Show On Damage Only*, *Always Visible*, or *Hidden*.
* **Auto-Hide Delay**: Set the timeout (1 to 15 seconds) before health bars fade after taking damage.
* **Floating Damage Numbers**: Toggle popup damage counters on hit.
* **Damage Impact Shake**: Toggle health bar shaking on impacts.
* **Show HP Values**: Toggle numeric `HP / Max HP` text within the bar.
* **Desktop Window Physics**: Toggle solid collision on desktop window title bars.
* **Window Collision Mode**: Choose between *Accurate* (clipped hitboxes reflecting occlusion) or *Unoccluded Only*.
* **Enable Taskbar Physics**: Let entities interact with and get pushed upward by the desktop taskbar.
* **Particles in Front of UI**: Control whether particles render above UI elements or behind them.

---

### Spawning Tab

* **Avoid Spawning Over Open Windows**: Directs spawning algorithms to prioritize empty areas of the screen.
* **Spawn Boundary Area**: Choose between full screen geometry or active desktop workspace bounds.

---

### Developer Mode Tab

Checking **Enable Developer Mode** unlocks diagnostic testing capabilities:

* **Mod Browser Debug Menu**: Adds a `Debug ▾` button to the Community Mod Browser top bar.
* **Load Demo / Seed Catalog**: Injects the 6 sample demo mods into your local catalog cache for offline testing.
* **Clear Catalog Cache**: Wipes local catalog items to test empty state handling.
* **Show FPS / System Stats Overlay**: Displays a frameless FPS and entity-count overlay that can be dragged freely across monitors. Right-click the overlay to hide it — the settings checkbox stays automatically in sync.
* **Open Mods Folder in VS Code**: Launches `Documents/PyToNingans/mods` directly in Visual Studio Code.
* **Update / Reset Mods API**: Restores or updates the local `Documents/PyToNingans/mods/api/` folder from the app's bundled modding API.
* **Quick Folder Access**: One-click shortcuts to open the App Data directory or local assets directory.
