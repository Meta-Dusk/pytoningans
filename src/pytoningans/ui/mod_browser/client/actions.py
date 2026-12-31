"""Install, update, uninstall, publish, rate, and unpublish actions."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ....core.config_schema import CURRENT_CONFIG_VERSION
from ....core.constants import VerificationStatus
from ....core.mod_manager.dependencies import normalize_dependency_list
from ....core.validation import (
    MAX_ARCHIVE_COMPRESSED_BYTES,
    MAX_CHANGELOG_LEN,
    MAX_DESCRIPTION_LEN,
    MAX_ITEM_NAME_LEN,
    normalize_tags,
    validate_creator_handle,
    validate_safe_mod_id,
    validate_text_length,
)
from ....utils import get_app_version
from ..auth import AuthManager
from ..installer_service import (
    create_placeholder_sprite,
    install_catalog_item,
    uninstall_installed_mod,
    update_installed_mod,
)
from ..models import CommunityCollectionItem, CommunityModItem, ModRelease, parse_semver
from .base import ModBrowserClientBase

if TYPE_CHECKING:
    from ..auth import UserProfile


@dataclass(frozen=True, slots=True, kw_only=True)
class PublishResult:
    """Lightweight DTO describing the outcome of publishing or updating a catalog item."""

    success: bool
    message: str
    item: CommunityModItem


class ModBrowserActionsMixin(ModBrowserClientBase):
    """Handles package lifecycle mutations and community catalog actions."""

    def install_mod(self, item: CommunityModItem) -> tuple[bool, str]:
        """Installs a community mod or modpack into self.mods_dir."""
        return install_catalog_item(item, self.mods_dir, self.cloud)

    def update_mod(self, item: CommunityModItem) -> tuple[bool, str]:
        """Updates an installed mod or modpack to the latest catalog release."""
        return update_installed_mod(item, self.mods_dir, self.cloud)

    def uninstall_mod(self, item: CommunityModItem) -> tuple[bool, str]:
        """Safely removes an installed mod or modpack from self.mods_dir."""
        return uninstall_installed_mod(item, self.mods_dir)

    def _publish_update_existing(
        self,
        existing_item: CommunityModItem,
        *,
        version: str,
        description: str,
        tags: list[str],
        changelog: str,
        contained_entities: list[str],
        size_bytes: int,
        repo_url: Optional[str],
        package_url: Optional[str],
        package_hash: Optional[str],
        icon_url: Optional[str],
        preview_image_path: Optional[str] = None,
        dependencies: list[str],
        optional_dependencies: list[str],
        today: str,
    ) -> PublishResult:
        resolved_repo: Optional[str] = repo_url or existing_item.repo_url
        resolved_pkg: Optional[str] = package_url or existing_item.package_url
        eff_size: int = size_bytes or existing_item.size_bytes
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        author_avatar: Optional[str] = (
            current_user.avatar_url
            if current_user is not None and current_user.id == existing_item.author_id
            else existing_item.author_avatar_url
        )
        new_release = ModRelease(
            version=version,
            changelog=changelog or f"Updated to v{version}.",
            created_at=today,
            target_app_version=get_app_version(),
            config_version=CURRENT_CONFIG_VERSION,
            download_url=resolved_pkg,
            package_hash=package_hash,
            dependencies=tuple(dependencies),
            optional_dependencies=tuple(optional_dependencies),
        )

        if self.cloud.is_configured:
            mod_update: dict[str, Any] = {
                "version": version,
                "description": description,
                "size_bytes": eff_size,
                "updated_at": "now()",
                "repo_url": resolved_repo,
                "package_url": resolved_pkg,
                "icon_url": (
                    (icon_url or None)
                    if icon_url is not None
                    else existing_item.icon_url
                ),
                "preview_image_path": (
                    (preview_image_path or None)
                    if preview_image_path is not None
                    else existing_item.preview_image_path
                ),
                "author_avatar_url": author_avatar,
                "dependencies": dependencies,
                "optional_dependencies": optional_dependencies,
                "config_version": CURRENT_CONFIG_VERSION,
                "target_app_version": get_app_version(),
                "verification_status": VerificationStatus.PENDING,
                "verified_by": None,
                "verified_at": None,
            }
            release_data: dict[str, Any] = {
                "mod_id": existing_item.id,
                "version": version,
                "changelog": changelog or f"Updated to v{version}.",
                "download_url": resolved_pkg,
                "package_hash": package_hash,
                "size_bytes": eff_size,
                "dependencies": dependencies,
                "optional_dependencies": optional_dependencies,
                "config_version": CURRENT_CONFIG_VERSION,
                "target_app_version": get_app_version(),
            }
            pub_ok, pub_msg = self.cloud.publish_release_update(
                existing_item.id, mod_update, release_data
            )
            if not pub_ok:
                return PublishResult(
                    success=False, message=pub_msg, item=existing_item
                )

        existing_item.releases.insert(0, new_release)
        existing_item.version = version
        existing_item.description = description
        existing_item.updated_at = today
        existing_item.size_bytes = eff_size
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
        if preview_image_path is not None:
            existing_item.preview_image_path = preview_image_path or None
        if author_avatar is not None:
            existing_item.author_avatar_url = author_avatar
        existing_item.dependencies = list(dependencies)
        existing_item.optional_dependencies = list(optional_dependencies)

        self._client()._save_cache()
        return PublishResult(
            success=True,
            message=(
                f"Successfully published release v{version} for "
                f"'{existing_item.name}' (pending admin review)!"
            ),
            item=existing_item,
        )

    def _publish_create_new(
        self,
        *,
        mod_id: str,
        name: str,
        author: str,
        version: str,
        description: str,
        entity_type: str,
        is_pack: bool,
        tags: list[str],
        changelog: str,
        contained_entities: list[str],
        size_bytes: int,
        repo_url: Optional[str],
        package_url: Optional[str],
        package_hash: Optional[str],
        icon_url: Optional[str],
        preview_image_path: Optional[str] = None,
        dependencies: list[str],
        optional_dependencies: list[str],
        today: str,
    ) -> PublishResult:
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        is_cloud_user: bool = (
            current_user is not None and
            bool(current_user.id) and
            not current_user.id.startswith("local_")
        )
        matches_user: bool = is_cloud_user or (
            current_user is not None and current_user.username == author
        )
        author_id: Optional[str] = (
            current_user.id if (is_cloud_user and current_user is not None) else None
        )
        author_badges: list[str] = (
            list(current_user.badges)
            if (matches_user and current_user is not None)
            else []
        )
        author_gh: Optional[str] = (
            current_user.github_username
            if (matches_user and current_user is not None)
            else None
        )
        author_avatar: Optional[str] = (
            current_user.avatar_url
            if (matches_user and current_user is not None)
            else None
        )

        initial_release = ModRelease(
            version=version,
            changelog=changelog or "Initial community release.",
            created_at=today,
            target_app_version=get_app_version(),
            config_version=CURRENT_CONFIG_VERSION,
            download_url=package_url,
            package_hash=package_hash,
            dependencies=tuple(dependencies),
            optional_dependencies=tuple(optional_dependencies),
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
            author_avatar_url=author_avatar,
            description=description,
            tags=tags,
            dependencies=list(dependencies),
            optional_dependencies=list(optional_dependencies),
            rating=10.0,
            rating_count=0,
            downloads=0,
            size_bytes=size_bytes,
            is_pack=is_pack,
            contained_entities=contained_entities,
            icon_url=icon_url or None,
            preview_image_path=preview_image_path or None,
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
            release_data: dict[str, Any] = initial_release.to_dict_cloud(
                mod_id=mod_id, size_bytes=size_bytes
            )
            pub_ok, pub_msg = self.cloud.publish_new_mod(mod_data, release_data)
            if not pub_ok:
                return PublishResult(success=False, message=pub_msg, item=new_item)

        self._catalog_items.insert(0, new_item)
        self._client()._save_cache()
        return PublishResult(
            success=True,
            message=f"Successfully published '{name}' (v{version}) to Community Mod Browser!",
            item=new_item,
        )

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
        preview_image_path: Optional[str] = None,
        dependencies: Optional[list[str]] = None,
        optional_dependencies: Optional[list[str]] = None,
    ) -> PublishResult:
        """Publishes a new GitHub-hosted listing or updates an existing one."""
        contained_list: list[str] = contained_entities or []
        deps_list: list[str] = normalize_dependency_list(dependencies)
        opt_deps_list: list[str] = normalize_dependency_list(optional_dependencies)
        today: str = time.strftime("%Y-%m-%d")
        existing_item: Optional[CommunityModItem] = self._client().get_mod_by_id(mod_id)

        placeholder: CommunityModItem = existing_item or CommunityModItem(
            id=mod_id,
            name=name,
            entity_type=entity_type,
            version=version,
            author=author,
            description=description,
            is_pack=is_pack,
        )

        checks: tuple[tuple[bool, str], ...] = (
            validate_safe_mod_id(mod_id),
            validate_text_length(
                name, field_name="Name", max_len=MAX_ITEM_NAME_LEN, allow_empty=False
            ),
            validate_creator_handle(author),
            validate_text_length(
                description,
                field_name="Description",
                max_len=MAX_DESCRIPTION_LEN,
                allow_empty=True,
            ),
            validate_text_length(
                changelog,
                field_name="Changelog",
                max_len=MAX_CHANGELOG_LEN,
                allow_empty=True,
            ),
        )
        for ok, err_msg in checks:
            if not ok:
                return PublishResult(success=False, message=err_msg, item=placeholder)

        if size_bytes < 0 or size_bytes > MAX_ARCHIVE_COMPRESSED_BYTES:
            return PublishResult(
                success=False,
                message=(
                    "Package size exceeds the maximum allowed limit "
                    f"({MAX_ARCHIVE_COMPRESSED_BYTES // (1024 * 1024)} MB)."
                ),
                item=placeholder,
            )

        clean_tags: list[str] = normalize_tags(tags)

        if (
            existing_item is not None and
            parse_semver(version) <= parse_semver(existing_item.version)
        ):
            msg: str = (
                f"New release version (v{version}) must be higher than current "
                f"catalog version (v{existing_item.version})."
            )
            return PublishResult(success=False, message=msg, item=existing_item)

        if self.cloud.is_configured:
            current_user: Optional[UserProfile] = AuthManager.get().current_user
            if (
                current_user is None or
                not current_user.id or
                current_user.id.startswith("local_")
            ):
                return PublishResult(
                    success=False,
                    message="You must sign in to a cloud account to publish online.",
                    item=placeholder,
                )
            if not repo_url or not package_url:
                return PublishResult(
                    success=False,
                    message="A verified GitHub repository URL is required to publish online.",
                    item=placeholder,
                )

        if existing_item is not None:
            return self._publish_update_existing(
                existing_item,
                version=version,
                description=description,
                tags=clean_tags,
                changelog=changelog,
                contained_entities=contained_list,
                size_bytes=size_bytes,
                repo_url=repo_url,
                package_url=package_url,
                package_hash=package_hash,
                icon_url=icon_url,
                preview_image_path=preview_image_path,
                dependencies=deps_list,
                optional_dependencies=opt_deps_list,
                today=today,
            )

        return self._publish_create_new(
            mod_id=mod_id,
            name=name,
            author=author,
            version=version,
            description=description,
            entity_type=entity_type,
            is_pack=is_pack,
            tags=clean_tags,
            changelog=changelog,
            contained_entities=contained_list,
            size_bytes=size_bytes,
            repo_url=repo_url,
            package_url=package_url,
            package_hash=package_hash,
            icon_url=icon_url,
            preview_image_path=preview_image_path,
            dependencies=deps_list,
            optional_dependencies=opt_deps_list,
            today=today,
        )

    def rate_mod(
        self, mod_id: str, score: float, *, sync_cloud: bool = True
    ) -> tuple[bool, str]:
        """Submits a rating (1.0 to 10.0) for a given mod."""
        clamped: float = max(1.0, min(10.0, score))
        for item in self._catalog_items:
            if item.id != mod_id:
                continue
            total_points: float = item.rating * item.rating_count
            if mod_id in self._user_ratings:
                total_points = total_points - self._user_ratings[mod_id] + clamped
            else:
                total_points += clamped
                item.rating_count += 1

            item.rating = round(total_points / max(1, item.rating_count), 1)
            self._user_ratings[mod_id] = clamped
            self._client()._save_cache()

            if sync_cloud and self.cloud.is_configured:
                self.cloud.submit_rating(mod_id, clamped)
            return True, f"Your rating of {clamped:.1f}/10 has been recorded!"

        return False, f"Mod '{mod_id}' was not found in catalog."

    def unpublish_mod(
        self, mod_id: str, *, refresh_catalog: bool = True
    ) -> tuple[bool, str]:
        """Unpublishes a mod or modpack from the community catalog (owner only)."""
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        if current_user is None or not current_user.id:
            return False, "You must be signed in to unpublish mods."

        item: Optional[CommunityModItem] = self._client().get_mod_by_id(mod_id)
        if item is None:
            return False, f"Mod '{mod_id}' not found in catalog."
        if item.author_id != current_user.id:
            return False, "You can only unpublish mods that you own."
        if not self.cloud.is_configured:
            return False, "Cloud database not configured."

        success, msg = self.cloud.unpublish_mod(mod_id)
        if success:
            if refresh_catalog:
                self._client().refresh_catalog_from_cloud()
            return True, f"Mod '{item.name}' unpublished successfully."
        return False, msg

    def _create_placeholder_sprite(self, path: Path) -> None:
        """Generates a valid 32x32 transparent colored PNG sprite sheet placeholder."""
        create_placeholder_sprite(path)

    def publish_community_collection(
        self, collection: Any
    ) -> tuple[bool, str, Optional[CommunityCollectionItem]]:
        """Publishes or updates a local ModCollection in Supabase Cloud."""
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        if current_user is None or not current_user.id or current_user.id.startswith("local_"):
            return (
                False,
                "You must sign in to a cloud account to publish collections.",
                None
            )
        if not self.cloud.is_configured:
            return False, "Cloud database is not configured.", None
        if not collection.packs and not collection.mods:
            return False, "Collection must include at least one modpack or mod.", None

        author_name: str = current_user.username or collection.author or "Creator"
        payload: dict[str, Any] = {
            "id": collection.id,
            "name": collection.name,
            "description": collection.description,
            "author": author_name,
            "author_id": current_user.id,
            "author_badges": list(current_user.badges),
            "github_username": current_user.github_username,
            "author_avatar_url": current_user.avatar_url,
            "tags": list(collection.tags),
            "packs": list(collection.packs),
            "mods": list(collection.mods),
        }
        ok, msg = self.cloud.publish_collection(payload)
        if not ok:
            return False, msg, None

        published = CommunityCollectionItem.from_dict(payload)
        existing_idx: int = next(
            (
                i for i,
                c in enumerate(self._community_collections)
                if c.id == published.id
            ),
            -1,
        )
        if existing_idx >= 0:
            published.downloads = self._community_collections[existing_idx].downloads
            self._community_collections[existing_idx] = published
        else:
            self._community_collections.insert(0, published)
        self._client()._save_collections_cache()
        return True, f"Published collection '{published.name}' to the community catalog!", published

    def unpublish_community_collection(self, collection_id: str) -> tuple[bool, str]:
        """Removes a community collection owned by the current user (or admin)."""
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        if (
            current_user is None or
            not current_user.id or
            current_user.id.startswith("local_")
        ):
            return False, "You must be signed in to unpublish collections."
        if not self.cloud.is_configured:
            return False, "Cloud database is not configured."

        ok, msg = self.cloud.unpublish_collection(collection_id)
        if not ok:
            return False, msg
        self._community_collections = [
            c for c in self._community_collections if c.id != collection_id
        ]
        self._client()._save_collections_cache()
        return True, msg
