"""Shared base state and helpers for ModBrowserClient mixins."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, cast

from ....core.settings import SettingsManager
from ....utils import get_settings_path
from ..supabase_client import SupabaseClient

if TYPE_CHECKING:
    from ....core.settings import AppSettings
    from ..models import CommunityCollectionItem, CommunityModItem
    from . import ModBrowserClient


class ModBrowserClientBase:
    """Base configuration, cache path, and catalog state for ModBrowserClient."""

    def __init__(self, mods_dir: Path) -> None:
        self.mods_dir: Path = mods_dir.resolve()
        self.settings_manager: SettingsManager = SettingsManager.get()
        self.cloud: SupabaseClient = SupabaseClient()
        self._cache_file: Path = get_settings_path().parent / "catalog_cache.json"
        self._collections_cache_file: Path = (
            get_settings_path().parent / "collections_cache.json"
        )
        self._user_ratings: dict[str, float] = {}
        self._catalog_items: list[CommunityModItem] = []
        self._community_collections: list[CommunityCollectionItem] = []

    def _client(self) -> ModBrowserClient:
        """Returns `self` typed as the composed `ModBrowserClient`."""
        return cast("ModBrowserClient", self)

    @property
    def _settings(self) -> AppSettings:
        return self.settings_manager.settings
