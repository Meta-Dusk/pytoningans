"""
PyToNingans Modpack Architecture (Tier 2 Content Packs)
=======================================================
Provides discovery, manifest parsing, runtime shared state, and dynamic loading
for bundled packs containing multiple entities, items, and structures.
"""
from __future__ import annotations

import importlib.util
import inspect, json, sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, Optional, cast

from ..api.modpack import ModPackConfig
from .behavior_loader import register_api_aliases

if TYPE_CHECKING:
    from ..entity import BaseEntity
    from ..api import BaseModPack, PackMenuAction, IBaseEntity


class ModPack:
    """Runtime instance of a loaded content pack."""

    def __init__(self, manifest: ModPackConfig, folder_path: Path) -> None:
        self.manifest: ModPackConfig = manifest
        self.folder_path: Path = folder_path
        self.controller: Optional[BaseModPack] = None
        self.script_module: Optional[ModuleType] = None
        self._registered_module_names: list[str] = []
        self.shared_state: dict[str, Any] = {}
        
        self.entities: dict[str, tuple[str, str]] = {}
        """Mapping of sub_id -> (display_name, entity_type)"""

    @property
    def id(self) -> str:
        return self.manifest.id

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def version(self) -> str:
        return self.manifest.version

    @property
    def app_version(self) -> str:
        return self.manifest.app_version

    @property
    def author(self) -> str:
        return self.manifest.author

    @property
    def description(self) -> str:
        return self.manifest.description

    def on_entity_spawned(self, entity: BaseEntity) -> None:
        """Notifies the pack controller when one of its child entities is spawned."""
        if self.controller is None: return
        try:
            self.controller.on_entity_spawned(cast("IBaseEntity", entity))
        except Exception as e:
            print(f"Error in {self.id} on_entity_spawned: {e}")

    def get_context_menu_actions(self, entity: BaseEntity) -> list[PackMenuAction]:
        """
        Collects custom context menu actions defined by the pack controller for this entity.
        """
        if self.controller is not None:
            try:
                return self.controller.get_context_menu_actions(cast("IBaseEntity", entity))
            except Exception as e:
                print(f"Error in {self.id} get_context_menu_actions: {e}")
        return []


def load_pack_manifest(pack_dir: Path) -> Optional[ModPackConfig]:
    """Reads and parses pack.json from pack_dir. Returns None if invalid or missing."""
    manifest_path: Path = pack_dir / "pack.json"
    if not manifest_path.exists():
        return None

    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)

        pack_id: str = data.get("id", pack_dir.name).strip() or pack_dir.name
        pack_name: str = data.get("name", pack_id).strip() or pack_id
        version: str = str(data.get("version", "1.0.0"))
        app_version: str = str(data.get("app_version") or "").strip()
        author: str = data.get("author", "")
        description: str = data.get("description", "")
        shared_script: str = data.get("shared_script", "pack.py")
        tags: list[str] = [
            t.lower().strip() for t in data.get("tags", [])
            if isinstance(t, str) and t.strip()
        ]
        sub_mods: list[str] = [
            s.strip() for s in data.get("sub_mods", [])
            if isinstance(s, str) and s.strip()
        ]

        return ModPackConfig(
            id=pack_id,
            name=pack_name,
            version=version,
            app_version=app_version,
            author=author,
            description=description,
            shared_script=shared_script,
            tags=tags,
            sub_mods=sub_mods,
        )
    except Exception as e:
        print(f"Failed to read pack.json at {pack_dir}: {e}")
        return None


def sync_pack_manifest(pack_dir: Path) -> Optional[dict[str, Any]]:
    """
    Re-scans pack_dir for valid sub-mods and updates pack.json's 'sub_mods' field
    in place while preserving all other manifest fields.
    Returns the updated manifest dict, or None if pack.json does not exist or failed.
    """
    manifest_path: Path = pack_dir / "pack.json"
    if not manifest_path.exists():
        return None

    try:
        from .discovery import scan_pack_sub_mods

        data: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        sub_mods: list[str] = scan_pack_sub_mods(pack_dir)
        data["sub_mods"] = sub_mods
        manifest_path.write_text(json.dumps(data, indent=4), encoding="utf-8")

        pack_id: str = str(data.get("id", pack_dir.name)).strip() or pack_dir.name
        cached: Optional[ModPack] = ModPackRegistry.get_pack(pack_id)
        if cached is not None:
            cached.manifest.sub_mods = sub_mods

        return data
    except Exception as e:
        print(f"Failed to sync pack.json at {pack_dir}: {e}")
        return None


@dataclass(frozen=True, slots=True, kw_only=True)
class LoadedPackScript:
    """Lightweight DTO returned when dynamically loading a modpack controller script."""

    controller: Optional[BaseModPack] = None
    module: Optional[ModuleType] = None
    registered_names: list[str] = field(default_factory=list)


def load_pack_script(
    manifest: ModPackConfig, pack_dir: Path
) -> LoadedPackScript:
    """
    Dynamically loads `pack.py` (or `manifest.shared_script`), registers it in
    `sys.modules` so sub-mods share the same live module/globals, and instantiates
    any `BaseModPack` subclass found inside it.
    """
    script_name: str = manifest.shared_script or "pack.py"
    script_path: Path = pack_dir / script_name
    if not script_path.exists():
        return LoadedPackScript()

    registered_names: list[str] = []
    try:
        register_api_aliases()

        module_name: str = f"modpack_controller_{manifest.id}"
        spec = importlib.util.spec_from_file_location(module_name, str(script_path))
        if spec is None or spec.loader is None:
            return LoadedPackScript()

        module: ModuleType = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        registered_names.append(module_name)

        script_stem: str = script_path.stem or "pack"
        for pkg_name in (pack_dir.name, manifest.id):
            if not pkg_name or not pkg_name.isidentifier():
                continue
            pkg_mod: Optional[ModuleType] = sys.modules.get(pkg_name)
            if pkg_mod is None:
                pkg_mod = ModuleType(pkg_name)
                pkg_mod.__path__ = [str(pack_dir)]
                sys.modules[pkg_name] = pkg_mod
                if pkg_name not in registered_names:
                    registered_names.append(pkg_name)
            setattr(pkg_mod, script_stem, module)

            qualified_name: str = f"{pkg_name}.{script_stem}"
            sys.modules[qualified_name] = module
            if qualified_name not in registered_names:
                registered_names.append(qualified_name)

        spec.loader.exec_module(module)

        target_base_name: str = "BaseModPack"
        for _, obj in inspect.getmembers(module, inspect.isclass):
            mro_names: list[str] = [base.__name__ for base in inspect.getmro(obj)]
            if target_base_name in mro_names and obj.__name__ != target_base_name:
                pack_cls = cast(type["BaseModPack"], obj)
                instance: BaseModPack
                try:
                    instance = pack_cls(pack_info=manifest)
                except TypeError:
                    instance = pack_cls()
                instance.pack_info = manifest
                instance.on_pack_loaded()
                return LoadedPackScript(
                    controller=instance,
                    module=module,
                    registered_names=registered_names,
                )

        return LoadedPackScript(module=module, registered_names=registered_names)

    except Exception as e:
        print(f"Failed to load pack script {script_name} for pack '{manifest.id}': {e}")

    return LoadedPackScript(registered_names=registered_names)


def compile_pack_controller(
    manifest: ModPackConfig, pack_dir: Path
) -> Optional[BaseModPack]:
    """
    Dynamically loads and instantiates the BaseModPack
    subclass from the pack's shared script.
    """
    return load_pack_script(manifest, pack_dir).controller


class ModPackRegistry:
    """Global registry maintaining shared ModPack runtime instances in memory."""

    _active_packs: dict[str, ModPack] = {}

    @classmethod
    def get_or_load(cls, pack_dir: Path) -> Optional[ModPack]:
        """Returns the cached ModPack instance or loads it from disk."""
        manifest: Optional[ModPackConfig] = load_pack_manifest(pack_dir)
        if manifest is None:
            return None

        if manifest.id in cls._active_packs:
            cached: ModPack = cls._active_packs[manifest.id]
            if (
                cached.manifest.version != manifest.version or
                cached.manifest.app_version != manifest.app_version
            ):
                cached.manifest = manifest
            return cached

        pack = ModPack(manifest=manifest, folder_path=pack_dir)
        loaded = load_pack_script(manifest, pack_dir)
        pack.script_module = loaded.module
        pack._registered_module_names = loaded.registered_names
        if loaded.controller is not None:
            pack.controller = loaded.controller
            pack.shared_state = loaded.controller.shared_state

        cls._active_packs[manifest.id] = pack
        return pack

    @classmethod
    def get_pack(cls, pack_id: str) -> Optional[ModPack]:
        """Retrieves a cached ModPack by id if loaded."""
        return cls._active_packs.get(pack_id)

    @classmethod
    def get_all_packs(cls) -> dict[str, ModPack]:
        """Returns a shallow copy of all currently loaded ModPack instances."""
        return dict(cls._active_packs)

    @classmethod
    def clear(cls) -> None:
        """Clears all cached active modpack runtime instances."""
        for pack in cls._active_packs.values():
            for mod_name in pack._registered_module_names:
                sys.modules.pop(mod_name, None)
        cls._active_packs.clear()

