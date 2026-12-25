"""
PyToNingans Mod Browser - Client and Data Provider
================================================
Handles catalog fetching, search filtering, download orchestration,
package caching, release updates, and rating submissions.
Integrates with Supabase Cloud REST and Storage backend with complete offline-first caching.
Delegates disk installation, scaffolding, and uninstallation to installer_service.
"""
from __future__ import annotations

import json, time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ...core.config_schema import CURRENT_CONFIG_VERSION
from ...core.constants import EntityType, VerificationStatus
from ...core.mod_manager import (
    get_available_mods_with_type, get_available_packs, get_pack_compatibility,
)
from ...core.settings import SettingsManager
from ...core.mod_manager import resolve_mod_path

from ...utils import get_app_version, get_settings_path
from .catalog_seed import DEFAULT_CATALOG_DATA
from .installer_service import (
    install_catalog_item, update_installed_mod, uninstall_installed_mod,
    create_placeholder_sprite,
)
from .models import CommunityModItem, ModRelease, parse_semver
from .supabase_client import SupabaseClient
from .auth import AuthManager

if TYPE_CHECKING:
    from ...core.mod_manager.modpack import ModPack
    from ...core.settings import AppSettings
    from .auth import UserProfile

__all__ = ["ModBrowserClient", "DEFAULT_CATALOG_DATA"]


@dataclass(frozen=True, slots=True, kw_only=True)
class PublishResult:
    """Lightweight DTO describing the outcome of publishing or updating a catalog item."""

    success: bool
    message: str
    item: CommunityModItem


# TODO: Refactor ModBrowserClient to be more modular or have mixins instead
class ModBrowserClient:
    """
    Manages community mod browsing, catalog searching, package downloads, and local installations.
    """

    def __init__(self, mods_dir: Path) -> None:
        self.mods_dir: Path = mods_dir.resolve()
        self.settings_manager: SettingsManager = SettingsManager.get()
        self.cloud: SupabaseClient = SupabaseClient()
        self._cache_file: Path = get_settings_path().parent / "catalog_cache.json"
        self._user_ratings: dict[str, float] = {}
        self._load_local_catalog()
    
    @property
    def _settings(self) -> AppSettings:
        return self.settings_manager.settings
    
    @property
    def is_online(self) -> bool:
        """Returns the internal settings flag `online_mode`."""
        return self._settings.online_mode
    
    @is_online.setter
    def is_online(self, value: bool) -> None:
        """Update the internal settings flag for `online_mode`."""
        self.settings_manager.update_settings(online_mode=value)

    def go_offline(self) -> None:
        """Switches client to offline mode and restores local catalog items."""
        self.is_online = False
        self._load_local_catalog()

    def _load_local_catalog(self) -> None:
        """Initializes catalog data from cached disk entries."""
        self._catalog_items = []
        catalog_map: dict[str, CommunityModItem] = {}

        # Merge local cache if available
        if self._cache_file.exists():
            try:
                cached_data = json.loads(self._cache_file.read_text(encoding="utf-8"))
                for entry in cached_data:
                    item: CommunityModItem = CommunityModItem.from_dict(entry)
                    catalog_map[item.id] = item
            except Exception:
                pass

        self._catalog_items = list(catalog_map.values())

    def load_seed_catalog(self) -> int:
        """
        Debug feature: Injects demo/seed catalog items for offline testing.
        Returns the number of new seed items added.
        """
        existing_ids: set[str] = {item.id for item in self._catalog_items}
        added_count: int = 0
        for entry in DEFAULT_CATALOG_DATA:
            item: CommunityModItem = CommunityModItem.from_dict(entry)
            if item.id not in existing_ids:
                self._catalog_items.append(item)
                existing_ids.add(item.id)
                added_count += 1

        self._save_cache()
        return added_count

    def clear_catalog_cache(self) -> None:
        """
        Debug feature: Resets catalog cache to clean empty state.
        """
        self._catalog_items.clear()
        if self._cache_file.exists():
            try:
                self._cache_file.unlink()
            except Exception:
                pass

    def _save_cache(self) -> None:
        """Saves current catalog items to local disk cache."""
        try:
            data: list[dict[str, Any]] = [item.to_dict() for item in self._catalog_items]
            self._cache_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def refresh_catalog_from_cloud(self) -> tuple[bool, str]:
        """
        Queries live community catalog from Supabase PostgREST if configured.
        Merges results with local catalog and updates the offline cache.
        """
        if not self.cloud.is_configured:
            return False, "Cloud sync is not configured (Running in Offline Mode)."

        fetch_res = self.cloud.fetch_catalog()
        if not fetch_res.success:
            self.is_online = False
            return False, fetch_res.message

        cloud_items = fetch_res.data

        self.is_online = True
        existing_map: dict[str, CommunityModItem] = {item.id: item for item in self._catalog_items}

        for row in cloud_items:
            cloud_item: CommunityModItem = CommunityModItem.from_dict(row)
            existing_map[cloud_item.id] = cloud_item

        self._catalog_items = list(existing_map.values())
        self._save_cache()
        return True, f"Synchronized {len(cloud_items)} mods with Supabase Cloud!"

    def get_mod_by_id(self, mod_id: str) -> Optional[CommunityModItem]:
        """Returns the catalog entry for a given mod ID if present."""
        for item in self._catalog_items:
            if item.id == mod_id:
                return item
        return None

    def get_local_mod_items(self) -> list[CommunityModItem]:
        """
        Scans self.mods_dir for local standalone mods and modpacks that are not in the community catalog cache.
        Returns CommunityModItem instances with is_local_only=True so creators can inspect,
        track local changes, and publish online whenever they choose.
        """
        if not self.mods_dir.exists():
            return []

        catalog_ids: set[str] = {item.id for item in self._catalog_items}
        local_items: list[CommunityModItem] = []

        # Local Modpacks
        installed_packs: dict[str, ModPack] = get_available_packs(
            self.mods_dir, include_disabled=True
        )
        for pack_id, pack in installed_packs.items():
            if pack_id in catalog_ids:
                continue
            folder: Path = self.mods_dir / pack_id
            contained: list[str] = []
            child_versions: list[tuple[Optional[str], Optional[int]]] = []
            min_child_cfg_ver: Optional[int] = None
            if folder.exists():
                for sub_category in ("entities", "items", "structures"):
                    sub_category_dir: Path = folder / sub_category
                    if not sub_category_dir.is_dir(): continue
                    for child in sub_category_dir.iterdir():
                        if not child.is_dir() or child.name.startswith(("_", ".")): continue
                        config: Path = child / "config.json"
                        if config.exists():
                            try:
                                config_info: dict[str, Any] = json.loads(
                                    config.read_text(encoding="utf-8")
                                )
                                contained.append(config_info.get("name", child.name))
                                c_app: str = str(config_info.get("app_version") or "").strip()
                                raw_cv = config_info.get("version", 1)
                                try:
                                    c_cfg: int = int(raw_cv)
                                except (TypeError, ValueError):
                                    c_cfg = 1
                                child_versions.append((c_app, c_cfg))
                                if min_child_cfg_ver is None or c_cfg < min_child_cfg_ver:
                                    min_child_cfg_ver = c_cfg
                            except Exception:
                                contained.append(child.name)
                        else:
                            contained.append(child.name)

            pack_compat = get_pack_compatibility(pack.manifest.app_version, child_versions)
            pack_cfg_ver: int = (
                min_child_cfg_ver
                if (pack_compat.is_outdated and min_child_cfg_ver is not None)
                else CURRENT_CONFIG_VERSION
            )
            pack_target_app: str = pack_compat.effective_app_version or get_app_version()
            size: int = 0
            if folder.exists():
                try:
                    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
                except Exception:
                    size = 32000

            author_val: str = pack.manifest.author or "LocalCreator"
            current_user: Optional[UserProfile] = AuthManager.get().current_user
            pack_author_id: Optional[str] = (
                current_user.id if current_user is not None and
                current_user.username == author_val else None
            )
            pack_badges: list[str] = (
                list(current_user.badges) if current_user is not None and
                current_user.username == author_val else []
            )
            pack_gh: Optional[str] = (
                current_user.github_username if current_user is not None and
                current_user.username == author_val else None
            )

            local_items.append(
                CommunityModItem(
                    id=pack_id,
                    name=pack.name,
                    entity_type="pack",
                    version=pack.manifest.version or "1.0.0",
                    author=author_val,
                    author_id=pack_author_id,
                    author_badges=pack_badges,
                    github_username=pack_gh,
                    description=(
                        pack.manifest.description or
                        f"Locally authored modpack with {len(contained)} content items."
                    ),
                    tags=["local", "pack"] + getattr(pack.manifest, "tags", []),
                    rating=10.0,
                    rating_count=0,
                    downloads=0,
                    size_bytes=size,
                    is_pack=True,
                    contained_entities=contained,
                    is_installed=True,
                    installed_version=pack.manifest.version or "1.0.0",
                    config_version=pack_cfg_ver,
                    target_app_version=pack_target_app,
                    is_local_only=True,
                )
            )

        # Local Standalone Mods
        installed_standalone: dict[str, tuple[str, str]] = (
            get_available_mods_with_type(self.mods_dir, include_disabled=True)
        )
        for mod_id, (name, entity_type) in installed_standalone.items():
            if ":" in mod_id or mod_id in catalog_ids:
                continue
            _folder: Path = self.mods_dir / mod_id
            if not _folder.is_dir():
                continue
            config_file: Path = _folder / "config.json"
            ver: str = "1.0.0"
            cfg_ver: int = CURRENT_CONFIG_VERSION
            author: str = "LocalCreator"
            tags: list[str] = ["local"]
            if config_file.exists():
                try:
                    config_data = json.loads(config_file.read_text(encoding="utf-8"))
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
                        cfg_ver = raw_v
                    elif isinstance(raw_v, str) and raw_v.isdigit():
                        cfg_ver = int(raw_v)

                    author = str(config_data.get("author", author))
                    if "tags" in config_data and isinstance(config_data["tags"], list):
                        tags = list(set(tags + config_data["tags"]))
                except Exception:
                    pass

            size: int = 0
            try:
                size = sum(f.stat().st_size for f in _folder.rglob("*") if f.is_file())
            except Exception:
                size = 16000

            current_user: Optional[UserProfile] = AuthManager.get().current_user
            mod_author_id: Optional[str] = (
                current_user.id if current_user is not None and
                current_user.username == author else None
            )
            mod_badges: list[str] = (
                list(current_user.badges) if current_user is not None and
                current_user.username == author else []
            )
            mod_gh: Optional[str] = (
                current_user.github_username if current_user is not None and
                current_user.username == author else None
            )

            local_items.append(
                CommunityModItem(
                    id=mod_id,
                    name=name,
                    entity_type=entity_type,
                    version=ver,
                    author=author,
                    author_id=mod_author_id,
                    author_badges=mod_badges,
                    github_username=mod_gh,
                    description=f"Locally authored {entity_type} mod.",
                    tags=tags,
                    rating=10.0,
                    rating_count=0,
                    downloads=0,
                    size_bytes=size,
                    is_pack=False,
                    is_installed=True,
                    installed_version=ver,
                    config_version=cfg_ver,
                    is_local_only=True,
                )
            )

        return local_items

    def fetch_mods(
        self, query: str = "", category: str = "all",
        sort_by: str = "rating", installed_only: bool = False,
    ) -> list[CommunityModItem]:
        """
        Queries and filters community mods according to search string, category, and sorting.
        Synchronizes each item with local installation state and surfaces local creations.
        """
        self.sync_installed_status(self._catalog_items)
        local_pool: list[CommunityModItem] = self.get_local_mod_items()
        all_pool: list[CommunityModItem] = list(self._catalog_items) + local_pool

        results: list[CommunityModItem] = []

        _query: str = query.strip().lower()
        for item in all_pool:
            if installed_only and not item.is_installed:
                continue

            if category == "local":
                if not item.is_local_only:
                    continue
            elif category == "pack" and not item.is_pack:
                continue
            elif category in (EntityType.ENTITY, EntityType.ITEM, EntityType.STRUCTURE):
                if item.entity_type != category:
                    continue

            if _query:
                matches_name: bool = _query in item.name.lower()
                matches_author: bool = _query in item.author.lower()
                matches_desc: bool = _query in item.description.lower()
                matches_tags: bool = any(_query in t.lower() for t in item.tags)
                matches_entities: bool = any(_query in e.lower() for e in item.contained_entities)
                if not (
                    matches_name or matches_author or matches_desc or matches_tags or matches_entities
                ):
                    continue

            results.append(item)

        # Sort results
        if sort_by == "rating":
            results.sort(key=lambda m: (m.rating, m.rating_count), reverse=True)
        elif sort_by == "downloads":
            results.sort(key=lambda m: m.downloads, reverse=True)
        elif sort_by == "name":
            results.sort(key=lambda m: m.name.lower())
        elif sort_by == "newest":
            results.sort(key=lambda m: m.created_at, reverse=True)

        return results

    def sync_installed_status(self, items: list[CommunityModItem]) -> None:
        """
        Updates is_installed, installed_version, and has_update flags on catalog items.
        """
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
            folder: Path = self.mods_dir / item.id
            if item.is_pack:
                if not folder.exists():
                    resolved = resolve_mod_path(self.mods_dir, item.id)
                    if resolved.mod_dir is not None and resolved.mod_dir.exists():
                        folder = (
                            (self.mods_dir / resolved.pack_id)
                            if resolved.pack_id else resolved.mod_dir
                        )

                pack_obj = installed_packs.get(item.id)
                if pack_obj is not None:
                    item.is_installed = True
                    item.installed_version = pack_obj.manifest.version
                    item.config_version = CURRENT_CONFIG_VERSION
                elif folder.exists() and (folder / "pack.json").exists():
                    item.is_installed = True
                    try:
                        p_data = json.loads((folder / "pack.json").read_text(encoding="utf-8"))
                        item.installed_version = str(p_data.get("version", "1.0.0"))
                    except Exception:
                        item.installed_version = "1.0.0"
                    item.config_version = CURRENT_CONFIG_VERSION
                else:
                    item.is_installed = False
                    item.installed_version = None
            else:
                if not folder.exists():
                    resolved = resolve_mod_path(self.mods_dir, item.id)
                    if resolved.mod_dir is not None and resolved.mod_dir.exists():
                        folder = resolved.mod_dir

                if item.id in installed_standalone or folder.exists():
                    item.is_installed = True
                    config_file: Path = folder / "config.json"
                    if not config_file.exists():
                        for cand in folder.rglob("config.json"):
                            if not any(p.startswith(".") or p == "__pycache__" for p in cand.parts):
                                config_file = cand
                                break

                    if config_file.exists():
                        try:
                            config_data: dict[str, Any] = json.loads(
                                config_file.read_text(encoding="utf-8")
                            )
                            if "mod_version" in config_data:
                                item.installed_version = str(config_data["mod_version"])
                            elif (
                                "version" in config_data
                                and isinstance(config_data["version"], str)
                                and ("." in config_data["version"] or not config_data["version"].isdigit())
                            ):
                                item.installed_version = str(config_data["version"])
                            else:
                                item.installed_version = "1.0.0"

                            raw_cfg_ver = config_data.get("version")
                            if isinstance(raw_cfg_ver, int):
                                item.config_version = raw_cfg_ver
                            elif isinstance(raw_cfg_ver, str) and raw_cfg_ver.isdigit():
                                item.config_version = int(raw_cfg_ver)
                            else:
                                item.config_version = CURRENT_CONFIG_VERSION
                        except Exception:
                            item.installed_version = "1.0.0"
                            item.config_version = CURRENT_CONFIG_VERSION
                    else:
                        item.installed_version = "1.0.0"
                        item.config_version = CURRENT_CONFIG_VERSION
                else:
                    item.is_installed = False
                    item.installed_version = None

            # Compare catalog semver vs installed semver
            if item.is_installed and item.installed_version:
                item.has_update = parse_semver(item.version) > parse_semver(item.installed_version)
            else:
                item.has_update = False

    def install_mod(self, item: CommunityModItem) -> tuple[bool, str]:
        """
        Installs a community mod or modpack into self.mods_dir.
        Delegates package extraction and local scaffolding to installer_service.
        """
        return install_catalog_item(item, self.mods_dir, self.cloud)

    def update_mod(self, item: CommunityModItem) -> tuple[bool, str]:
        """
        Updates an installed mod or modpack to the latest catalog release version.
        Delegates package extraction and manifest updating to installer_service.
        """
        return update_installed_mod(item, self.mods_dir, self.cloud)

    def uninstall_mod(self, item: CommunityModItem) -> tuple[bool, str]:
        """Safely removes an installed mod or modpack from self.mods_dir."""
        return uninstall_installed_mod(item, self.mods_dir)

    def publish_or_update(
        self,
        mod_id: str,
        name: str,
        author: str,
        version: str,
        description: str,
        entity_type: str,
        is_pack: bool,
        tags: list[str],
        changelog: str = "",
        contained_entities: Optional[list[str]] = None,
        size_bytes: int = 0,
        repo_url: Optional[str] = None,
        package_url: Optional[str] = None,
        package_hash: Optional[str] = None,
        icon_url: Optional[str] = None,
    ) -> PublishResult:
        """
        Publishes a new mod or updates an existing publication using a verified
        GitHub repository URL and immutable archive download URL.
        """
        contained_entities = contained_entities or []
        today: str = time.strftime("%Y-%m-%d")
        existing_item: Optional[CommunityModItem] = self.get_mod_by_id(mod_id)

        if existing_item is not None and parse_semver(version) <= parse_semver(existing_item.version):
            msg: str = (
                f"New release version (v{version}) must be higher than current "
                f"catalog version (v{existing_item.version})."
            )
            return PublishResult(success=False, message=msg, item=existing_item)

        if self.cloud.is_configured and (not repo_url or not package_url):
            placeholder: CommunityModItem = existing_item or CommunityModItem(
                id=mod_id,
                name=name,
                entity_type=entity_type,
                version=version,
                author=author,
                description=description,
                is_pack=is_pack,
            )
            return PublishResult(
                success=False,
                message="A verified GitHub repository URL is required to publish online.",
                item=placeholder,
            )

        if existing_item is not None:
            resolved_repo: Optional[str] = repo_url or existing_item.repo_url
            resolved_pkg: Optional[str] = package_url or existing_item.package_url
            new_release = ModRelease(
                version=version,
                changelog=changelog or f"Updated to v{version}.",
                created_at=today,
                target_app_version=get_app_version(),
                config_version=CURRENT_CONFIG_VERSION,
                download_url=resolved_pkg,
                package_hash=package_hash,
            )

            if self.cloud.is_configured:
                mod_update: dict[str, Any] = {
                    "version": version,
                    "description": description,
                    "size_bytes": size_bytes or existing_item.size_bytes,
                    "updated_at": "now()",
                    "repo_url": resolved_repo,
                    "package_url": resolved_pkg,
                    "icon_url": (icon_url or None) if icon_url is not None else existing_item.icon_url,
                    "config_version": CURRENT_CONFIG_VERSION,
                    "target_app_version": get_app_version(),
                    "verification_status": VerificationStatus.PENDING,
                    "verified_by": None,
                    "verified_at": None,
                }
                release_data: dict[str, Any] = {
                    "mod_id": mod_id,
                    "version": version,
                    "changelog": changelog or f"Updated to v{version}.",
                    "download_url": resolved_pkg,
                    "package_hash": package_hash,
                    "size_bytes": size_bytes or existing_item.size_bytes,
                    "config_version": CURRENT_CONFIG_VERSION,
                    "target_app_version": get_app_version(),
                }
                pub_ok, pub_msg = self.cloud.publish_release_update(
                    mod_id, mod_update, release_data
                )
                if not pub_ok:
                    return PublishResult(
                        success=False, message=pub_msg, item=existing_item
                    )

            existing_item.releases.insert(0, new_release)
            existing_item.version = version
            existing_item.description = description
            existing_item.updated_at = today
            existing_item.size_bytes = size_bytes or existing_item.size_bytes
            existing_item.config_version = CURRENT_CONFIG_VERSION
            existing_item.target_app_version = get_app_version()
            existing_item.verification_status = VerificationStatus.PENDING
            existing_item.verified_by = None
            existing_item.verified_at = None
            if existing_item.is_installed:
                existing_item.installed_version = version
                existing_item.has_update = False
            if resolved_repo is not None:
                existing_item.repo_url = resolved_repo
            if resolved_pkg is not None:
                existing_item.package_url = resolved_pkg
            if tags:
                existing_item.tags = list(set(existing_item.tags + tags))
            if contained_entities:
                existing_item.contained_entities = contained_entities
            if icon_url is not None:
                existing_item.icon_url = icon_url or None

            self._save_cache()
            return PublishResult(
                success=True,
                message=(
                    f"Successfully published release v{version} for "
                    f"'{existing_item.name}' (pending admin review)!"
                ),
                item=existing_item,
            )

        # Create brand-new mod entry
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        author_id: Optional[str] = (
            current_user.id if current_user is not None and
            current_user.username == author else None
        )
        author_badges: list[str] = (
            list(current_user.badges) if current_user is not None and
            current_user.username == author else []
        )
        author_gh: Optional[str] = (
            current_user.github_username if current_user is not None and
            current_user.username == author else None
        )

        initial_release = ModRelease(
            version=version,
            changelog=changelog or "Initial community release.",
            created_at=today,
            target_app_version=get_app_version(),
            config_version=CURRENT_CONFIG_VERSION,
            download_url=package_url,
            package_hash=package_hash,
        )
        new_item = CommunityModItem(
            id=mod_id,
            name=name,
            entity_type=entity_type,
            version=version,
            author=author,
            author_id=author_id,
            author_badges=author_badges,
            github_username=author_gh,
            description=description,
            tags=tags,
            rating=10.0,
            rating_count=0,
            downloads=0,
            size_bytes=size_bytes,
            is_pack=is_pack,
            contained_entities=contained_entities,
            icon_url=icon_url or None,
            package_url=package_url,
            repo_url=repo_url,
            created_at=today,
            updated_at=today,
            config_version=CURRENT_CONFIG_VERSION,
            target_app_version=get_app_version(),
            releases=[initial_release],
        )

        if self.cloud.is_configured:
            mod_data: dict[str, Any] = new_item.to_dict_cloud()
            release_data = initial_release.to_dict_cloud(
                mod_id=mod_id, size_bytes=size_bytes
            )
            pub_ok, pub_msg = self.cloud.publish_new_mod(mod_data, release_data)
            if not pub_ok:
                return PublishResult(success=False, message=pub_msg, item=new_item)

        self._catalog_items.insert(0, new_item)
        self._save_cache()
        return PublishResult(
            success=True,
            message=f"Successfully published '{name}' (v{version}) to Community Mod Browser!",
            item=new_item,
        )

    def rate_mod(self, mod_id: str, score: float) -> tuple[bool, str]:
        """Submits a rating (1.0 to 10.0) for a given mod and synchronizes with cloud if connected."""
        score = max(1.0, min(10.0, score))
        for item in self._catalog_items:
            if item.id != mod_id: continue
            
            total_points: float = item.rating * item.rating_count
            if mod_id in self._user_ratings:
                old_score: float = self._user_ratings[mod_id]
                total_points = total_points - old_score + score
            else:
                total_points += score
                item.rating_count += 1

            item.rating = round(total_points / max(1, item.rating_count), 1)
            self._user_ratings[mod_id] = score
            self._save_cache()

            if self.cloud.is_configured:
                self.cloud.submit_rating(mod_id, score)

            return True, f"Your rating of {score:.1f}/10 has been recorded!"

        return False, f"Mod '{mod_id}' was not found in catalog."

    def unpublish_mod(self, mod_id: str) -> tuple[bool, str]:
        """Unpublishes a mod or modpack from the community catalog (owner only).

        Args:
            mod_id (str): The mod's ID

        Returns:
            tuple[bool, str]: (success, msg)
        """
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        if current_user is None or not current_user.id:
            return False, "You must be signed in to unpublish mods."

        # Check if user owns this mod
        item: Optional[CommunityModItem] = self.get_mod_by_id(mod_id)
        if item is None:
            return False, f"Mod '{mod_id}' not found in catalog."

        # Verify ownership
        if item.author_id != current_user.id:
            return False, "You can only unpublish mods that you own."

        if not self.cloud.is_configured:
            return False, "Cloud database not configured."

        success, msg = self.cloud.unpublish_mod(mod_id)
        if success:
            # self.clear_catalog_cache()
            self.refresh_catalog_from_cloud()
            return True, f"Mod '{item.name}' unpublished successfully."

        return False, msg

    def _create_placeholder_sprite(self, path: Path) -> None:
        """Generates a valid 32x32 transparent colored PNG sprite sheet placeholder."""
        create_placeholder_sprite(path)
