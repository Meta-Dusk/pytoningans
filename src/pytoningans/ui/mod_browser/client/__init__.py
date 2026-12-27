"""
PyToNingans Mod Browser - Client and Data Provider
==================================================
Handles catalog fetching, search filtering, download orchestration,
package caching, release updates, and rating submissions.
"""
from __future__ import annotations

from pathlib import Path

from ..catalog_seed import DEFAULT_CATALOG_DATA
from .actions import ModBrowserActionsMixin, PublishResult
from .base import ModBrowserClientBase
from .catalog_ops import CatalogOpsMixin
from .local_scanner import LocalModScannerMixin


class ModBrowserClient(
    LocalModScannerMixin,
    CatalogOpsMixin,
    ModBrowserActionsMixin,
    ModBrowserClientBase,
):
    """Manages community mod browsing, caching, downloads, and local scans."""

    def __init__(self, mods_dir: Path) -> None:
        super().__init__(mods_dir)
        self._load_local_catalog()
        self._load_local_collections_cache()


__all__ = ["ModBrowserClient", "PublishResult", "DEFAULT_CATALOG_DATA"]
