"""
PyToNingans Mod Browser - GitHub Repo Preparation & Manifest Upgrade Helper
===========================================================================
Non-destructively scaffolds missing GitHub repository files (`.gitignore`,
`pyproject.toml`, `README.md`, and default `icon.png`) and upgrades legacy
mod/modpack manifests to the current app and config schema versions.
"""
from __future__ import annotations

import json, re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.mod_manager import (
    ModPackRegistry,
    invalidate_mod_list_cache,
    scan_pack_sub_mods,
)
from pytoningans.utils import get_app_version

from .thumbnails import ICON_FILENAMES, export_default_icon_png

_GITIGNORE_CONTENT: str = """# Python
__pycache__/
*.py[cod]
*$py.class
*.so

# Environments
.venv/
venv/
env/

# IDE / OS
.vscode/
.idea/
.DS_Store
Thumbs.db

# Build / Archive Artifacts
*.zip
"""

_PYRIGHT_BLOCK: str = """
[tool.pyright]
venvPath = "."
venv = ".venv"
extraPaths = ["."]
"""

_PYPROJECT_TEMPLATE: str = """[project]
name = "{pkg_name}"
version = "{version}"
description = "{description}"
readme = "README.md"
requires-python = ">=3.14"
dependencies = []

[dependency-groups]
dev = [
    "pytoningans-api @ https://github.com/Meta-Dusk/pytoningans-api/archive/refs/heads/main.zip",
]

[tool.pyright]
venvPath = "."
venv = ".venv"
extraPaths = ["."]
"""

_README_TEMPLATE: str = """# {title}

{description}

- **Author:** {author}
- **Type:** {kind}
- **Version:** `v{version}`

## Installation

Install directly from the **PyToNingans Community Mod Browser**, or clone/download
this repository into your `Documents/PyToNingans/mods/` directory.

## Development Setup

To get full IDE autocomplete and type checking with `pytoningans-api`:

```powershell
uv sync
```
"""


@dataclass(frozen=True, slots=True, kw_only=True)
class PrepareRepoResult:
    """Outcome of preparing or upgrading a local mod/modpack folder for GitHub."""

    success: bool
    message: str
    created_files: tuple[str, ...] = ()
    upgraded_files: tuple[str, ...] = ()
    skipped_files: tuple[str, ...] = ()


def _sanitize_pkg_name(raw_id: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", raw_id.lower()).strip("-") or "pytoningans-mod"


def _escape_toml_str(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


def _read_json(path: Path) -> dict[str, Any]:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _upgrade_pack_manifests(
    target_dir: Path, mod_id: str, author: str, app_ver: str
) -> tuple[list[str], str, str, str]:
    upgraded: list[str] = []
    pack_json: Path = target_dir / "pack.json"
    p_data: dict[str, Any] = _read_json(pack_json) if pack_json.is_file() else {}
    changed: bool = False

    defaults: dict[str, Any] = {
        "id": mod_id,
        "name": mod_id,
        "version": "1.0.0",
        "description": "",
    }
    for key, val in defaults.items():
        if not p_data.get(key):
            p_data[key] = val
            changed = True

    if author and not p_data.get("author"):
        p_data["author"] = author
        changed = True
    if p_data.get("app_version") != app_ver:
        p_data["app_version"] = app_ver
        changed = True

    sub_mods: list[str] = scan_pack_sub_mods(target_dir)
    if p_data.get("sub_mods") != sub_mods:
        p_data["sub_mods"] = sub_mods
        changed = True

    if changed:
        _write_json(pack_json, p_data)
        upgraded.append("pack.json")

    for sub_cfg in target_dir.rglob("config.json"):
        if any(part.startswith(".") or part == "__pycache__" for part in sub_cfg.parts):
            continue
        try:
            c_data: dict[str, Any] = _read_json(sub_cfg)
        except Exception:
            continue
        sub_changed: bool = False
        raw_ver = c_data.get("version")
        cur_cfg_ver: int = int(raw_ver) if isinstance(raw_ver, int) else 0
        if cur_cfg_ver < CURRENT_CONFIG_VERSION:
            c_data["version"] = CURRENT_CONFIG_VERSION
            sub_changed = True
        if c_data.get("app_version") != app_ver:
            c_data["app_version"] = app_ver
            sub_changed = True
        if sub_changed:
            _write_json(sub_cfg, c_data)
            upgraded.append(sub_cfg.relative_to(target_dir).as_posix())

    title: str = str(p_data.get("name") or mod_id)
    version: str = str(p_data.get("version") or "1.0.0")
    desc: str = str(p_data.get("description") or f"A PyToNingans modpack ({title}).")
    return upgraded, title, version, desc


def _upgrade_standalone_manifest(
    target_dir: Path, mod_id: str, author: str, app_ver: str
) -> tuple[list[str], str, str, str]:
    upgraded: list[str] = []
    cfg_path: Path = target_dir / "config.json"
    if not cfg_path.is_file():
        return upgraded, mod_id, "1.0.0", f"A PyToNingans mod ({mod_id})."

    try:
        c_data: dict[str, Any] = _read_json(cfg_path)
    except Exception:
        return upgraded, mod_id, "1.0.0", f"A PyToNingans mod ({mod_id})."

    changed: bool = False
    raw_ver = c_data.get("version")
    cur_cfg_ver: int = int(raw_ver) if isinstance(raw_ver, int) else 0
    if cur_cfg_ver < CURRENT_CONFIG_VERSION:
        c_data["version"] = CURRENT_CONFIG_VERSION
        changed = True
    if c_data.get("app_version") != app_ver:
        c_data["app_version"] = app_ver
        changed = True
    if not c_data.get("mod_version"):
        c_data["mod_version"] = "1.0.0"
        changed = True
    if author and not c_data.get("author"):
        c_data["author"] = author
        changed = True

    if changed:
        _write_json(cfg_path, c_data)
        upgraded.append("config.json")

    title: str = str(c_data.get("name") or mod_id)
    version: str = str(c_data.get("mod_version") or "1.0.0")
    desc: str = str(c_data.get("description") or f"A PyToNingans mod ({title}).")
    return upgraded, title, version, desc


def _upgrade_pyproject_toml(target_dir: Path) -> bool:
    """Non-destructively appends `[tool.pyright]` if missing from `pyproject.toml`."""
    pyproject_path: Path = target_dir / "pyproject.toml"
    if not pyproject_path.is_file():
        return False
    content: str = pyproject_path.read_text(encoding="utf-8")
    if "[tool.pyright]" in content:
        return False
    sep: str = "" if not content or content.endswith("\n") else "\n"
    pyproject_path.write_text(
        content + sep + _PYRIGHT_BLOCK, encoding="utf-8"
    )
    return True


def prepare_or_upgrade_mod_folder(
    target_dir: Path,
    *,
    mod_id: str,
    author: str = "",
) -> PrepareRepoResult:
    """Adds missing GitHub repo files and upgrades legacy manifests in `target_dir`."""
    if not target_dir.is_dir():
        return PrepareRepoResult(
            success=False,
            message=f"Target folder does not exist: {target_dir}",
        )

    app_ver: str = get_app_version()
    is_pack: bool = (target_dir / "pack.json").is_file()
    if is_pack:
        upgraded, title, version, desc = _upgrade_pack_manifests(
            target_dir, mod_id, author, app_ver
        )
    else:
        upgraded, title, version, desc = _upgrade_standalone_manifest(
            target_dir, mod_id, author, app_ver
        )

    if upgraded:
        ModPackRegistry.clear()
        invalidate_mod_list_cache()

    created: list[str] = []
    skipped: list[str] = []

    files_to_create: tuple[tuple[str, str], ...] = (
        (".gitignore", _GITIGNORE_CONTENT),
        (
            "pyproject.toml",
            _PYPROJECT_TEMPLATE.format(
                pkg_name=_sanitize_pkg_name(mod_id),
                version=_escape_toml_str(version),
                description=_escape_toml_str(desc),
            ),
        ),
        (
            "README.md",
            _README_TEMPLATE.format(
                title=title,
                description=desc,
                author=author or "Community Creator",
                kind="Modpack" if is_pack else "Standalone Mod",
                version=version,
            ),
        ),
    )

    for rel_name, content in files_to_create:
        dest: Path = target_dir / rel_name
        if dest.exists():
            if rel_name == "pyproject.toml" and _upgrade_pyproject_toml(target_dir):
                upgraded.append(rel_name)
            else:
                skipped.append(rel_name)
        else:
            dest.write_text(content, encoding="utf-8")
            created.append(rel_name)

    existing_icon = next(
        (fname for fname in ICON_FILENAMES if (target_dir / fname).is_file()),
        None,
    )
    if existing_icon is not None:
        skipped.append(existing_icon)
    else:
        icon_path = export_default_icon_png(target_dir)
        if icon_path is not None:
            created.append(icon_path.name)

    parts: list[str] = []
    if created:
        parts.append(f"Created: {', '.join(created)}")
    if upgraded:
        parts.append(f"Upgraded: {', '.join(upgraded)}")
    if skipped:
        parts.append(f"Kept existing: {', '.join(skipped)}")
    summary: str = (
        "\n".join(parts)
        if parts
        else "Folder is already up to date with all GitHub repo files."
    )
    return PrepareRepoResult(
        success=True,
        message=summary,
        created_files=tuple(created),
        upgraded_files=tuple(upgraded),
        skipped_files=tuple(skipped),
    )
