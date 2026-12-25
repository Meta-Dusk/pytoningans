# My PyToNingans Mod

Template repository for hosting a **PyToNingans** standalone mod or modpack on GitHub.

## Repository Layout

Place your mod or modpack files **directly at the repository root** so PyToNingans can
validate and extract the archive cleanly:

- **Standalone mod:** `config.json`, `sprite_sheet.png`, optional `behavior.py` / `animations.py`
- **Modpack:** `pack.json`, optional `pack.py`, and subfolders (`entities/`, `items/`, `structures/`)
- **Thumbnail (recommended):** `icon.png` (or `icon.webp` / `icon.jpg`) at the repo root — automatically detected when verifying the repository in the Mod Browser.

Dev-only files (`pyproject.toml`, `uv.lock`, `.gitignore`, `.github/`, `.venv/`) are
automatically skipped when PyToNingans extracts a GitHub release into a user's `mods/` folder.

## Development Setup

To get full IDE autocompletion and type checking with `pytoningans-api`:

```powershell
uv sync
```

## Publishing

1. Ensure this repository is **public** on GitHub.
2. Push your changes to `main` (or a version tag).
3. Open **Mod Browser -> Publish Mod/Pack** in PyToNingans.
4. Paste your repository URL and click **Verify Repo**.
5. Click **Publish Listing** (or **Publish Release Update**).
