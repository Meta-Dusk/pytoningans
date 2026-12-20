"""
PyToNingans Mod Browser - Supabase Cloud REST Client
===================================================
Provides PostgREST API operations and Storage bucket management for community mods,
releases, package archives, and ratings.
Designed with timeouts and graceful error handling for robust offline/online resilience.
"""
from __future__ import annotations

from .base import CloudResult, SupabaseBase
from .catalog import SupabaseCatalogMixin
from .moderation import SupabaseModerationMixin
from .publishing import SupabasePublishingMixin
from .storage import SupabaseStorageMixin


class SupabaseClient(
    SupabaseCatalogMixin,
    SupabasePublishingMixin,
    SupabaseStorageMixin,
    SupabaseModerationMixin,
    SupabaseBase,
):
    """Client for querying and updating Supabase database tables and storage."""


__all__ = ["CloudResult", "SupabaseClient"]
