"""Scoped multi-file and subfolder import helpers for mods and modpacks."""
from __future__ import annotations

import re, sys
import importlib.util
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence
    from importlib.machinery import ModuleSpec


def sanitize_module_ident(raw: str) -> str:
    """Converts a folder or mod identifier into a valid Python module segment."""
    cleaned: str = re.sub(r"\W+", "_", raw).strip("_") or "mod"
    if cleaned[0].isdigit():
        return f"m_{cleaned}"
    return cleaned


def resolve_relative_script_path(
    root_dir: Path, raw_script: str, default_name: str
) -> Path:
    """
    Resolves a relative script path (or package folder with `__init__.py`)
    strictly inside `root_dir`, preventing path traversal outside `root_dir`.
    """
    resolved_root: Path = root_dir.resolve()
    rel_text: str = raw_script.strip().replace("\\", "/") or default_name
    candidate: Path = (resolved_root / rel_text).resolve()

    if candidate != resolved_root and resolved_root not in candidate.parents:
        return resolved_root / default_name

    if candidate.is_dir():
        init_file: Path = candidate / "__init__.py"
        if init_file.is_file():
            return init_file
    return candidate


def resolve_behavior_script_path(
    mod_path: Path, configured_script: str = ""
) -> Optional[Path]:
    """
    Resolves a mod's behavior entrypoint script:
    1. Explicit `behavior_script` relative path from `config.json`, if provided.
    2. Default `behavior.py` inside `mod_path`.
    3. Package-style `behavior/__init__.py` inside `mod_path`.
    """
    if configured_script.strip():
        explicit: Path = resolve_relative_script_path(
            mod_path, configured_script, "behavior.py"
        )
        return explicit if explicit.is_file() else None

    default_file: Path = mod_path / "behavior.py"
    if default_file.is_file():
        return default_file

    pkg_init: Path = mod_path / "behavior" / "__init__.py"
    if pkg_init.is_file():
        return pkg_init
    return None


def _ensure_single_package(
    pkg_name: str,
    pkg_dir: Path,
    registered_names: list[str],
    parent_pkg: Optional[ModuleType] = None,
    attr_name: str = "",
) -> ModuleType:
    existing: Optional[ModuleType] = sys.modules.get(pkg_name)
    if existing is None:
        pkg = ModuleType(pkg_name)
        pkg.__path__ = [str(pkg_dir)]
        pkg.__package__ = pkg_name
        sys.modules[pkg_name] = pkg
        if pkg_name not in registered_names:
            registered_names.append(pkg_name)
    else:
        pkg = existing
        cur_paths = list(getattr(pkg, "__path__", []))
        dir_str: str = str(pkg_dir)
        if dir_str not in cur_paths:
            cur_paths.append(dir_str)
            pkg.__path__ = cur_paths

    if parent_pkg is not None and attr_name:
        setattr(parent_pkg, attr_name, pkg)
    return pkg


def ensure_package_chain(
    root_pkg_name: str,
    root_dir: Path,
    script_path: Path,
    registered_names: list[str],
) -> str:
    """
    Ensures `root_pkg_name` and intermediate sub-package modules exist in
    `sys.modules`, returning the full dotted module name for `script_path`.
    """
    resolved_root: Path = root_dir.resolve()
    resolved_script: Path = script_path.resolve()
    curr_pkg: ModuleType = _ensure_single_package(
        root_pkg_name, resolved_root, registered_names
    )
    curr_name: str = root_pkg_name
    curr_dir: Path = resolved_root

    rel_parts: tuple[str, ...] = resolved_script.relative_to(resolved_root).parts
    for part in rel_parts[:-1]:
        seg: str = sanitize_module_ident(part)
        curr_dir = curr_dir / part
        curr_name = f"{curr_name}.{seg}"
        curr_pkg = _ensure_single_package(
            curr_name, curr_dir, registered_names, curr_pkg, seg
        )

    if resolved_script.name == "__init__.py":
        return curr_name
    stem: str = sanitize_module_ident(resolved_script.stem)
    full_name: str = f"{curr_name}.{stem}"
    if full_name not in registered_names:
        registered_names.append(full_name)
    return full_name


def _path_is_under(raw_path: str, roots: tuple[Path, ...]) -> bool:
    try:
        resolved: Path = Path(raw_path).resolve()
    except OSError:
        return False
    return any(resolved == r or r in resolved.parents for r in roots)


def is_module_under_roots(module: object, roots: tuple[Path, ...]) -> bool:
    """Returns True if `module`'s `__file__` or `__path__` resides inside `roots`."""
    if not roots:
        return False
    mod_file = getattr(module, "__file__", None)
    if isinstance(mod_file, str) and mod_file and _path_is_under(mod_file, roots):
        return True
    mod_path = getattr(module, "__path__", None)
    if mod_path is not None:
        return any(
            isinstance(p, str) and _path_is_under(p, roots)
            for p in mod_path
        )
    return False


def _collect_local_top_level_names(search_dirs: Sequence[Path]) -> set[str]:
    names: set[str] = set()
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for entry in directory.iterdir():
            if entry.name.startswith(".") or entry.name == "__pycache__":
                continue
            if entry.is_file() and entry.suffix == ".py" and entry.stem != "__init__":
                names.add(entry.stem)
            elif entry.is_dir() and (entry / "__init__.py").is_file():
                names.add(entry.name)
    return names


def _should_shadow_cached(
    name: str,
    cached: ModuleType,
    owned_roots: tuple[Path, ...],
    extra_modules: dict[str, ModuleType],
) -> bool:
    if name in extra_modules or name in sys.builtin_module_names:
        return False
    if name == "api" or name.startswith(("api.", "pytoningans")):
        return False
    return not is_module_under_roots(cached, owned_roots)


def _restore_sys_modules(
    saved: dict[str, Optional[ModuleType]]
) -> None:
    for name, prev in saved.items():
        if prev is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev


def load_mods_enum_module(mods_dir: Path) -> Optional[ModuleType]:
    """
    Loads `<mods_dir>/mods.py` (the generated mod-ID enum module) so mod and
    modpack scripts can run `from mods import ...` reliably.
    """
    mods_py: Path = mods_dir / "mods.py"
    if not mods_py.is_file():
        return None
    resolved_mods_py: Path = mods_py.resolve()
    existing: Optional[ModuleType] = sys.modules.get("mods")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if isinstance(existing_file, str) and existing_file:
            if Path(existing_file).resolve() == resolved_mods_py:
                return existing
    spec: Optional[ModuleSpec] = importlib.util.spec_from_file_location(
        "mods", str(resolved_mods_py)
    )
    if spec is None or spec.loader is None:
        return None
    mod: ModuleType = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        return None
    return mod


@contextmanager
def scoped_script_import_context(
    search_dirs: Sequence[Path],
    *,
    owned_roots: Sequence[Path],
    extra_modules: Optional[dict[str, ModuleType]] = None,
    isolated_roots: Sequence[Path] = (),
    captured_modules: Optional[dict[str, ModuleType]] = None,
) -> Generator[list[str]]:
    """
    Temporarily adds `search_dirs` to `sys.path`, binds `extra_modules`, shadows
    conflicting cached sibling modules (and their submodules) from other mods,
    and tracks newly loaded modules owned by `owned_roots`.

    Any newly imported module living under `isolated_roots` (except internal
    `_pyt_pack_*` / `_pyt_mod_*` namespace modules) is removed from `sys.modules`
    on exit so separate packs and mods never collide on names like `scripts` or
    `scripts.models`. If `captured_modules` is provided, newly loaded owned
    modules are recorded there so a pack can re-bind them for its own sub-mods.
    """
    owned_tuple: tuple[Path, ...] = tuple(p.resolve() for p in owned_roots if p.exists())
    iso_tuple: tuple[Path, ...] = tuple(p.resolve() for p in isolated_roots if p.exists())
    extras: dict[str, ModuleType] = extra_modules or {}

    orig_path: list[str] = list(sys.path)
    prepend_dirs: list[str] = []
    for d in search_dirs:
        if not d.is_dir():
            continue
        ds: str = str(d.resolve())
        if ds not in prepend_dirs:
            prepend_dirs.append(ds)
    sys.path[:] = prepend_dirs + [p for p in orig_path if p not in prepend_dirs]

    saved_shadowed: dict[str, Optional[ModuleType]] = {}
    local_top_names: set[str] = _collect_local_top_level_names(search_dirs)
    if local_top_names:
        for key in list(sys.modules.keys()):
            top_name = key.split(".", 1)[0]
            if top_name not in local_top_names:
                continue
            cached: Optional[ModuleType] = sys.modules.get(key)
            if cached is not None and _should_shadow_cached(
                key, cached, owned_tuple, extras
            ):
                saved_shadowed[key] = sys.modules.pop(key)

    saved_extras: dict[str, Optional[ModuleType]] = {}
    for name, mod in extras.items():
        saved_extras[name] = sys.modules.get(name)
        sys.modules[name] = mod

    before_keys: set[str] = set(sys.modules.keys())
    newly_owned: list[str] = []
    try:
        yield newly_owned
    finally:
        for name in set(sys.modules.keys()) - before_keys:
            mod: Optional[ModuleType] = sys.modules.get(name)
            if mod is None:
                continue
            is_internal_ns = name.startswith(("_pyt_pack_", "_pyt_mod_"))
            if is_module_under_roots(mod, owned_tuple):
                newly_owned.append(name)
                if captured_modules is not None and not is_internal_ns:
                    captured_modules[name] = mod
            if not is_internal_ns and is_module_under_roots(mod, iso_tuple):
                sys.modules.pop(name, None)

        _restore_sys_modules(saved_extras)
        _restore_sys_modules(saved_shadowed)
        sys.path[:] = orig_path
