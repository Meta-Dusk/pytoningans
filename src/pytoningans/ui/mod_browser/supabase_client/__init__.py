"""
PyToNingans Mod Browser - Supabase Cloud REST Client
===================================================
Provides PostgREST API operations for community mods, releases, and ratings.
Package archives are hosted on public GitHub repositories and downloaded directly.
Designed with timeouts and graceful error handling for robust offline/online resilience.
"""
from __future__ import annotations

from .base import CloudResult, SupabaseBase
from .catalog import SupabaseCatalogMixin
from .collections import SupabaseCollectionsMixin
from .moderation import SupabaseModerationMixin
from .publishing import SupabasePublishingMixin
from .storage import SupabaseStorageMixin


class SupabaseClient(
    SupabaseCatalogMixin,
    SupabaseCollectionsMixin,
    SupabasePublishingMixin,
    SupabaseStorageMixin,
    SupabaseModerationMixin,
    SupabaseBase,
):
    """Client for querying and updating Supabase database tables and storage."""


__all__ = ["CloudResult", "SupabaseClient"]
