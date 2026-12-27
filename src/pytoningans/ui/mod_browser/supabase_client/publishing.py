from __future__ import annotations

import json
from pprint import pprint
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .base import SupabaseBase


def _with_migration_hint(err_body: str) -> str:
    if "author_avatar_url" in err_body:
        return (
            f"{err_body} (Hint: run supabase/migrations/004_author_avatars.sql "
            "in the Supabase SQL Editor.)"
        )
    if "dependencies" in err_body or "optional_dependencies" in err_body:
        return (
            f"{err_body} (Hint: run supabase/migrations/002_mod_dependencies.sql "
            "in the Supabase SQL Editor.)"
        )
    return err_body


class SupabasePublishingMixin(SupabaseBase):
    """Database mutations for publishing, updating, and unpublishing mods."""

    def publish_new_mod(
        self, mod_data: dict[str, Any], release_data: dict[str, Any]
    ) -> tuple[bool, str]:
        """
        Inserts a new mod and its initial release into
        `public.mods` and `public.mod_releases`.
        """
        if not self.is_configured:
            print("[publish_new_mod] Cloud database not configured.")
            return False, "Cloud database not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        # Upsert handling allows retries without 409 Conflict errors
        headers["Prefer"] = "resolution=merge-duplicates,return=representation"

        mods_endpoint: str = f"{self.base_url}/rest/v1/mods"
        payload: bytes = json.dumps(mod_data).encode("utf-8")
        req = urllib.request.Request(
            mods_endpoint, data=payload, headers=headers, method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
        except urllib.error.HTTPError as e:
            err_body: str = _with_migration_hint(self._decode_http_error(e))
            pprint(
                f"[publish_new_mod] Failed to register mod (HTTP {e.code}): {err_body}"
            )
            return False, f"Failed to register mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            print(f"[publish_new_mod] Connection error registering mod: {e}")
            return False, f"Connection error registering mod: {e}"

        rel_endpoint: str = f"{self.base_url}/rest/v1/mod_releases"
        rel_payload: bytes = json.dumps(release_data).encode("utf-8")
        rel_req = urllib.request.Request(
            rel_endpoint, data=rel_payload, headers=headers, method="POST"
        )

        try:
            with urllib.request.urlopen(rel_req, timeout=10):
                print(
                    "[publish_new_mod] Successfully registered mod and release in cloud database."
                )
                return True, "Successfully registered mod and release in cloud database."
        except urllib.error.HTTPError as e:
            err_body = _with_migration_hint(self._decode_http_error(e))
            pprint(
                f"[publish_new_mod] Mod registered, but release entry failed (HTTP {e.code}): {err_body}"
            )
            return (
                False,
                f"Mod registered, but release entry failed (HTTP {e.code}): {err_body}"
            )
        except Exception as e:
            print(f"[publish_new_mod] Mod registered, but release entry failed: {e}")
            return (
                False,
                f"Mod registered, but release entry failed: {e}"
            )

    def publish_release_update(
        self, mod_id: str, mod_update: dict[str, Any], release_data: dict[str, Any]
    ) -> tuple[bool, str]:
        """Updates public.mods and appends a new release row in public.mod_releases."""
        if not self.is_configured:
            return False, "Cloud database not configured."

        mod_patch_url: str = (
            f"{self.base_url}/rest/v1/mods?id=eq.{urllib.parse.quote(mod_id)}"
        )
        headers: dict[str, str] = self._headers(requires_auth=True)
        patch_payload: bytes = json.dumps(mod_update).encode("utf-8")
        req = urllib.request.Request(
            mod_patch_url, data=patch_payload, headers=headers, method="PATCH"
        )

        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
        except urllib.error.HTTPError as e:
            err_body: str = _with_migration_hint(self._decode_http_error(e))
            return False, f"Failed to update mod entry (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Connection error: {e}"

        rel_endpoint: str = f"{self.base_url}/rest/v1/mod_releases"
        headers["Prefer"] = "resolution=merge-duplicates"
        rel_payload: bytes = json.dumps(release_data).encode("utf-8")
        rel_req = urllib.request.Request(
            rel_endpoint, data=rel_payload, headers=headers, method="POST"
        )

        try:
            with urllib.request.urlopen(rel_req, timeout=10):
                return True, "Successfully published release update to cloud."
        except Exception as e:
            return False, f"Failed to register release in cloud: {e}"

    def unpublish_mod(self, mod_id: str) -> tuple[bool, str]:
        """Deletes a mod and its associated releases from the cloud database."""
        if not self.is_configured:
            return False, "Supabase cloud is not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        # Foreign key ON DELETE CASCADE in PostgreSQL automatically
        # cleans up public.mod_releases
        headers["Prefer"] = "return=representation"
        mod_endpoint: str = (
            f"{self.base_url}/rest/v1/mods?id=eq.{urllib.parse.quote(mod_id)}"
        )
        mod_req = urllib.request.Request(mod_endpoint, headers=headers, method="DELETE")

        try:
            with urllib.request.urlopen(mod_req, timeout=10) as resp:
                raw_body: str = resp.read().decode("utf-8").strip()
                data = json.loads(raw_body) if raw_body else []
                if data or resp.status in (200, 204):
                    return True, f"Mod '{mod_id}' unpublished successfully."
                return False, f"Mod '{mod_id}' not found or not deleted."
        except urllib.error.HTTPError as e:
            err_body: str = self._decode_http_error(e)
            return False, f"Failed to unpublish mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Failed to unpublish mod: {e}"
