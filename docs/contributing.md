# Contributing to PyToNingans

Thank you for your interest in contributing to **PyToNingans**! Whether you are reporting bugs, improving the desktop simulation engine, building UI panels, or expanding documentation, this guide outlines the project setup, conventions, and pull request workflow.

## Ways to Contribute

- **Report Bugs:** Check existing issues first, then open a new issue using the [Bug Report template](https://github.com/Meta-Dusk/pytoningans/blob/stable/.github/ISSUE_TEMPLATE/bug_report.md) with reproduction steps, OS details, and relevant logs.
- **Suggest Features:** Propose new features or modding API enhancements using the [Feature Request template](https://github.com/Meta-Dusk/pytoningans/blob/stable/.github/ISSUE_TEMPLATE/feature_request.md), or check [:material-check: `TODO.md`](https://github.com/Meta-Dusk/pytoningans/blob/stable/TODO.md) for planned work.
- **Submit Code or Docs:** Fork the repository, make your changes on a branch off `stable`, and open a Pull Request targeting **`experimental`**.
- **Report Security Vulnerabilities:** Do **NOT** open a public issue for security concerns (such as mod sandbox bypasses or authentication flaws). Follow the private disclosure instructions in [:material-security: `SECURITY.md`](security.md).

---

## Development Setup

### Prerequisites

- :simple-python: **Python:** Match the version pinned in [`.python-version`](https://github.com/Meta-Dusk/pytoningans/blob/stable/.python-version).
- :simple-uv: **uv:** Used for dependency and virtual environment management (`pyproject.toml` and `uv.lock`).
- :simple-git: **Git:** All pull requests must target the **`experimental`** branch. Never push directly to `stable`—even for documentation-only changes, open a pull request targeting `experimental`.

### 1. Clone and Install Dependencies

```bash
git clone https://github.com/Meta-Dusk/pytoningans.git
cd pytoningans
uv sync
```

### 2. Run from Source

```bash
uv run pytoningans
```

or

```bash
uv run python -m pytoningans.main
```

### 3. Optional: Cloud Mod Workshop Setup

If you are working on the Mod Browser or Supabase integration like in
:material-folder: `src/pytoningans/ui/mod_browser/`:

1. Review [:material-code-json: `cloud_config.example.json`](https://github.com/Meta-Dusk/pytoningans/blob/stable/cloud_config.example.json) and :material-language-python: `src/tools/export_cloud_config.py`.
2. Provision a local or development Supabase project using [:simple-postgresql: `supabase/schema.sql`](https://github.com/Meta-Dusk/pytoningans/blob/stable/supabase/schema.sql).
3. Never commit local credentials, :material-key: `.env` files, or populated :material-code-json: `cloud_config.json` files.

### 4. Preview Documentation Locally

Documentation is built with **MkDocs Material**, **mkdocstrings**, and **Mermaid** (:material-code-tags: `mkdocs.yml`, :material-code-tags: `.github/workflows/docs.yml`):

```bash
uv run --group docs mkdocs serve
```

Before submitting documentation changes, verify a clean build:

```bash
uv run --group docs mkdocs build --strict
```

---

## Project Architecture

```text
src/...
├── pytoningans/...
│   ├── main.py                 # Application entry point
│   ├── core/...
│   │   ├── api/...             # Public modding contracts & typing.Protocol interfaces
│   │   ├── components/...      # Reusable entity components
│   │   ├── custom_ui/...       # Themed windows, HUD overlays, Mod Settings panels
│   │   ├── entity/...          # Base entities, AI, physics, mixins, indicators
│   │   ├── logging/...         # Centralized log manager, rotation, console commands
│   │   ├── mod_manager/...     # Mod discovery, archives, config I/O, security audit
│   │   └── particle/...        # Particle system, emitters, presets, procedural graphics
│   ├── ui/...
│   │   ├── context_menu/...    # Entity right-click context menus
│   │   ├── main_menu/...       # Compact tabbed control panel & spawn controls
│   │   ├── mod_browser/...     # Community workshop UI, OAuth & GitHub/Supabase client
│   │   ├── mod_catalog/...     # Shared mod catalog table & filtering widgets
│   │   ├── mod_editor/...      # Visual mod editor & sprite sheet tools
│   │   ├── mod_inspector/...   # VS Code-style read-only mod inspector & audit viewer
│   │   ├── mod_manager_hub/... # Local mod library, pack management & enable/disable
│   │   ├── notifications/...   # Title-bar notification bell & log viewer dialog
│   │   ├── settings_dialog/... # Categorized settings dialog & tabs
│   │   └── theme/...           # Design tokens, themed icons & styled PySide6 widgets
│   ├── utils/...               # Asset resolution, paths, event filters, formatting
│   └── tests/...               # Test suites
└── tools/                      # Build, version-bump, and developer helper scripts
.github/workflows/sync-api.yml  # Automated mirror of core/api to pytoningans-api
docs/...                        # User guide, modding docs, and API reference pages
installer/...                   # Inno Setup installer script (installer.iss)
supabase/...                    # Database schema & migrations for the community catalog
templates/mod-repo-template/... # Starter files for GitHub-hosted mod repositories
```

---

## Coding Standards & Conventions

### Architecture & Separation of Concerns

- **Decouple Core from UI:** Keep simulation, physics, AI, particle, and mod-loading logic inside :material-folder: `src/pytoningans/core/`. Modules under :material-folder: `core/` must not depend on PySide6 UI widgets in :material-folder: `src/pytoningans/ui/`.
- **Reuse Theme Tokens:** When building or updating PySide6 views, use existing tokens and components in :material-folder: `src/pytoningans/ui/theme/` rather than hardcoding colors, fonts, or inline QSS blocks.
- **Mod Security Boundaries:** Changes touching :material-language-python: `src/pytoningans/core/mod_manager/security.py`, :material-language-python: `archive.py`, or :material-language-python: `behavior_loader.py` must preserve static inspection and sandboxing guarantees. Update :simple-markdown: `docs/modding/inspector-audit.md` if audit rules change.

### Python Style & Static Typing

- **Immutable Data Models:** Prefer `@dataclass(frozen=True, slots=True, kw_only=True)` for configuration objects, value types, and DTOs.
- **Enumerations:** Use `@unique` on `StrEnum` / `IntEnum` classes for string-backed constants and state identifiers.
- **Type Aliases:** Use `type Alias = ...` for repeated complex type signatures (such as optional callables).
- **UI Consistency:** Avoid raw `&` characters in Qt widget text (use `and` or `/`), and use `ui.theme` icons instead of raw emojis in application UI widgets.
- **Worker Safety:** Register detached `QThread` workers with `track_worker()` and guard UI callback slots with `shiboken6.isValid(...)`.
- **Protocol-Driven Modding API:** Define public extension contracts using `typing.Protocol` under :material-folder: `src/pytoningans/core/api/protocol/` rather than exposing internal concrete classes.
- **Import Guards:** Place type-only imports inside `if TYPE_CHECKING:` blocks to prevent circular dependencies and keep startup fast.
- **Docstrings:** Write clear Google-style docstrings for public classes, methods, and attributes in :material-folder: `src/pytoningans/core/api/` so `mkdocstrings` generates accurate reference pages.

### Packaging & Versioning

- Packaging configuration lives in :material-code-tags: `pysidedeploy.spec`, :material-code-tags: `installer/installer.iss`, and :material-language-python: `src/tools/build.py` (see :simple-markdown: `docs/getting-started/building.md`).
- Do **NOT** manually bump version strings across files in feature or bugfix PRs; version updates are handled separately via :material-language-python: `src/tools/bump_version.py`.

---

## Testing & Verification

Automated unit tests (`pytest`) are planned for a future update. Until then, verify your changes before opening a pull request:

- Launch the app with `uv run pytoningans` and manually test all affected features (such as window focus, system tray actions, click-through behavior, or multi-monitor scaling).
- If you modified particles, projectiles, or entity architecture, run the relevant verification scripts under :material-folder: `src/pytoningans/tests/arbitrary/`.
- If you modified modding APIs or loader logic, test loading an example mod pack and confirm it passes the Mod Inspector audit.
- Contributors are also welcome to introduce `pytest` unit tests alongside new features or bug fixes.

---

## Pull Request Process

1. **Branch from `stable` and target `experimental`:** Create a descriptive branch off **`stable`** (e.g., `fix/physics-window-collision` or `feat/particle-preset-spark`).
2. **Keep PRs Focused:** Submit small, self-contained pull requests addressing one bug, feature, or documentation topic at a time.
3. **Update Documentation:** If you add or modify public APIs (`core/api/`), settings, or modding workflows, update the corresponding Markdown files in `docs/` and verify `mkdocs.yml` navigation.
4. **Verify Before Submitting:** Confirm the app launches cleanly via `uv run pytoningans`, run `uv check` and `uv run ruff check --select F,E9 src/`, verify manual checks pass, and confirm `uv run --group docs mkdocs build --strict` succeeds without warnings.
5. **Link Related Issues:** Reference any resolved issue numbers in your PR description (e.g., `Fixes #12`).
6. **Target the `experimental` branch:** Always set **`experimental`** as the base branch for pull requests, never `stable`. `experimental` serves as a staging layer for testing before changes are promoted to `stable`.

## License

By contributing to PyToNingans, you agree that your contributions will be licensed under the terms of the project's [:fontawesome-solid-balance-scale: `LICENSE`](https://github.com/Meta-Dusk/pytoningans/blob/stable/LICENSE).
