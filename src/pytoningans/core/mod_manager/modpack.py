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

from ..api.modpack import (
    ModPackConfig,
    ModPackType,
    normalize_pack_type,
)
from .behavior_loader import register_api_aliases
from .dependencies import normalize_dependency_list
from .script_imports import (
    ensure_package_chain,
    load_mods_enum_module,
    resolve_relative_script_path,
    sanitize_module_ident,
    scoped_script_import_context,
)

if TYPE_CHECKING:
    from ..entity import BaseEntity
    from ..entity_manager import EntityManager
    from ..api import BaseBehavior, BaseModPack, PackMenuAction, IBaseEntity, IEntityManager


class ModPack:
    """Runtime instance of a loaded content pack."""

    def __init__(self, manifest: ModPackConfig, folder_path: Path) -> None:
        self.manifest: ModPackConfig = manifest
        self.folder_path: Path = folder_path
        self.controller: Optional[BaseModPack] = None
        self.script_module: Optional[ModuleType] = None
        self._registered_module_names: list[str] = []
        self._local_modules: dict[str, ModuleType] = {}
        self.shared_state: dict[str, Any] = {}
        
        self.entities: dict[str, tuple[str, str]] = {}
        """Mapping of sub_id -> (display_name, entity_type)"""

    @property
    def id(self) -> str:
        return self.manifest.id

    @property
    def pack_type(self) -> ModPackType:
        return self.manifest.pack_type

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
    def author_id(self) -> str:
        return self.manifest.author_id

    @property
    def requires_sandbox(self) -> bool:
        return bool(
            self.manifest.requires_sandbox
            or (
                self.controller is not None
                and bool(getattr(self.controller, "requires_sandbox", False))
            )
        )

    @property
    def description(self) -> str:
        return self.manifest.description

    def on_update(self, dt: int) -> None:
        """Forwards the global engine tick (`dt` ms) to the pack controller."""
        if self.controller is None:
            return
        if (
            self.controller.entity_manager is None and
            ModPackRegistry._entity_manager is not None
        ):
            self.controller.entity_manager = cast(
                "IEntityManager", ModPackRegistry._entity_manager
            )
        try:
            self.controller.on_update(dt)
        except Exception as e:
            print(f"Error in {self.id} on_update: {e}")

    def on_entity_spawned(self, entity: BaseEntity) -> None:
        """Notifies the pack controller when one of its child entities is spawned."""
        if self.controller is None: return
        if self.controller.entity_manager is None and entity.world is not None:
            self.controller.entity_manager = cast("IEntityManager", entity.world.entity_manager)
        try:
            self.controller.on_entity_spawned(cast("IBaseEntity", entity))
        except Exception as e:
            print(f"Error in {self.id} on_entity_spawned: {e}")

    def on_pack_unloaded(self) -> None:
        """Notifies the pack controller before unloading and stops pack-owned audio."""
        if self.controller is None:
            return
        try:
            self.controller.on_pack_unloaded()
        except Exception as e:
            print(f"Error in {self.id} on_pack_unloaded: {e}")
        try:
            self.controller.stop_sounds()
        except Exception:
            pass

    def get_menu_actions(self) -> list[PackMenuAction]:
        """Collects quick-launch actions for Control Panel -> Menu -> Mod Tools."""
        if self.controller is None:
            return []
        if (
            self.controller.entity_manager is None and
            ModPackRegistry._entity_manager is not None
        ):
            self.controller.entity_manager = cast(
                "IEntityManager", ModPackRegistry._entity_manager
            )
        try:
            result = self.controller.get_menu_actions()
            return list(result) if result else []
        except Exception as e:
            print(f"Error in {self.id} get_menu_actions: {e}")
            return []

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

    def get_entity_integrations(self, entity: BaseEntity) -> list[BaseBehavior]:
        """Collects cross-modpack `BaseBehavior` integrations for a spawning object."""
        if self.controller is None:
            return []
        if (
            self.controller.entity_manager is None and
            ModPackRegistry._entity_manager is not None
        ):
            self.controller.entity_manager = cast(
                "IEntityManager", ModPackRegistry._entity_manager
            )
        try:
            result = self.controller.get_entity_integrations(cast("IBaseEntity", entity))
            return list(result) if result else []
        except Exception as e:
            print(f"Error in {self.id} get_entity_integrations: {e}")
            return []

    def get_public_api(self) -> Optional[Any]:
        """Returns this pack controller's public integration API object, if any."""
        if self.controller is None:
            return None
        if (
            self.controller.entity_manager is None and
            ModPackRegistry._entity_manager is not None
        ):
            self.controller.entity_manager = cast(
                "IEntityManager", ModPackRegistry._entity_manager
            )
        try:
            return self.controller.get_public_api()
        except Exception as e:
            print(f"Error in {self.id} get_public_api: {e}")
            return None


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
        pack_type: ModPackType = normalize_pack_type(data.get("pack_type"))
        version: str = str(data.get("version", "1.0.0"))
        app_version: str = str(data.get("app_version") or "").strip()
        author: str = data.get("author", "")
        author_id: str = str(data.get("author_id") or "").strip()
        description: str = data.get("description", "")
        shared_script: str = data.get("shared_script", "pack.py")
        requires_sandbox: bool = bool(data.get("requires_sandbox", False))
        tags: list[str] = [
            t.lower().strip() for t in data.get("tags", [])
            if isinstance(t, str) and t.strip()
        ]
        sub_mods: list[str] = [
            s.strip() for s in data.get("sub_mods", [])
            if isinstance(s, str) and s.strip()
        ]
        dependencies: list[str] = normalize_dependency_list(data.get("dependencies"))
        optional_dependencies: list[str] = normalize_dependency_list(
            data.get("optional_dependencies")
        )

        return ModPackConfig(
            id=pack_id,
            name=pack_name,
            pack_type=pack_type,
            version=version,
            app_version=app_version,
            author=author,
            author_id=author_id,
            description=description,
            shared_script=shared_script,
            requires_sandbox=requires_sandbox,
            tags=tags,
            sub_mods=sub_mods,
            dependencies=dependencies,
            optional_dependencies=optional_dependencies,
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
        from .discovery import _iter_pack_sub_mod_dirs, _parse_mod_meta
        from .versioning import get_pack_compatibility

        data: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        discovered = _iter_pack_sub_mod_dirs(pack_dir)
        sub_mods: list[str] = [rel_name for _, rel_name, _ in discovered]
        data["sub_mods"] = sub_mods

        child_versions: list[tuple[Optional[str], Optional[int]]] = []
        for sub_dir, _, default_type in discovered:
            meta = _parse_mod_meta(sub_dir, default_type)
            child_versions.append((meta.app_version, meta.config_version))

        pack_compat = get_pack_compatibility(data.get("app_version"), child_versions)
        if not pack_compat.is_outdated and pack_compat.effective_app_version:
            data["app_version"] = pack_compat.effective_app_version

        manifest_path.write_text(json.dumps(data, indent=4), encoding="utf-8")

        pack_id: str = str(data.get("id", pack_dir.name)).strip() or pack_dir.name
        cached: Optional[ModPack] = ModPackRegistry.get_pack(pack_id)
        if cached is not None:
            cached.manifest.sub_mods = sub_mods
            if not pack_compat.is_outdated and pack_compat.effective_app_version:
                cached.manifest.app_version = pack_compat.effective_app_version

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
    local_modules: dict[str, ModuleType] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class PackScriptResult:
    """Lightweight DTO returned by modpack controller script creation/removal helpers."""

    success: bool
    message: str
    script_path: Optional[Path] = None


def build_pack_script_boilerplate(
    pack_name: str,
    *,
    pack_type: ModPackType | str = ModPackType.CONTENT,
) -> str:
    """Returns typed starter boilerplate for a modpack controller (`pack.py`)."""
    safe_name: str = (pack_name or "Modpack").replace('"""', "'''")
    kind: ModPackType = normalize_pack_type(pack_type)

    if kind == ModPackType.UI:
        return (
            f'"""UI / Tool pack controller for \'{safe_name}\'."""\n'
            "from typing import TYPE_CHECKING\n"
            "from api import BaseModPack, PackMenuAction\n\n"
            "if TYPE_CHECKING:\n"
            "    from api import IUIContainer\n\n\n"
            "class PackController(BaseModPack):\n"
            "    def on_pack_loaded(self) -> None:\n"
            "        self.shared_state['status'] = 'Active'\n\n"
            "    def on_pack_unloaded(self) -> None:\n"
            "        pass\n\n"
            "    def get_menu_actions(self) -> list[PackMenuAction]:\n"
            "        # Shown under Control Panel -> Menu -> Mod Tools\n"
            "        return [\n"
            "            PackMenuAction(\n"
            f"                label='Open {safe_name}',\n"
            "                callback=self._open_tool_window,\n"
            "                tooltip='Open this UI / Tool pack window',\n"
            "            )\n"
            "        ]\n\n"
            "    def _open_tool_window(self) -> None:\n"
            "        if self.entity_manager is None:\n"
            "            return\n"
            f"        win = self.entity_manager.ui.create_window('{safe_name}')\n"
            f"        win.add_label('Hello from {safe_name}!')\n"
            "        win.show()\n\n"
            "    def build_settings_ui(self, ui: IUIContainer) -> None:\n"
            f"        ui.add_label('{safe_name} settings')\n"
        )

    if kind == ModPackType.LIBRARY:
        return (
            f'"""Shared library pack controller for \'{safe_name}\'."""\n'
            "from typing import Any\n"
            "from api import BaseModPack\n\n\n"
            "class LibraryAPI:\n"
            f'    """Public helper API exposed by \'{safe_name}\'."""\n\n'
            "    def ping(self) -> str:\n"
            f"        return '{safe_name} is ready'\n\n\n"
            "class PackController(BaseModPack):\n"
            "    def on_pack_loaded(self) -> None:\n"
            "        self.api = LibraryAPI()\n\n"
            "    def on_pack_unloaded(self) -> None:\n"
            "        pass\n\n"
            "    def get_public_api(self) -> Any:\n"
            "        # Accessible from other mods via entity_manager.get_mod_api(pack_id)\n"
            "        return self.api\n"
        )

    if kind == ModPackType.EXTENSION:
        return (
            f'"""Engine / world extension controller for \'{safe_name}\'."""\n'
            "from typing import TYPE_CHECKING\n"
            "from api import BaseModPack, PackMenuAction\n\n"
            "if TYPE_CHECKING:\n"
            "    from api import BaseBehavior, IBaseEntity, IUIContainer\n\n\n"
            "class PackController(BaseModPack):\n"
            "    def on_pack_loaded(self) -> None:\n"
            "        self.shared_state['status'] = 'Active'\n\n"
            "    def on_pack_unloaded(self) -> None:\n"
            "        pass\n\n"
            "    def on_update(self, dt: int) -> None:\n"
            "        # Called on every global engine tick with elapsed milliseconds `dt`\n"
            "        pass\n\n"
            "    def get_entity_integrations(self, entity: IBaseEntity) -> list[BaseBehavior]:\n"
            "        # Attach additional behaviors to spawning entities, items, or structures\n"
            "        return []\n\n"
            "    def get_menu_actions(self) -> list[PackMenuAction]:\n"
            "        return []\n\n"
            "    def build_settings_ui(self, ui: IUIContainer) -> None:\n"
            f"        ui.add_label('{safe_name} extension controls')\n"
        )

    return (
        f'"""Shared runtime controller for modpack \'{safe_name}\'."""\n'
        "from typing import TYPE_CHECKING\n"
        "from api import BaseModPack, PackMenuAction\n\n"
        "if TYPE_CHECKING:\n"
        "    from api import IBaseEntity, IUIContainer\n\n\n"
        "class PackController(BaseModPack):\n"
        "    def on_pack_loaded(self) -> None:\n"
        "        # Initialize shared variables across all pack entities\n"
        "        self.shared_state['status'] = 'Active'\n\n"
        "    def on_pack_unloaded(self) -> None:\n"
        "        # Clean up timers, windows, or resources before unload\n"
        "        pass\n\n"
        "    def on_update(self, dt: int) -> None:\n"
        "        # Called on every global engine tick with elapsed milliseconds `dt`\n"
        "        pass\n\n"
        "    def on_entity_spawned(self, entity: IBaseEntity) -> None:\n"
        "        # Called when any entity belonging to this pack spawns\n"
        "        pass\n\n"
        "    def get_context_menu_actions(self, entity: IBaseEntity) -> list[PackMenuAction]:\n"
        "        # Return custom desktop context menu actions for pack entities\n"
        "        return []\n\n"
        "    def get_menu_actions(self) -> list[PackMenuAction]:\n"
        "        # Optional quick-launch actions under Control Panel -> Menu -> Mod Tools\n"
        "        return []\n\n"
        "    def build_settings_ui(self, ui: IUIContainer) -> None:\n"
        "        # Populate this pack's section inside Mod Settings if needed\n"
        "        pass\n"
    )


def get_pack_script_path(pack_dir: Path) -> Path:
    """Returns the resolved path to a modpack's controller script (default `pack.py`)."""
    manifest: Optional[ModPackConfig] = load_pack_manifest(pack_dir)
    raw_name: str = (
        manifest.shared_script
        if manifest is not None and manifest.shared_script
        else "pack.py"
    )
    return resolve_relative_script_path(pack_dir, raw_name, "pack.py")


def has_pack_script(pack_dir: Path) -> bool:
    """Returns True if the modpack's controller script file exists on disk."""
    return get_pack_script_path(pack_dir).is_file()


def create_pack_script(
    pack_dir: Path,
    *,
    pack_name: Optional[str] = None,
    overwrite: bool = False,
) -> PackScriptResult:
    """Creates a boilerplate modpack controller script (`pack.py`) in `pack_dir`."""
    if not pack_dir.is_dir():
        return PackScriptResult(
            success=False, message=f"Modpack folder not found: {pack_dir}"
        )

    script_path: Path = get_pack_script_path(pack_dir)
    if script_path.exists() and not overwrite:
        return PackScriptResult(
            success=False,
            message=f"Controller script '{script_path.name}' already exists.",
            script_path=script_path,
        )

    resolved_name: str = pack_name or ""
    manifest_path: Path = pack_dir / "pack.json"
    manifest: Optional[ModPackConfig] = (
        load_pack_manifest(pack_dir) if manifest_path.is_file() else None
    )
    resolved_pack_type: ModPackType = (
        manifest.pack_type if manifest is not None else ModPackType.CONTENT
    )
    if not resolved_name and manifest is not None:
        resolved_name = manifest.name
    if not resolved_name:
        resolved_name = pack_dir.name

    try:
        script_path.write_text(
            build_pack_script_boilerplate(
                resolved_name, pack_type=resolved_pack_type
            ),
            encoding="utf-8",
        )
        if manifest_path.is_file():
            data: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not str(data.get("shared_script") or "").strip():
                data["shared_script"] = script_path.name
                manifest_path.write_text(json.dumps(data, indent=4), encoding="utf-8")
        ModPackRegistry.clear()
        return PackScriptResult(
            success=True,
            message=f"Created controller script '{script_path.name}'.",
            script_path=script_path,
        )
    except Exception as e:
        return PackScriptResult(
            success=False,
            message=f"Failed to create controller script: {e}",
            script_path=script_path,
        )


def remove_pack_script(pack_dir: Path) -> PackScriptResult:
    """Removes the modpack controller script file from `pack_dir` if present."""
    script_path: Path = get_pack_script_path(pack_dir)
    if not script_path.is_file():
        return PackScriptResult(
            success=False,
            message=f"Controller script '{script_path.name}' does not exist.",
            script_path=script_path,
        )
    try:
        script_path.unlink()
        ModPackRegistry.clear()
        return PackScriptResult(
            success=True,
            message=f"Removed controller script '{script_path.name}'.",
            script_path=script_path,
        )
    except Exception as e:
        return PackScriptResult(
            success=False,
            message=f"Failed to remove controller script: {e}",
            script_path=script_path,
        )


def _instantiate_pack_controller(
    module: ModuleType, manifest: ModPackConfig
) -> Optional[BaseModPack]:
    target_base_name: str = "BaseModPack"
    for _, obj in inspect.getmembers(module, inspect.isclass):
        mro_names: list[str] = [base.__name__ for base in inspect.getmro(obj)]
        if target_base_name not in mro_names or obj.__name__ == target_base_name:
            continue
        pack_cls = cast(type["BaseModPack"], obj)
        instance: BaseModPack
        try:
            instance = pack_cls(pack_info=manifest)
        except TypeError:
            instance = pack_cls()
        instance.pack_info = manifest
        instance.on_pack_loaded()
        return instance
    return None


def _register_pack_aliases(
    pack_dir: Path,
    manifest: ModPackConfig,
    script_stem: str,
    module: ModuleType,
    registered_names: list[str],
) -> None:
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


def load_pack_script(
    manifest: ModPackConfig, pack_dir: Path
) -> LoadedPackScript:
    """
    Dynamically loads `pack.py` (or `manifest.shared_script`), registers it in
    `sys.modules` so sub-mods share the same live module/globals, and instantiates
    any `BaseModPack` subclass found inside it. Supports helper modules/subfolders.
    """
    raw_script: str = manifest.shared_script or "pack.py"
    script_path: Path = resolve_relative_script_path(pack_dir, raw_script, "pack.py")
    if not script_path.is_file():
        return LoadedPackScript()

    registered_names: list[str] = []
    try:
        register_api_aliases()

        root_pkg: str = f"_pyt_pack_{sanitize_module_ident(manifest.id)}"
        module_name: str = ensure_package_chain(
            root_pkg, pack_dir, script_path, registered_names
        )
        search_locs: Optional[list[str]] = (
            [str(script_path.parent)] if script_path.name == "__init__.py" else None
        )
        spec = importlib.util.spec_from_file_location(
            module_name,
            str(script_path),
            submodule_search_locations=search_locs,
        )
        if spec is None or spec.loader is None:
            return LoadedPackScript(registered_names=registered_names)

        module: ModuleType = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        if module_name not in registered_names:
            registered_names.append(module_name)

        script_stem: str = (
            script_path.parent.name
            if script_path.name == "__init__.py"
            else (script_path.stem or "pack")
        )
        _register_pack_aliases(
            pack_dir, manifest, script_stem, module, registered_names
        )

        extras: dict[str, ModuleType] = {}
        mods_mod = load_mods_enum_module(pack_dir.parent)
        if mods_mod is not None:
            extras["mods"] = mods_mod

        search_dirs: list[Path] = [script_path.parent, pack_dir]
        local_modules: dict[str, ModuleType] = {}
        with scoped_script_import_context(
            search_dirs,
            owned_roots=[pack_dir],
            extra_modules=extras,
            isolated_roots=[pack_dir],
            captured_modules=local_modules,
        ) as newly_owned:
            spec.loader.exec_module(module)

        for owned_name in newly_owned:
            if owned_name not in registered_names:
                registered_names.append(owned_name)

        controller: Optional[BaseModPack] = _instantiate_pack_controller(
            module, manifest
        )
        if controller is not None:
            controller._pack_dir = pack_dir
        return LoadedPackScript(
            controller=controller,
            module=module,
            registered_names=registered_names,
            local_modules=local_modules,
        )

    except Exception as e:
        print(f"Failed to load pack script {raw_script} for pack '{manifest.id}': {e}")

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
    _entity_manager: Optional[EntityManager] = None

    @classmethod
    def set_entity_manager(cls, manager: Optional[EntityManager]) -> None:
        """Binds the active EntityManager to all loaded and future pack controllers."""
        cls._entity_manager = manager
        api_manager: Optional[IEntityManager] = (
            cast("IEntityManager", manager) if manager is not None else None
        )
        for pack in cls._active_packs.values():
            if pack.controller is not None:
                pack.controller.entity_manager = api_manager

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
        pack._local_modules = dict(loaded.local_modules)
        if loaded.controller is not None:
            pack.controller = loaded.controller
            pack.shared_state = loaded.controller.shared_state
            if cls._entity_manager is not None:
                loaded.controller.entity_manager = cast("IEntityManager", cls._entity_manager)

        cls._active_packs[manifest.id] = pack
        return pack

    @classmethod
    def get_pack(cls, pack_id: str) -> Optional[ModPack]:
        """Retrieves a cached ModPack by id if loaded."""
        return cls._active_packs.get(pack_id)

    @classmethod
    def get_loaded_pack_ids(cls) -> set[str]:
        """Returns the IDs of all currently loaded ModPack runtime instances."""
        return set(cls._active_packs.keys())

    @classmethod
    def is_pack_loaded(cls, pack_id: str) -> bool:
        """Returns True if the given pack ID has a loaded runtime instance."""
        return pack_id in cls._active_packs

    @classmethod
    def get_all_packs(cls) -> dict[str, ModPack]:
        """Returns a shallow copy of all currently loaded ModPack instances."""
        return dict(cls._active_packs)

    @classmethod
    def any_pack_requires_sandbox(cls) -> bool:
        """Returns True if any loaded modpack declares `requires_sandbox`."""
        return any(pack.requires_sandbox for pack in cls._active_packs.values())

    @classmethod
    def unload_pack(cls, pack_id: str) -> None:
        """Unloads a single cached ModPack instance and its registered modules."""
        pack: Optional[ModPack] = cls._active_packs.pop(pack_id, None)
        if pack is None:
            return
        pack.on_pack_unloaded()
        for mod_name in pack._registered_module_names:
            sys.modules.pop(mod_name, None)
        pack._local_modules.clear()
        if cls._entity_manager is not None and not cls.any_pack_requires_sandbox():
            cls._entity_manager.deactivate_idle_sandboxes()

    @classmethod
    def clear(cls) -> None:
        """Clears all cached active modpack runtime instances."""
        packs: list[ModPack] = list(cls._active_packs.values())
        cls._active_packs.clear()
        for pack in packs:
            pack.on_pack_unloaded()
            for mod_name in pack._registered_module_names:
                sys.modules.pop(mod_name, None)
            pack._local_modules.clear()
        if cls._entity_manager is not None and not cls.any_pack_requires_sandbox():
            cls._entity_manager.deactivate_idle_sandboxes()

