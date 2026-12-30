# Installation & Requirements

PyToNingans is initially built for Windows environments, which means that I haven't tested
the app in other Operating Systems. Setting up the app is very straightforward, as you only
need to download the installer in the
[**Releases** section](https://github.com/Meta-Dusk/pytoningans/releases) in the
:simple-github: [GitHub repository](https://github.com/Meta-Dusk/pytoningans)!

---

## Prerequisites

Before installing PyToNingans, ensure you have:

- **Operating System**: :fontawesome-brands-windows: Windows 10 or Windows 11 (64-bit).

> That's mostly it for now.

---

## Setup Instructions

You would usually see the setup instructions in the note included in the release, but by default,
what you would expect is basically an executable named; `PyToNingans-vX.X.X-Win64-Installer.exe`.
The `X`s simply represents the version numbers. You will also expect another executable, which is
similary named; `PyToNingans-vX.X.X-with-console-Win64-Installer.exe`. This version simply includes
a terminal window for **live stdout/stderr logging** when debugging (interactive commands and log
filtering live inside the in-app **Developer Console**). You don't really need this version, unless you
need to see live terminal output on startup or during crashes.

Once you download the installer, you can just simply follow the setup wizard, and that's it! It's
that easy :)

The Inno Setup installer also bundles a clean local copy of the `api/` modding package so modders get
full autocomplete and type hints out of the box when opening `Documents/PyToNingans/mods` in an editor.

### Installer Components & Types

During setup, you can pick an installation type (**Full installation**, **Compact installation**, or **Custom installation**) and customize optional components:

- **Core Engine Files** *(required)*: The PyToNingans desktop application and runtime assets.
- **Local Modding API Package**: Clean copy of the Qt-free `api/` package installed to `Documents/PyToNingans/mods/api` for IDE autocomplete.
- **Sample Modpacks**: Optional sample modpacks installed to `Documents/PyToNingans/mods` when configured at build time via `installer/sample_mods.json`.
- **Offline Documentation**: Local Markdown documentation bundle installed to `Documents/PyToNingans/docs` (can also be downloaded or removed later inside the app via **Control Panel → Menu → Help and Docs**).

---

## Updates

You can check for new **stable** GitHub Releases directly inside the app via **Control Panel → Menu → Check for Updates** or **Settings → Updates**.

- **Offline-First by Default**: Automatic update checks on startup are disabled until you opt in under **Settings → Updates**. Pre-releases and drafts are ignored.
- **Download and Install**: When a newer release is available, click **Download and Install** to stream and SHA-256 verify the matching Windows installer from GitHub Releases, then launch the standard Inno Setup wizard (which closes and relaunches the app cleanly).
- **Fresh Install Option**: The installer includes an optional **Fresh install** checkbox (unchecked by default) that resets settings, caches, logs, and avatars while keeping your `Documents/PyToNingans/mods` folder intact.
- **Manual Updates**: You can always download the latest installer directly from [**Releases**](https://github.com/Meta-Dusk/pytoningans/releases) and run it to update in place.
