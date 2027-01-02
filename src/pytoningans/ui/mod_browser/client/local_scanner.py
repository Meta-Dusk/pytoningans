"""Local mod/modpack discovery and installed status synchronization."""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ....core.config_schema import CURRENT_CONFIG_VERSION
from ....core.mod_manager import (
    ModPackType,
    get_available_mods_with_type,
    get_available_packs,
    get_pack_compatibility,
    get_pack_type_display,
    is_valid_account_uuid,
    normalize_dependency_list,
    pack_type_to_catalog_entity_type,
    resolve_mod_path,
)
from ....core.roles import is_developer_account
from ....utils import get_app_version
from ..auth import AuthManager
from ..models import CommunityModItem, parse_semver, resolve_author_avatar_source
from .base import ModBrowserClientBase

if TYPE_CHECKING:
    from ....core.mod_manager.modpack import ModPack
    from ..auth import UserProfile


def _resolve_local_author_meta(
    author: str,
    *,
    stored_author_id: Optional[str] = None,
) -> tuple[str, Optional[str], list[str], Optional[str], Optional[str]]:
    auth_mgr: AuthManager = AuthManager.get()
    current_user: Optional[UserProfile] = auth_mgr.current_user
    clean_id: str = (stored_author_id or "").strip()
    valid_id: bool = is_valid_account_uuid(clean_id)

    if current_user is not None and not current_user.id.startswith("local_"):
        matches_id: bool = valid_id and current_user.id == clean_id
        matches_name: bool = not valid_id and current_user.username == author
        if matches_id or matches_name:
            return (
                current_user.username,
                current_user.id,
                list(current_user.badges),
                current_user.github_username,
                current_user.effective_avatar_source,
            )

    if valid_id:
        profile = auth_mgr.fetch_public_profile(
            user_id=clean_id, username=author, fetch_remote=False
        )
        resolved_name: str = (
            str(profile.get("username") or "").strip() or author
            if profile
            else author
        )
        gh_handle: Optional[str] = (
            str(profile.get("github_username") or "").strip() or None
            if profile
            else None
        )
        avatar_src: Optional[str] = resolve_author_avatar_source(
            author_avatar_url=(
                str(profile.get("avatar_url") or "").strip() or None
                if profile
                else None
            ),
            author_github=gh_handle,
        )
        is_dev: bool = is_developer_account(user_id=clean_id, handle=resolved_name)
        badges: list[str] = (
            ["Developer", "Verified Creator"] if is_dev else ["Verified Creator"]
        )
        return resolved_name, clean_id, badges, gh_handle, avatar_src

    return author, None, [], None, None


def _read_config_json(path: Path) -> dict[str, Any]:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _extract_mod_version_and_cfg(config_data: dict[str, Any]) -> tuple[str, int]:
    if "mod_version" in config_data:
        ver = str(config_data["mod_version"])
    elif (
        "version" in config_data
        and isinstance(config_data["version"], str)
        and ("." in config_data["version"] or not config_data["version"].isdigit())
    ):
        ver = str(config_data["version"])
    else:
        ver = "1.0.0"

    raw_v = config_data.get("version")
    if isinstance(raw_v, int):
        cfg_ver: int = raw_v
    elif isinstance(raw_v, str) and raw_v.isdigit():
        cfg_ver = int(raw_v)
    else:
        cfg_ver = CURRENT_CONFIG_VERSION
    return ver, cfg_ver


def _dir_size_bytes(folder: Path, fallback: int) -> int:
    if not folder.exists():
        return fallback
    try:
        return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    except Exception:
        return fallback


def _collect_pack_children(
    folder: Path,
) -> tuple[list[str], list[tuple[Optional[str], Optional[int]]], Optional[int]]:
    contained: list[str] = []
    child_versions: list[tuple[Optional[str], Optional[int]]] = []
    min_cfg_ver: Optional[int] = None
    if not folder.exists():
        return contained, child_versions, min_cfg_ver

    for sub_category in ("entities", "items", "structures"):
        sub_dir: Path = folder / sub_category
        if not sub_dir.is_dir():
            continue
        for child in sub_dir.iterdir():
            if not child.is_dir() or child.name.startswith(("_", ".")):
                continue
            config: Path = child / "config.json"
            if not config.exists():
                contained.append(child.name)
                continue
            try:
                cfg_info: dict[str, Any] = _read_config_json(config)
                contained.append(str(cfg_info.get("name", child.name)))
                c_app: str = str(cfg_info.get("app_version") or "").strip()
                raw_cv = cfg_info.get("version", 1)
                c_cfg: int = int(raw_cv) if str(raw_cv).isdigit() else 1
                child_versions.append((c_app, c_cfg))
                if min_cfg_ver is None or c_cfg < min_cfg_ver:
                    min_cfg_ver = c_cfg
            except Exception:
                contained.append(child.name)
    return contained, child_versions, min_cfg_ver


class LocalModScannerMixin(ModBrowserClientBase):
    """Scans local mods_dir for draft items and syncs installed catalog flags."""

    def _scan_local_packs(self, catalog_ids: set[str]) -> list[CommunityModItem]:
        items: list[CommunityModItem] = []
        installed_packs: dict[str, ModPack] = get_available_packs(
            self.mods_dir, include_disabled=True
        )
        for pack_id, pack in installed_packs.items():
            if pack_id in catalog_ids:
                continue
            folder: Path = self.mods_dir / pack_id
            contained, child_versions, min_child_cfg_ver = _collect_pack_children(folder)
            pack_compat = get_pack_compatibility(
                pack.manifest.app_version, child_versions
            )
            pack_cfg_ver: int = (
                min_child_cfg_ver
                if (pack_compat.is_outdated and min_child_cfg_ver is not None)
                else CURRENT_CONFIG_VERSION
            )
            pack_target_app: str = pack_compat.effective_app_version or get_app_version()
            author_val: str = pack.manifest.author or "LocalCreator"
            (
                resolved_author,
                author_id,
                author_badges,
                author_gh,
                author_avatar,
            ) = _resolve_local_author_meta(
                author_val,
                stored_author_id=pack.manifest.author_id,
            )

            pack_entity_type: str = pack_type_to_catalog_entity_type(pack.pack_type)
            base_tags: list[str] = ["local", "pack"]
            if pack.pack_type != ModPackType.CONTENT:
                base_tags.append(str(pack.pack_type))
            fallback_desc: str = (
                f"Locally authored {get_pack_type_display(pack.pack_type)}."
                if (pack.pack_type != ModPackType.CONTENT and not contained)
                else f"Locally authored modpack with {len(contained)} content items."
            )

            items.append(
                CommunityModItem(
                    id=pack_id,
                    name=pack.name,
                    entity_type=pack_entity_type,
                    version=pack.manifest.version or "1.0.0",
                    author=resolved_author,
                    author_id=author_id,
                    author_badges=author_badges,
                    github_username=author_gh,
                    author_avatar_url=author_avatar,
                    description=(pack.manifest.description or fallback_desc),
                    tags=base_tags + getattr(pack.manifest, "tags", []),
                    dependencies=list(getattr(pack.manifest, "dependencies", [])),
                    optional_dependencies=list(
                        getattr(pack.manifest, "optional_dependencies", [])
                    ),
                    rating=10.0,
                    rating_count=0,
                    downloads=0,
                    size_bytes=_dir_size_bytes(folder, fallback=32000),
                    is_pack=True,
                    contained_entities=contained,
                    is_installed=True,
                    installed_version=pack.manifest.version or "1.0.0",
                    config_version=pack_cfg_ver,
                    target_app_version=pack_target_app,
                    is_local_only=True,
                )
            )
        return items

    def _scan_local_standalone_mods(
        self, catalog_ids: set[str]
    ) -> list[CommunityModItem]:
        items: list[CommunityModItem] = []
        installed_standalone: dict[str, tuple[str, str]] = (
            get_available_mods_with_type(self.mods_dir, include_disabled=True)
        )
        for mod_id, (name, entity_type) in installed_standalone.items():
            if ":" in mod_id or mod_id in catalog_ids:
                continue
            folder: Path = self.mods_dir / mod_id
            if not folder.is_dir():
                continue

            ver: str = "1.0.0"
            cfg_ver: int = CURRENT_CONFIG_VERSION
            author: str = "LocalCreator"
            stored_author_id: str = ""
            tags: list[str] = ["local"]
            deps: list[str] = []
            opt_deps: list[str] = []
            config_file: Path = folder / "config.json"
            if config_file.exists():
                try:
                    config_data: dict[str, Any] = _read_config_json(config_file)
                    ver, cfg_ver = _extract_mod_version_and_cfg(config_data)
                    author = str(config_data.get("author", author))
                    stored_author_id = str(config_data.get("author_id") or "").strip()
                    if isinstance(config_data.get("tags"), list):
                        tags = list(set(tags + config_data["tags"]))
                    deps = normalize_dependency_list(config_data.get("dependencies"))
                    opt_deps = normalize_dependency_list(
                        config_data.get("optional_dependencies")
                    )
                except Exception:
                    pass

            (
                resolved_author,
                author_id,
                author_badges,
                author_gh,
                author_avatar,
            ) = _resolve_local_author_meta(
                author,
                stored_author_id=stored_author_id,
            )
            items.append(
                CommunityModItem(
                    id=mod_id,
                    name=name,
                    entity_type=entity_type,
                    version=ver,
                    author=resolved_author,
                    author_id=author_id,
                    author_badges=author_badges,
                    github_username=author_gh,
                    author_avatar_url=author_avatar,
                    description=f"Locally authored {entity_type} mod.",
                    tags=tags,
                    dependencies=deps,
                    optional_dependencies=opt_deps,
                    rating=10.0,
                    rating_count=0,
                    downloads=0,
                    size_bytes=_dir_size_bytes(folder, fallback=16000),
                    is_pack=False,
                    is_installed=True,
                    installed_version=ver,
                    config_version=cfg_ver,
                    is_local_only=True,
                )
            )
        return items

    def get_local_mod_items(self) -> list[CommunityModItem]:
        """Scans mods_dir for local mods and packs absent from the catalog cache."""
        if not self.mods_dir.exists():
            return []
        catalog_ids: set[str] = {item.id for item in self._catalog_items}
        return (
            self._scan_local_packs(catalog_ids)
            + self._scan_local_standalone_mods(catalog_ids)
        )

    def _sync_pack_item_status(
        self, item: CommunityModItem, installed_packs: dict[str, Any]
    ) -> None:
        folder: Path = self.mods_dir / item.id
        if not folder.exists():
            resolved = resolve_mod_path(self.mods_dir, item.id)
            if resolved.mod_dir is not None and resolved.mod_dir.exists():
                folder = (
                    (self.mods_dir / resolved.pack_id)
                    if resolved.pack_id
                    else resolved.mod_dir
                )

        pack_obj = installed_packs.get(item.id)
        if pack_obj is not None:
            item.is_installed = True
            item.installed_version = pack_obj.manifest.version
            item.config_version = CURRENT_CONFIG_VERSION
            return
        if folder.exists() and (folder / "pack.json").exists():
            item.is_installed = True
            try:
                p_data: dict[str, Any] = _read_config_json(folder / "pack.json")
                item.installed_version = str(p_data.get("version", "1.0.0"))
            except Exception:
                item.installed_version = "1.0.0"
            item.config_version = CURRENT_CONFIG_VERSION
            return
        item.is_installed = False
        item.installed_version = None

    def _sync_standalone_item_status(
        self,
        item: CommunityModItem,
        installed_standalone: dict[str, tuple[str, str]],
    ) -> None:
        folder: Path = self.mods_dir / item.id
        if not folder.exists():
            resolved = resolve_mod_path(self.mods_dir, item.id)
            if resolved.mod_dir is not None and resolved.mod_dir.exists():
                folder = resolved.mod_dir

        if item.id not in installed_standalone and not folder.exists():
            item.is_installed = False
            item.installed_version = None
            return

        item.is_installed = True
        config_file: Path = folder / "config.json"
        if not config_file.exists():
            for cand in folder.rglob("config.json"):
                if not any(p.startswith(".") or p == "__pycache__" for p in cand.parts):
                    config_file = cand
                    break

        if not config_file.exists():
            item.installed_version = "1.0.0"
            item.config_version = CURRENT_CONFIG_VERSION
            return

        try:
            ver, cfg_ver = _extract_mod_version_and_cfg(_read_config_json(config_file))
            item.installed_version = ver
            item.config_version = cfg_ver
        except Exception:
            item.installed_version = "1.0.0"
            item.config_version = CURRENT_CONFIG_VERSION

    def sync_installed_status(self, items: list[CommunityModItem]) -> None:
        """Updates is_installed, installed_version, and has_update flags."""
        if not self.mods_dir.exists():
            for item in items:
                item.is_installed = False
                item.installed_version = None
                item.has_update = False
            return

        installed_standalone: dict[str, tuple[str, str]] = (
            get_available_mods_with_type(self.mods_dir, include_disabled=True)
        )
        installed_packs: dict[str, Any] = get_available_packs(
            self.mods_dir, include_disabled=True
        )

        for item in items:
            if item.is_pack:
                self._sync_pack_item_status(item, installed_packs)
            else:
                self._sync_standalone_item_status(item, installed_standalone)

            if item.is_installed and item.installed_version:
                item.has_update = (
                    parse_semver(item.version) > parse_semver(item.installed_version)
                )
            else:
                item.has_update = False
