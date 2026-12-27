"""Supabase REST operations for community-shared mod collections."""
from __future__ import annotations

import json
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .base import CloudResult, SupabaseBase


def _with_collections_migration_hint(err_body: str) -> str:
    if "author_avatar_url" in err_body:
        return (
            f"{err_body} (Hint: run supabase/migrations/004_author_avatars.sql "
            "in the Supabase SQL Editor.)"
        )
    if "mod_collections" in err_body:
        return (
            f"{err_body} (Hint: run supabase/migrations/003_mod_collections.sql "
            "in the Supabase SQL Editor.)"
        )
    return err_body


class SupabaseCollectionsMixin(SupabaseBase):
    """CRUD operations for `public.mod_collections`."""

    def fetch_collections(self) -> CloudResult[list[dict[str, Any]]]:
        """Queries community mod collections ordered by most recently updated."""
        if not self.is_configured:
            return CloudResult(
                success=False, message="Supabase cloud is not configured.", data=[]
            )

        endpoint: str = (
            f"{self.base_url}/rest/v1/mod_collections?select=*&order=updated_at.desc"
        )
        headers: dict[str, str] = self._headers(requires_auth=False)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body: str = _with_collections_migration_hint(self._decode_http_error(e))
            return CloudResult(
                success=False,
                message=f"Cloud collections query failed (HTTP {e.code}): {err_body}",
                data=[],
            )
        except Exception as e:
            return CloudResult(
                success=False,
                message=f"Network error loading collections: {e}",
                data=[],
            )

        return CloudResult(
            success=True,
            message=f"Loaded {len(data)} community collection(s).",
            data=data,
        )

    def publish_collection(self, col_data: dict[str, Any]) -> tuple[bool, str]:
        """Upserts a community mod collection into `public.mod_collections`."""
        if not self.is_configured:
            return False, "Cloud database not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        headers["Prefer"] = "resolution=merge-duplicates,return=representation"
        endpoint: str = f"{self.base_url}/rest/v1/mod_collections"
        payload: bytes = json.dumps(col_data).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=payload, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=10):
                return True, "Successfully published collection to community catalog."
        except urllib.error.HTTPError as e:
            err_body: str = _with_collections_migration_hint(self._decode_http_error(e))
            return False, f"Failed to publish collection (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Connection error publishing collection: {e}"

    def unpublish_collection(self, collection_id: str) -> tuple[bool, str]:
        """Deletes a community mod collection from `public.mod_collections`."""
        if not self.is_configured:
            return False, "Supabase cloud is not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        headers["Prefer"] = "return=representation"
        endpoint: str = (
            f"{self.base_url}/rest/v1/mod_collections"
            f"?id=eq.{urllib.parse.quote(collection_id)}"
        )
        req = urllib.request.Request(endpoint, headers=headers, method="DELETE")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_body: str = resp.read().decode("utf-8").strip()
                data = json.loads(raw_body) if raw_body else []
                if data or resp.status in (200, 204):
                    return True, f"Collection '{collection_id}' unpublished."
                return False, f"Collection '{collection_id}' not found or not deleted."
        except urllib.error.HTTPError as e:
            err_body: str = _with_collections_migration_hint(self._decode_http_error(e))
            return False, f"Failed to unpublish collection (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Failed to unpublish collection: {e}"

    def increment_collection_downloads(
        self, collection_id: str, new_count: int = 0
    ) -> None:
        """Best-effort download counter increment via SECURITY DEFINER RPC."""
        del new_count
        if not self.is_configured or not collection_id:
            return
        endpoint: str = f"{self.base_url}/rest/v1/rpc/increment_collection_downloads"
        headers: dict[str, str] = self._headers(requires_auth=False)
        payload: bytes = json.dumps(
            {"target_collection_id": collection_id}
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=payload, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=6):
                pass
        except Exception:
            pass
