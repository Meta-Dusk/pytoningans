from __future__ import annotations

import importlib
import importlib.util
import inspect, pkgutil, sys
from pathlib import Path
from typing import TYPE_CHECKING, Optional, cast

from ..constants import EntityType
from .script_imports import (
    ensure_package_chain,
    is_module_under_roots,
    load_mods_enum_module,
    resolve_behavior_script_path,
    sanitize_module_ident,
    scoped_script_import_context,
)

if TYPE_CHECKING:
    from types import ModuleType
    from ..api import BaseBehavior
    from .modpack import ModPack


_LOADED_MOD_MODULES: dict[str, list[str]] = {}


_KNOWN_API_SUBMODULES: tuple[str, ...] = (
    "types",
    "components",
    "behaviors",
    "modpack",
    "ui",
    "protocol",
    "protocol.core",
    "protocol.core.entity_manager",
    "protocol.core.mod",
    "protocol.core.world",
    "protocol.entity",
    "protocol.entity.base_entity",
    "protocol.entity.base_item",
    "protocol.entity.base_structure",
    "protocol.entity.living_entity",
    "protocol.particle",
    "protocol.particle.animated_particle",
    "protocol.particle.particle",
    "protocol.particle.particle_configs",
    "protocol.particle.particle_emitter",
    "protocol.particle.particle_manager",
    "protocol.particle.particle_presets",
    "protocol.particle.shapes",
)


def register_api_aliases() -> None:
    """
    Guarantees that `import api` and any `api.*` submodule (such as `api.protocol`,
    `api.protocol.entity`, etc.) resolve directly to the engine's core API in memory.
    """
    import pytoningans.core.api as core_api

    sys.modules["api"] = core_api
    prefix: str = f"{core_api.__name__}."

    for sub_name in _KNOWN_API_SUBMODULES:
        mod = importlib.import_module(f"{prefix}{sub_name}")
        sys.modules[f"api.{sub_name}"] = mod
        if sub_name == "protocol":
            sys.modules["api.protocols"] = mod

    api_paths = getattr(core_api, "__path__", None)
    if api_paths is not None:
        try:
            for _, full_name, _ in pkgutil.walk_packages(api_paths, prefix=prefix):
                rel_name: str = full_name.removeprefix(prefix)
                alias_name: str = f"api.{rel_name}"
                if alias_name not in sys.modules:
                    mod = importlib.import_module(full_name)
                    sys.modules[alias_name] = mod
        except Exception:
            pass


def unload_mod_behavior_modules(mod_folder_name: Optional[str] = None) -> None:
    """Removes tracked mod-local behavior modules from `sys.modules`."""
    if mod_folder_name is not None:
        for mod_name in _LOADED_MOD_MODULES.pop(mod_folder_name, []):
            sys.modules.pop(mod_name, None)
        return
    for names in _LOADED_MOD_MODULES.values():
        for mod_name in names:
            sys.modules.pop(mod_name, None)
    _LOADED_MOD_MODULES.clear()


def _load_animations_module(
    mod_folder_name: str, mod_path: Path
) -> Optional[ModuleType]:
    animations_path: Path = mod_path / "animations.py"
    if not animations_path.is_file():
        return None
    anim_spec = importlib.util.spec_from_file_location(
        f"mod_animations_{sanitize_module_ident(mod_folder_name)}",
        str(animations_path),
    )
    if anim_spec is None or anim_spec.loader is None:
        return None
    anim_module = importlib.util.module_from_spec(anim_spec)
    anim_spec.loader.exec_module(anim_module)
    return anim_module


def _build_behavior_extra_modules(
    mod_folder_name: str,
    mod_path: Path,
    pack: Optional[ModPack],
) -> dict[str, ModuleType]:
    extras: dict[str, ModuleType] = {}
    if pack is not None and pack._local_modules:
        extras.update(pack._local_modules)

    mods_dir: Path = pack.folder_path.parent if pack is not None else mod_path.parent
    mods_mod = load_mods_enum_module(mods_dir)
    if mods_mod is not None:
        extras["mods"] = mods_mod
    anim_mod = _load_animations_module(mod_folder_name, mod_path)
    if anim_mod is not None:
        extras["animations"] = anim_mod

    if pack is None or pack.script_module is None:
        return extras

    script_stem: str = Path(pack.manifest.shared_script or "pack.py").stem
    extras["pack"] = pack.script_module
    if script_stem and script_stem != "pack":
        extras[script_stem] = pack.script_module
    return extras


def compile_behavior_mod(
    mod_folder_name: str,
    mod_path: Path,
    entity_type: str,
    pack: Optional[ModPack] = None,
    *,
    behavior_script: str = "",
) -> Optional[BaseBehavior]:
    """
    Compiles and instantiates the custom behavior class from a mod's behavior
    script (`behavior.py`, `behavior/__init__.py`, or `config.json` path).
    Supports sibling helper modules and nested subfolders without collisions.
    """
    behavior_path: Optional[Path] = resolve_behavior_script_path(
        mod_path, behavior_script
    )
    if behavior_path is None:
        return None

    try:
        register_api_aliases()
        unload_mod_behavior_modules(mod_folder_name)

        registered_names: list[str] = []
        root_pkg: str = f"_pyt_mod_{sanitize_module_ident(mod_folder_name)}"
        full_mod_name: str = ensure_package_chain(
            root_pkg, mod_path, behavior_path, registered_names
        )
        search_locs: Optional[list[str]] = (
            [str(behavior_path.parent)]
            if behavior_path.name == "__init__.py"
            else None
        )
        spec = importlib.util.spec_from_file_location(
            full_mod_name,
            str(behavior_path),
            submodule_search_locations=search_locs,
        )
        if spec is None or spec.loader is None:
            return None

        module = importlib.util.module_from_spec(spec)
        sys.modules[full_mod_name] = module
        if full_mod_name not in registered_names:
            registered_names.append(full_mod_name)

        search_dirs: list[Path] = [behavior_path.parent, mod_path]
        owned_roots: list[Path] = [mod_path]
        if pack is not None:
            search_dirs.append(pack.folder_path)
            owned_roots.append(pack.folder_path)

        extras = _build_behavior_extra_modules(mod_folder_name, mod_path, pack)
        captured: dict[str, ModuleType] = {}
        with scoped_script_import_context(
            search_dirs,
            owned_roots=owned_roots,
            extra_modules=extras,
            isolated_roots=owned_roots,
            captured_modules=captured,
        ) as newly_owned:
            spec.loader.exec_module(module)

        pack_roots: tuple[Path, ...] = (
            (pack.folder_path.resolve(),) if pack is not None else ()
        )
        submod_roots: tuple[Path, ...] = (mod_path.resolve(),)
        for cap_name, cap_mod in captured.items():
            if pack is not None:
                in_pack = is_module_under_roots(cap_mod, pack_roots)
                in_submod = is_module_under_roots(cap_mod, submod_roots)
                if in_pack and not in_submod:
                    pack._local_modules[cap_name] = cap_mod

        for owned_name in newly_owned:
            loaded_mod: Optional[ModuleType] = sys.modules.get(owned_name)
            if pack is not None and loaded_mod is not None:
                if is_module_under_roots(loaded_mod, pack_roots):
                    if owned_name not in pack._registered_module_names:
                        pack._registered_module_names.append(owned_name)
                    continue
            if owned_name not in registered_names:
                registered_names.append(owned_name)

        _LOADED_MOD_MODULES[mod_folder_name] = registered_names

        target_base_name: str = "BaseEntityBehavior"
        if entity_type == EntityType.STRUCTURE:
            target_base_name = "BaseStructureBehavior"
        elif entity_type == EntityType.ITEM:
            target_base_name = "BaseItemBehavior"

        for _, obj in inspect.getmembers(module, inspect.isclass):
            mro_names: list[str] = [base.__name__ for base in inspect.getmro(obj)]
            if target_base_name in mro_names and obj.__name__ != target_base_name:
                return cast("BaseBehavior", obj())

    except Exception as e:
        print(f"Failed to load behavior script for {mod_folder_name}: {e}")

    return None

