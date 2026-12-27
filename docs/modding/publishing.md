# Community Hub & GitHub Publishing

The **Community Mod Browser** connects players with creators.
You can discover, install, update, rate, and publish community creations hosted
directly on public **GitHub** repositories.

---

## Offline-First Architecture

PyToNingans operates **offline-first**:

* You do not need an account or internet connection to use the app, manage local mods, or test custom entities.
* The browser launches instantly into **Offline Catalog** mode using local disk cache.
* Click **Connect to Cloud** at any time to sync live listings from the community Supabase catalog.
* Click **Work Offline** to immediately revert to local cache.

---

## Creator Accounts & Authentication

To publish mods or submit ratings, creators authenticate to prevent impersonation and spam listings:

* **Email & Password**: Standard account registration with client confirmation.
* **Continue with Google / GitHub**: Secure OAuth 2.0 login in your default browser.
* **Continue in Offline Mode**: For offline testing, set up a local creator profile (`@LocalCreator`) without cloud credentials.

---

## GitHub-Hosted Mod Repositories

Community mod and modpack files are hosted directly in **public GitHub repositories**
(one repository per mod or modpack). Supabase stores only catalog metadata, ratings,
verification status, and links to the pinned GitHub archive.

### Repository Layout

Place your mod or modpack files **directly at the repository root**:

* **Standalone mod**: `config.json`, `sprite_sheet.png`, optional `behavior.py` / `animations.py`
* **Modpack**: `pack.json`, optional `pack.py`, and subfolders (`entities/`, `items/`, `structures/`)
* **Thumbnail (recommended)**: `icon.png` (or `icon.webp` / `icon.jpg`) at the repo root — automatically detected when verifying the repository and used as the card thumbnail (up to 5 MB).
* **Banner preview (optional)**: `banner.png` (or `banner.webp` / `banner.jpg`) at the repo root — automatically detected on **Verify Repo** and displayed inside the Mod Browser's expandable preview drawer (up to 5 MB).

Dev-only repository files (`.github/`, `.gitignore`, `.gitattributes`, `.venv/`,
`.python-version`, `pyproject.toml`, `uv.lock`) are automatically skipped when
PyToNingans extracts a GitHub download into a user's `mods/` folder.

### Prepare / Upgrade an Existing Local Folder

In **Mod Browser → Publish Mod/Pack**, click **Prepare / Upgrade** to non-destructively:

1. Create missing GitHub repo files (`.gitignore`, `pyproject.toml`, `README.md`, and a default `icon.png` exported from frame 0 of your sprite sheet).
2. Upgrade legacy `pack.json` / `config.json` manifests to the current `app_version` and config schema `version`.
3. Keep all existing custom files untouched.

### IDE Typing with `pytoningans-api`

Standalone mod repositories can install the mirrored modding API as a dev dependency
using `uv`:

```powershell
uv add --dev "pytoningans-api @ https://github.com/Meta-Dusk/pytoningans-api/archive/refs/heads/main.zip"
```

> (Using the HTTP archive URL works with both SHA-1 and SHA-256 GitHub repositories and does not require Git to be installed.)

Or run `uv sync` if your repo already includes a generated `pyproject.toml` (or the
starter files from `templates/mod-repo-template/`). Generated `pyproject.toml` files also
include a `[tool.pyright]` block so VS Code / Pylance automatically resolves `from api import ...`
from your mod's `.venv`.

!!! tip "Windows `uv sync` Tip"
    Run `uv sync` directly from the mod repository root **without** manually running
    `.venv\Scripts\Activate.ps1` first. Activating a venv backed by a cross-drive Windows
    junction can trigger `os error 448` (untrusted mount point).

### Commit SHA Pinning & Integrity Verification

When you paste a repository URL (or `/tree/<tag>`) and click **Verify Repo**:

* Both **SHA-1** and **SHA-256** GitHub repositories are supported.
* PyToNingans resolves the ref to its exact immutable commit SHA and builds a pinned `codeload.github.com` zip download URL.
* It validates the root manifest (`pack.json` or `config.json`), detects any root `icon.*` thumbnail and optional `banner.*` preview image, and records a **SHA-256 `package_hash`**.
* On install or update, PyToNingans verifies the downloaded archive against the recorded `package_hash` and aborts if there is a mismatch.

---

## Git-Like Release Management

When publishing a mod or modpack, PyToNingans manages versions like a version control system:

```mermaid
flowchart LR
    v1["Release v1.0.0\n(Initial Launch)"] --> v2["Release v1.1.0\n(New Animations)"]
    v2 --> v3["Release v1.2.0\n(Dual Duet Routine)"]
```

* **No Duplicate Listings**: Publishing a mod with an existing ID automatically appends a new entry to that mod's `mod_releases` table.
* **Changelogs**: Each release tracks its own version notes, pinned download URL, `package_hash`, and compatibility metadata (`target_app_version`, `config_version`).
* **One-Click Update**: Users with an installed older version see an **Update** button on the mod card, automatically downloading and verifying the new pinned archive.
* **Admin Review (Per-Version)**: Each release version carries its own approval status. Submissions start as **Pending**; admins review source code directly via the **View on GitHub** button before approving or rejecting.
* **Expandable Modpack Cards**: Modpack cards in the Community Mod Browser include a collapsible sub-mod drawer sorted by entity type so you can preview contents without crowding the list.
* **Color-Coded Package Sizes**: Each card displays its archive size: standard muted text below 25 MB, amber warning from 25 MB to 100 MB, and red warning at 100 MB or larger (maximum allowed archive size: 250 MB compressed / 500 MB extracted).
* **Clickable Creator Profiles**: Click any creator's avatar or name in the Mod Browser, Changelog dialog, or Mod Collections to open their public Creator Profile viewer with their bio, badges, GitHub profile link, stats, and published creations.
* **Dependency Badges & Multi-Mod Downloads**: Mods declaring `dependencies` or `optional_dependencies` show color-coded clickable pills on their cards (green when satisfied, red/orange/amber when missing, mismatched, or disabled). Clicking **Install** opens a dependency popup with options to download **all related (optional + required)**, **required only**, **optional only**, or **without any dependencies**.
* **Database Migrations**:
  * `supabase/migrations/002_mod_dependencies.sql` adds `dependencies` and `optional_dependencies` (`text[]`) on `public.mods` and `public.mod_releases`.
  * `supabase/migrations/004_author_avatars.sql` adds `author_avatar_url` (`text`) on `public.mods` and `public.mod_collections` so creator profile pictures display in both the Mod Browser and Community Mod Collections.
  * `supabase/migrations/005_creator_profiles_and_security.sql` adds `public.profiles` for public creator bios, locks RLS writes to authenticated owners/admins, adds download counter RPCs, and enforces length/size `CHECK` constraints.
* **Rating System**: Community scores range from 1.0 to 10.0, averaged in real time.

## Publishing Mod Collections

You can also share curated **Mod Collections** directly from the **Mod Collections** dialog (**Publish** button on the **My Collections** tab):

* **No GitHub repo required**: Collections store metadata and mod/modpack ID lists directly in Supabase (`public.mod_collections`).
* **Cloud account required**: Sign in via the Mod Browser account dialog when prompted.
* **Discovery & one-click install**: Other users can browse shared collections from **Collections** in the Mod Browser (or the **Community Collections** tab), save them locally, and install missing mods automatically.
