from __future__ import annotations

import importlib
import importlib.util
import inspect, pkgutil, sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, cast

from ..constants import EntityType

if TYPE_CHECKING:
    from ..api import BaseBehavior
    from .modpack import ModPack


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


def compile_behavior_mod(
    mod_folder_name: str,
    mod_path: Path,
    entity_type: str,
    pack: Optional[ModPack] = None,
) -> Optional[BaseBehavior]:
    """Compiles and instantiates the custom behavior class from a mod's behavior.py."""
    behavior_path: Path = mod_path / "behavior.py"
    if not behavior_path.exists():
        return None

    try:
        register_api_aliases()

        prev_animations = sys.modules.get("animations")
        animations_path: Path = mod_path / "animations.py"
        if animations_path.is_file():
            anim_spec = importlib.util.spec_from_file_location(
                f"mod_animations_{mod_folder_name}", str(animations_path)
            )
            if anim_spec is not None and anim_spec.loader is not None:
                anim_module = importlib.util.module_from_spec(anim_spec)
                anim_spec.loader.exec_module(anim_module)
                sys.modules["animations"] = anim_module

        prev_pack_mods: dict[str, object] = {}
        bound_pack_names: list[str] = []
        if pack is not None and pack.script_module is not None:
            script_stem: str = Path(pack.manifest.shared_script or "pack.py").stem
            names_to_bind: list[str] = ["pack"]
            if script_stem and script_stem != "pack":
                names_to_bind.append(script_stem)
            for name in names_to_bind:
                if name in sys.modules:
                    prev_pack_mods[name] = sys.modules[name]
                sys.modules[name] = pack.script_module
                bound_pack_names.append(name)

        try:
            spec = importlib.util.spec_from_file_location(
                f"mod_behavior_{mod_folder_name}", str(behavior_path)
            )
            if spec is None or spec.loader is None:
                return None

            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        finally:
            if prev_animations is None:
                sys.modules.pop("animations", None)
            else:
                sys.modules["animations"] = prev_animations
            for name in bound_pack_names:
                if name in prev_pack_mods:
                    sys.modules[name] = cast(Any, prev_pack_mods[name])
                else:
                    sys.modules.pop(name, None)
        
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
        print(f"Failed to load behavior.py for {mod_folder_name}: {e}")

    return None

