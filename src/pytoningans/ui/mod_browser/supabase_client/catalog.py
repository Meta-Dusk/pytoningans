from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Optional
import urllib.error
import urllib.request

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.constants import VerificationStatus
from pytoningans.core.roles import save_cached_roles
from pytoningans.utils import _DEFAULT_APP_VERSION
from ..models import parse_semver as _psv
from .base import CloudResult, SupabaseBase

if TYPE_CHECKING:
    from ..auth import UserProfile


class SupabaseCatalogMixin(SupabaseBase):
    """Catalog queries, creator role caching, and community mod ratings."""

    def fetch_creator_roles(self) -> list[dict[str, Any]]:
        """
        Fetches creator roles from public.creator_roles and caches them locally.
        Gracefully returns empty list if table does not exist or network fails.
        """
        if not self.is_configured:
            return []

        endpoint: str = (
            self.base_url
            + "/rest/v1/creator_roles?select=user_id,role,handle,github_username,email"
        )
        headers: dict[str, str] = self._headers(requires_auth=False)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
                save_cached_roles(data)
                return data
        except Exception:
            return []

    @staticmethod
    def _format_catalog_row(row: dict[str, Any]) -> dict[str, Any]:
        ratings_list: list[dict[str, Any]] = row.get("mod_ratings", [])
        rating_count: int = len(ratings_list)
        avg_rating: float = 10.0
        if rating_count > 0:
            total_pts: float = sum(float(r.get("rating", 10.0)) for r in ratings_list)
            avg_rating = round(total_pts / rating_count, 1)

        releases_list: list[dict[str, Any]] = sorted(
            row.get("mod_releases", []),
            key=lambda r: r.get("created_at", ""),
            reverse=True,
        )

        # Use the latest release's compatibility metadata to override stale
        # top-level row values, so mods updated via new releases don't
        # incorrectly appear outdated.
        latest_release: dict[str, Any] = releases_list[0] if releases_list else {}
        effective_config_version: int = max(
            int(row.get("config_version", CURRENT_CONFIG_VERSION)),
            int(latest_release.get("config_version", CURRENT_CONFIG_VERSION)),
        )
        row_app_ver: str = row.get("target_app_version") or _DEFAULT_APP_VERSION
        rel_app_ver: str = latest_release.get("target_app_version") or _DEFAULT_APP_VERSION
        effective_target_app_version: str = (
            rel_app_ver if _psv(rel_app_ver) >= _psv(row_app_ver) else row_app_ver
        )

        row_deps: list[str] = list(row.get("dependencies") or [])
        rel_deps: list[str] = list(latest_release.get("dependencies") or [])
        row_opt_deps: list[str] = list(row.get("optional_dependencies") or [])
        rel_opt_deps: list[str] = list(latest_release.get("optional_dependencies") or [])

        return {
            "id": row.get("id"),
            "name": row.get("name"),
            "entity_type": row.get("entity_type"),
            "version": row.get("version"),
            "author": row.get("author"),
            "author_id": row.get("author_id"),
            "author_badges": list(row.get("author_badges") or []),
            "github_username": row.get("github_username"),
            "author_avatar_url": row.get("author_avatar_url"),
            "description": row.get("description", ""),
            "tags": list(row.get("tags") or []),
            "dependencies": rel_deps if rel_deps else row_deps,
            "optional_dependencies": rel_opt_deps if rel_opt_deps else row_opt_deps,
            "rating": avg_rating,
            "rating_count": rating_count,
            "downloads": int(row.get("downloads", 0)),
            "size_bytes": int(row.get("size_bytes", 0)),
            "is_pack": bool(row.get("is_pack", False)),
            "contained_entities": list(row.get("contained_entities") or []),
            "icon_url": row.get("icon_url"),
            "preview_image_path": row.get("preview_image_path"),
            "package_url": row.get("package_url"),
            "repo_url": row.get("repo_url"),
            "config_version": effective_config_version,
            "target_app_version": effective_target_app_version,
            "created_at": str(row.get("created_at", ""))[:10],
            "updated_at": str(row.get("updated_at", ""))[:10],
            "verification_status": row.get(
                "verification_status", VerificationStatus.PENDING.value
            ),
            "verified_at": row.get("verified_at"),
            "verified_by": row.get("verified_by"),
            "releases": [
                {
                    "version": r.get("version"),
                    "changelog": r.get("changelog", ""),
                    "created_at": str(r.get("created_at", ""))[:10],
                    "config_version": int(r.get("config_version", CURRENT_CONFIG_VERSION)),
                    "target_app_version": r.get("target_app_version", _DEFAULT_APP_VERSION),
                    "download_url": r.get("download_url"),
                    "package_hash": r.get("package_hash"),
                    "dependencies": list(r.get("dependencies") or []),
                    "optional_dependencies": list(r.get("optional_dependencies") or []),
                }
                for r in releases_list
            ],
        }

    def fetch_catalog(self) -> CloudResult[list[dict[str, Any]]]:
        """Queries the public.mods table including joined mod_releases and mod_ratings."""
        if not self.is_configured:
            return CloudResult(
                success=False, message="Supabase cloud is not configured.", data=[]
            )

        # Refresh creator roles in background
        try:
            self.fetch_creator_roles()
        except Exception:
            pass

        endpoint: str = f"{self.base_url}/rest/v1/mods?select=*,mod_releases(*),mod_ratings(*)"
        headers: dict[str, str] = self._headers(requires_auth=False)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return CloudResult(
                success=False, message=f"Cloud query failed: HTTP {e.code}", data=[]
            )
        except Exception as e:
            return CloudResult(
                success=False,
                message=f"Network error connecting to cloud: {e}",
                data=[],
            )

        formatted_items: list[dict[str, Any]] = [
            self._format_catalog_row(row) for row in data
        ]
        return CloudResult(
            success=True,
            message=f"Loaded {len(formatted_items)} mods from cloud.",
            data=formatted_items,
        )

    def submit_rating(self, mod_id: str, score: float) -> tuple[bool, str]:
        """Submits or updates a rating (1.0 to 10.0) in public.mod_ratings."""
        if not self.is_configured:
            return False, "Cloud database not configured."

        user: Optional[UserProfile] = self.auth.current_user
        if user is None or not user.id:
            return False, "You must be signed in to submit cloud ratings."

        endpoint: str = f"{self.base_url}/rest/v1/mod_ratings"
        headers: dict[str, str] = self._headers(requires_auth=True)
        headers["Prefer"] = "resolution=merge-duplicates"

        payload: bytes = json.dumps({
            "mod_id": mod_id,
            "user_id": user.id,
            "rating": round(score, 1),
        }).encode("utf-8")

        req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10):
                return True, f"Rating of {score:.1f}/10 synchronized to cloud!"
        except Exception as e:
            return False, f"Failed to sync rating to cloud: {e}"

    def increment_mod_downloads(self, mod_id: str) -> None:
        """Best-effort download counter increment via SECURITY DEFINER RPC."""
        if not self.is_configured or not mod_id:
            return
        endpoint: str = f"{self.base_url}/rest/v1/rpc/increment_mod_downloads"
        headers: dict[str, str] = self._headers(requires_auth=False)
        payload: bytes = json.dumps({"target_mod_id": mod_id}).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=payload, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=6):
                pass
        except Exception:
            pass
