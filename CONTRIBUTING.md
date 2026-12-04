# Contributing to PyToNingans

Thank you for your interest in contributing to **PyToNingans**! Whether you are reporting bugs, improving the desktop simulation engine, building UI panels, or expanding documentation, this guide outlines the project setup, conventions, and pull request workflow.

## Ways to Contribute

- **Report Bugs:** Check existing issues first, then open a new issue using the [Bug Report template](.github/ISSUE_TEMPLATE/bug_report.md) with reproduction steps, OS details, and relevant logs.
- **Suggest Features:** Propose new features or modding API enhancements using the [Feature Request template](.github/ISSUE_TEMPLATE/feature_request.md), or check [`TODO.md`](TODO.md) for planned work.
- **Submit Code or Docs:** Fork the repository, make your changes on a branch off `stable`, and open a Pull Request targeting **`stable`**.
- **Report Security Vulnerabilities:** Do **NOT** open a public issue for security concerns (such as mod sandbox bypasses or authentication flaws). Follow the private disclosure instructions in [`SECURITY.md`](SECURITY.md).

---

## Development Setup

### Prerequisites

- **Python:** Match the version pinned in [`.python-version`](.python-version).
- **uv:** Used for dependency and virtual environment management (`pyproject.toml` and `uv.lock`).
- **Git:** All pull requests should target the **`experimental`** branch. Never commit directly to the `stable` branch; and if you must, like updating a markdown file, make a pull request instead.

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

If you are working on the Mod Browser or Supabase integration (`src/pytoningans/ui/mod_browser/`):

1. Review [`cloud_config.example.json`](cloud_config.example.json) and `src/tools/export_cloud_config.py`.
2. Provision a local or development Supabase project using [`supabase/schema.sql`](supabase/schema.sql).
3. Never commit local credentials, `.env` files, or populated `cloud_config.json` files.

### 4. Preview Documentation Locally

Documentation is built with **MkDocs Material**, **mkdocstrings**, and **Mermaid** (`mkdocs.yml`, `.github/workflows/docs.yml`):

```bash
uv run --group docs mkdocs serve
```

Before submitting documentation changes, verify a clean build:

```bash
uv run mkdocs build --strict
```

---

## Project Architecture

```text
src/...
├── pytoningans/...
│   ├── main.py                  # Application entry point
│   ├── core/...
│   │   ├── api/...                 # Public modding contracts & typing.Protocol interfaces
│   │   ├── components/...          # Reusable entity components
│   │   ├── entity/...              # Base entities, AI, physics, mixins, indicators
│   │   ├── mod_manager/...         # Mod discovery, archives, config I/O, security audit
│   │   └── particle/...            # Particle system, emitters, presets, procedural graphics
│   ├── ui/...
│   │   ├── context_menu/...        # Entity right-click context menus
│   │   ├── main_menu/...           # Main control panel & spawn controls
│   │   ├── mod_browser/...         # Community workshop UI, OAuth & Supabase client
│   │   ├── mod_editor/...          # Visual mod editor & inspector panels
│   │   └── theme/...               # Design tokens & styled PySide6 widgets
│   ├── utils/...                   # Asset resolution, paths, event filters, formatting
│   └── tests/...                   # Test suites
└── tools/                          # Build, version-bump, and developer helper scripts
docs/...                            # User guide, modding docs, and API reference pages
installer/...                       # Inno Setup installer script (installer.iss)
supabase/...                        # Database schema for the community mod workshop
```

---

## Coding Standards & Conventions

### Architecture & Separation of Concerns

- **Decouple Core from UI:** Keep simulation, physics, AI, particle, and mod-loading logic inside `src/pytoningans/core/`. Modules under `core/` must not depend on PySide6 UI widgets in `src/pytoningans/ui/`.
- **Reuse Theme Tokens:** When building or updating PySide6 views, use existing tokens and components in `src/pytoningans/ui/theme/` rather than hardcoding colors, fonts, or inline QSS blocks.
- **Mod Security Boundaries:** Changes touching `src/pytoningans/core/mod_manager/security.py`, `archive.py`, or `behavior_loader.py` must preserve static inspection and sandboxing guarantees. Update `docs/modding/inspector-audit.md` if audit rules change.

### Python Style & Static Typing

- **Immutable Data Models:** Prefer `@dataclass(frozen=True, slots=True)` for configuration objects, value types, and state snapshots.
- **Enumerations:** Use `StrEnum` for string-backed constants and state identifiers.
- **Protocol-Driven Modding API:** Define public extension contracts using `typing.Protocol` under `src/pytoningans/core/api/protocol/` rather than exposing internal concrete classes.
- **Import Guards:** Place type-only imports inside `if TYPE_CHECKING:` blocks to prevent circular dependencies and keep startup fast.
- **Docstrings:** Write clear Google-style docstrings for public classes, methods, and attributes in `src/pytoningans/core/api/` so `mkdocstrings` generates accurate reference pages.

### Packaging & Versioning

- Packaging configuration lives in `pysidedeploy.spec`, `installer/installer.iss`, and `src/tools/build.py` (see `docs/getting-started/building.md`).
- Do **NOT** manually bump version strings across files in feature or bugfix PRs; version updates are handled separately via `src/tools/bump_version.py`.

---

## Testing & Verification

Unit tests will be available in the near future! As of now, I'm testing these manually... Which is exactly what you should NOT do.

---

## Pull Request Process

1. **Branch from `stable`, and to `experimental`:** Create a descriptive branch (e.g., `fix/physics-window-collision` or `feat/particle-preset-spark`).
2. **Keep PRs Focused:** Submit small, self-contained pull requests addressing one bug, feature, or documentation topic at a time.
3. **Update Documentation:** If you add or modify public APIs (`core/api/`), settings, or modding workflows, update the corresponding Markdown files in `docs/` and verify `mkdocs.yml` navigation.
4. **Verify Before Submitting:** Confirm the app launches cleanly via `uv run pytoningans`, tests pass, and `uv run mkdocs build --strict` succeeds without warnings.
5. **Link Related Issues:** Reference any resolved issue numbers in your PR description (e.g., `Fixes #12`).
6. **Merge to `experimental` branch:** Make sure to NOT merge into the `stable` branch, and ALWAYS merge to the `experimental` branch instead. This branch serves as another layer of testing, before deployment.

## License

By contributing to PyToNingans, you agree that your contributions will be licensed under the terms of the project's [`LICENSE`](LICENSE).
