# Welcome to PyToNingans

**PyToNingans** is an extensible, offline-first desktop entities engine, and modding platform built with
:simple-python: **Python 3.14+** and **PySide6 (:simple-qt: Qt)**.

Entities (can be items, structures, or just creatures) roam, wander, interact, and battle on your Windows desktop,
naturally landing and interacting with the shape boundaries of non-maximized application windows.

I also post about my projects in some of my social media accounts!

You can look me up in the following platforms:

| Platform | Link |
| -------- | ---- |
| :simple-instagram: Instagram | [metadusk.dev](https://www.instagram.com/metadusk.dev/) |
| :simple-tiktok: TikTok | [metadusk.dev](https://www.tiktok.com/@metadusk.dev) |
| :simple-youtube: YouTube | [metadusk](https://www.youtube.com/@metadusk) |

> The links are in my profile too, if you're curious.

---

## Simplified Architecture Diagram

> The following diagram below is what the main systems that the app uses.
> This may change in the near future, as the app continues to get updated!

```mermaid
flowchart TD
    subgraph Core ["PyToNingans Desktop Engine"]
        Engine["Transparent Monitor Overlay"]
        Physics["Win32 API Hit-Testing & Window Physics"]
        Combat["Combat, Health & Time Control"]
        Settings["Settings, Logging & Dev Console"]
    end

    subgraph Modding ["Modding & Extensibility"]
        LocalHub["Local Mod Manager Hub"]
        Editor["Mod Editor & Sprite Sheet Cutter"]
        Inspector["VS Code-Style Mod Inspector & AST Audit"]
    end

    subgraph Community ["Community Mod Ecosystem"]
        Browser["Community Mod Browser"]
        Supabase[("Supabase Cloud Catalog & Auth")]
        GitHub["Public GitHub Mod Repositories (codeload)"]
        Auth["Google / GitHub OAuth & Creator Accounts"]
    end

    Engine --> Physics
    Engine --> Combat
    Modding --> Engine
    Community --> Modding
    Browser <--> Supabase
    Browser <--> GitHub
    Browser <--> Auth
```

---

## Disclaimers/Disclosures

The current icon that the app uses, is pixel art that I made myself! :smiley:
I have posted about it in some of my accounts on some certain social media platforms.

As for other stuff... Yeah, I used AI to help me develop this project, and don't worry; my stance with AI,
is that I **despise** the use of generative AI with art, which is why all of the assets used in this project,
will either be made by me, _borrowed_, or commissioned by me.

If you want to know how much AI has helped me with developing this project, I'd say it's rather significant.
Mostly because there are stuff that I don't have extensive knowledge about, and that's where this
_agentic workflow_ comes in. It's not _vibe coding_, because I don't just tell an AI agent to just
do everything for me, and it's more of like using it as a tool to support me.

---

## Key Features

=== "Desktop Sandbox"
    - **Transparent Overlay**: Frameless, click-through overlay that _attempts to_ coexists seamlessly with your daily workflow. This is also known as the _World Overlay_.
    - **Desktop Window Physics**: Entities walk, jump, bounce, and roll on the borders of your active desktop application windows using low-level Win32 window hit-testing, with optional elliptical/circular hitboxes and grab-point drag tilt.
    - **Time Control**: Pause, single-step frames, or adjust simulation speed directly from the Control Panel or Developer Console.
    - **Dynamic Spawning**: Spawn individual or multiples of entities, and even define desktop spawn exclusion rules.
    - **Entity Interactions**: Entities can be made to interact with each other, or even your OS windows as physics, or just detect the window names for dialogue triggers and such.
    - **Particle System & 2D Sandbox**: Spawn projectile/flair particles or experiment with the **2D Multi-Material Sandbox Engine** (`world.sandbox`) featuring 4 phases (Liquids, Powders, Solids, Gases), 14 built-in presets, toggleable chemistry, greedy-meshed solid terrain hitboxes that block entities, and 4 rendering modes (Voxel default, Hybrid Smooth, Droplet, ASCII) with OpenGL 4.3 Compute GPU acceleration.
    - **Optional Audio System**: Multi-format (`.wav`, `.ogg`, `.mp3`, `.flac`) mod SFX, looping music, subtle UI interaction clicks, and built-in system chimes with independent mixer channels — or disable entirely to free audio memory.
    - **Performance & Spawn Limits**: Smart Hardware Acceleration (`SpatialHashGrid` and `BatchedParticleField` with a configurable `Smart Auto` threshold), non-blocking async background workers, persistent startup caches, per-type spawn caps (entities, structures, items), optional startup menu preloading, and a **5–1000 entity System Performance Benchmark** with side-by-side acceleration comparisons.
    - **Customizable Keybinds & Interactive Onboarding**: Rebindable shortcuts across 4 scopes with an interactive visual keyboard map and conflict highlights, clickable `?` hint popups plus global `F1` contextual tips, and spotlight-guided **Interactive Tutorials** across all 7 main windows.

=== "Combat & Visuals"
    - **Interactive Combat**: Characters can battle and unleash animated attacks on your screen.
    - **Customizable Feedback**: Floating damage popups, proportional health bar impact shaking, numerical HP displays, and auto-hide timing.
    - **Animations & Polish**: Skippable startup and shutdown logo animations, subtle UI micro-animations, ring-spinner theme-switch loading overlay, pill-based metadata badges, draggable compact/verbose FPS and System Stats overlay, consistent CRUD and tutorial UI audio cues, themed custom tooltips, and a live title-bar notification bell across both **Light** and **Dark** modes.

=== "Community & Modding"
    - **Modpacks & Multi-File Scripts**: Group multiple entities into cohesive bundles with shared controllers (`BaseModPack`), global state, and isolated multi-file/subfolder Python scripts — or build zero-entity `ui`, `library`, and `extension` packs using `ModPackType` with topological dependency load ordering and quick-launch entries under **Control Panel → Menu → Mod Tools**.
    - **Mod Management & Safety**: Organize mods in the **Folders**-default Mod Manager Hub with **`Sort: Pack Type`**, visual accent badges for non-content packs, enable/disable toggles, and inspect code with the VS Code-style Mod Inspector and AST security analyzer before execution.
    - **GitHub-Hosted Community Hub**: Discover, install, rate, and update mods hosted in public GitHub repositories with commit SHA pinning and SHA-256 package integrity verification — no mandatory login required.
    - **Offline-First Help & Docs Viewer**: Press `F1` or open **Menu → Help and Docs** for always-available Quick Help guides plus an optional full offline documentation bundle.
    - **In-App Developer Console**: View timestamped live logs, filter messages, and run commands with Tab autocomplete and syntax hints.
    - **Mod Editor & Sprite Editor**: Visual sprite slicing, grouped state/sound mappings, reworked Dialogue Editor, seekable audio preview, and `Unsaved` badge prompts before closing or switching mods — plus a dedicated **Sprite Editor** with multi-sheet combining, auto-trim/resize/flip/bake sheet tools, per-pixel drawing with cell isolation, and middle-mouse pan / scroll-wheel zoom.
    - **Cloud Sync**: Optional Supabase Cloud catalog integration with Google and GitHub sign-in, per-version review status, and Git-like release versioning.

---

## Quick Navigation

| Topic | Documentation Guide | Description |
| :--- | :--- | :--- |
| :material-rocket-launch-outline: **Setup** | [Installation & Setup](getting-started/installation.md) | Prerequisites, source cloning, and running with `uv` or Nuitka. |
| :material-gamepad-variant-outline: **Controls** | [Quickstart Guide](getting-started/quickstart.md) | Spawning characters, dragging entities, and Control Panel basics. |
| :material-atom: **Physics** | [Desktop Window Physics](user-guide/desktop-physics.md) | Win32 hit-testing and standing on desktop application windows. |
| :material-sword-cross: **Combat** | [Combat & Visual Feedback](user-guide/combat-visuals.md) | Damage numbers, impact shakes, and health bar modes. |
| :material-tune: **Settings** | [Settings & Developer Tools](user-guide/settings.md) | Multi-category settings, DPI scaling, and Developer Mode. |
| :material-puzzle-outline: **Modding** | [Mod Architecture & Config](modding/mod-structure.md) | Manifest format, animation rows, and config schemas. |
| :material-package-variant-closed: **Modpacks** | [Modpacks & Shared Controllers](modding/creating-packs.md) | Bundling multi-entity rosters and custom `pack.py` controllers. |
| :material-shield-check-outline: **Security** | [Security Audit & AST](modding/inspector-audit.md) | Automated AST safety checks and package inspection. |
| :material-cloud-upload-outline: **Publishing** | [Community Hub & Cloud](modding/publishing.md) | Supabase sync, Google Sign-In, ratings, and Git-like releases. |
| :material-code-braces: **API** | [API Reference](api/reference.md) | Auto-generated Python API documentation and docstrings. |
