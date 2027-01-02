"""Catalog caching, cloud refresh, lookup, and filtering operations."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Optional

from ....core.constants import EntityType
from ..catalog_seed import DEFAULT_CATALOG_DATA
from ..models import CommunityCollectionItem, CommunityModItem
from .base import ModBrowserClientBase

if TYPE_CHECKING:
    from ..client import ModBrowserClient


class CatalogOpsMixin(ModBrowserClientBase):
    """Handles offline cache persistence, Supabase sync, and search filtering."""

    @property
    def is_online(self) -> bool:
        """Returns the internal settings flag `online_mode`."""
        return self._settings.online_mode

    @is_online.setter
    def is_online(self, value: bool) -> None:
        """Updates the internal settings flag for `online_mode`."""
        self.settings_manager.update_settings(online_mode=value)

    def go_offline(self) -> None:
        """Switches client to offline mode and restores local catalog items."""
        self.is_online = False
        self._load_local_catalog()

    def _load_local_catalog(self) -> None:
        """Initializes catalog data from cached disk entries."""
        catalog_map: dict[str, CommunityModItem] = {}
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
        """Injects demo/seed catalog items for offline testing."""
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
        """Resets catalog cache to a clean empty state."""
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
        """Queries live community catalog from Supabase PostgREST and caches it."""
        if not self.cloud.is_configured:
            return False, "Cloud sync is not configured (Running in Offline Mode)."

        fetch_res = self.cloud.fetch_catalog()
        if not fetch_res.success:
            self.is_online = False
            return False, fetch_res.message

        cloud_items: list[dict[str, Any]] = fetch_res.data
        self.is_online = True
        existing_map: dict[str, CommunityModItem] = {
            item.id: item for item in self._catalog_items
        }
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

    def fetch_mods(
        self,
        query: str = "",
        category: str = "all",
        sort_by: str = "rating",
        installed_only: bool = False,
    ) -> list[CommunityModItem]:
        """Queries, filters, and sorts catalog + local draft mod items."""
        client: ModBrowserClient = self._client()
        client.sync_installed_status(self._catalog_items)
        all_pool: list[CommunityModItem] = (
            list(self._catalog_items) + client.get_local_mod_items()
        )
        normalized_query: str = query.strip().lower()
        results: list[CommunityModItem] = []

        for item in all_pool:
            if installed_only and not item.is_installed:
                continue
            if not _matches_category(item, category):
                continue
            if normalized_query and not _matches_query(item, normalized_query):
                continue
            results.append(item)
        
        match sort_by:
            case "rating":
                results.sort(key=lambda m: (m.rating, m.rating_count), reverse=True)
            case "downloads":
                results.sort(key=lambda m: m.downloads, reverse=True)
            case "name":
                results.sort(key=lambda m: m.name.lower())
            case "newest":
                results.sort(key=lambda m: m.created_at, reverse=True)

        return results

    def _load_local_collections_cache(self) -> None:
        """Initializes cached community collections from disk."""
        if not self._collections_cache_file.exists():
            return
        try:
            cached = json.loads(self._collections_cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list):
                self._community_collections = [
                    CommunityCollectionItem.from_dict(row)
                    for row in cached
                    if isinstance(row, dict)
                ]
        except Exception:
            pass

    def _save_collections_cache(self) -> None:
        """Saves community collections to local disk cache."""
        try:
            data = [item.to_dict() for item in self._community_collections]
            self._collections_cache_file.write_text(
                json.dumps(data, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def refresh_collections_from_cloud(self) -> tuple[bool, str]:
        """Fetches community collections from Supabase and refreshes cache."""
        if not self.cloud.is_configured:
            return False, "Cloud sync is not configured (Running in Offline Mode)."
        res = self.cloud.fetch_collections()
        if not res.success:
            return False, res.message
        self._community_collections = [
            CommunityCollectionItem.from_dict(row)
            for row in res.data
            if isinstance(row, dict)
        ]
        self._save_collections_cache()
        return True, f"Loaded {len(self._community_collections)} community collection(s)."

    def get_community_collections(
        self, query: str = ""
    ) -> list[CommunityCollectionItem]:
        """Returns cached community collections filtered by `query`."""
        q: str = query.strip().lower()
        if not q:
            return list(self._community_collections)
        return [
            col for col in self._community_collections
            if q in col.name.lower() or
            q in col.author.lower() or
            q in col.description.lower() or
            any(q in t for t in col.tags) or
            any(q in p.lower() for p in col.packs) or
            any(q in m.lower() for m in col.mods)
        ]


def _matches_category(item: CommunityModItem, category: str) -> bool:
    if category == "local":
        return item.is_local_only
    if category == "pack":
        return item.is_pack
    if category in ("ui_pack", "library", "extension"):
        return item.is_pack and item.entity_type == category
    if category in (EntityType.ENTITY, EntityType.ITEM, EntityType.STRUCTURE):
        return item.entity_type == category
    return True


def _matches_query(item: CommunityModItem, query: str) -> bool:
    return (
        query in item.name.lower() or
        query in item.author.lower() or
        query in item.description.lower() or
        any(query in t.lower() for t in item.tags) or
        any(query in e.lower() for e in item.contained_entities)
    )
