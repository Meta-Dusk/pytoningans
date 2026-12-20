from __future__ import annotations

import json
from pprint import pprint
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .base import SupabaseBase


class SupabasePublishingMixin(SupabaseBase):
    """Database mutations for publishing, updating, and unpublishing mods."""

    def publish_new_mod(
        self, mod_data: dict[str, Any], release_data: dict[str, Any]
    ) -> tuple[bool, str]:
        """Inserts a new mod and its initial release into public.mods and public.mod_releases."""
        if not self.is_configured:
            print("[publish_new_mod] Cloud database not configured.")
            return False, "Cloud database not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        # Upsert handling allows retries without 409 Conflict errors
        headers["Prefer"] = "resolution=merge-duplicates,return=representation"

        mods_endpoint: str = f"{self.base_url}/rest/v1/mods"
        payload: bytes = json.dumps(mod_data).encode("utf-8")
        req = urllib.request.Request(mods_endpoint, data=payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
        except urllib.error.HTTPError as e:
            err_body: str = self._decode_http_error(e)
            pprint(f"[publish_new_mod] Failed to register mod (HTTP {e.code}): {err_body}")
            return False, f"Failed to register mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            print(f"[publish_new_mod] Connection error registering mod: {e}")
            return False, f"Connection error registering mod: {e}"

        rel_endpoint: str = f"{self.base_url}/rest/v1/mod_releases"
        rel_payload: bytes = json.dumps(release_data).encode("utf-8")
        rel_req = urllib.request.Request(rel_endpoint, data=rel_payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(rel_req, timeout=10):
                print("[publish_new_mod] Successfully registered mod and release in cloud database.")
                return True, "Successfully registered mod and release in cloud database."
        except urllib.error.HTTPError as e:
            err_body = self._decode_http_error(e)
            pprint(
                f"[publish_new_mod] Mod registered, but release entry failed (HTTP {e.code}): {err_body}"
            )
            return False, f"Mod registered, but release entry failed (HTTP {e.code}): {err_body}"
        except Exception as e:
            print(f"[publish_new_mod] Mod registered, but release entry failed: {e}")
            return False, f"Mod registered, but release entry failed: {e}"

    def publish_release_update(
        self, mod_id: str, mod_update: dict[str, Any], release_data: dict[str, Any]
    ) -> tuple[bool, str]:
        """Updates public.mods and appends a new release row in public.mod_releases."""
        if not self.is_configured:
            return False, "Cloud database not configured."

        mod_patch_url: str = f"{self.base_url}/rest/v1/mods?id=eq.{urllib.parse.quote(mod_id)}"
        headers: dict[str, str] = self._headers(requires_auth=True)
        patch_payload: bytes = json.dumps(mod_update).encode("utf-8")
        req = urllib.request.Request(mod_patch_url, data=patch_payload, headers=headers, method="PATCH")

        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
        except urllib.error.HTTPError as e:
            return False, f"Failed to update mod entry: HTTP {e.code}"
        except Exception as e:
            return False, f"Connection error: {e}"

        rel_endpoint: str = f"{self.base_url}/rest/v1/mod_releases"
        headers["Prefer"] = "resolution=merge-duplicates"
        rel_payload: bytes = json.dumps(release_data).encode("utf-8")
        rel_req = urllib.request.Request(rel_endpoint, data=rel_payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(rel_req, timeout=10):
                return True, "Successfully published release update to cloud."
        except Exception as e:
            return False, f"Failed to register release in cloud: {e}"

    def _fetch_mod_storage_filenames(
        self, mod_id: str, headers: dict[str, str]
    ) -> set[str]:
        filenames: set[str] = set()
        fetch_url: str = (
            f"{self.base_url}/rest/v1/mods?"
            f"id=eq.{urllib.parse.quote(mod_id)}&select=package_url,mod_releases(download_url)"
        )
        fetch_req = urllib.request.Request(fetch_url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(fetch_req, timeout=8) as resp:
                raw_fetch: str = resp.read().decode("utf-8").strip()
        except Exception as e:
            print(f"[unpublish_mod] Warning: Could not pre-fetch package files for cleanup: {e}")
            return filenames

        if not raw_fetch:
            return filenames
        mod_rows: list[dict[str, Any]] = json.loads(raw_fetch)
        if not mod_rows:
            return filenames

        mod_data: dict[str, Any] = mod_rows[0]
        if fname := self._extract_storage_filename(mod_data.get("package_url")):
            filenames.add(fname)
        for rel in mod_data.get("mod_releases", []):
            if fname := self._extract_storage_filename(rel.get("download_url")):
                filenames.add(fname)
        return filenames

    def unpublish_mod(self, mod_id: str) -> tuple[bool, str]:
        """Deletes a mod, its associated releases, and its storage package files from the cloud."""
        if not self.is_configured:
            return False, "Supabase cloud is not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        for filename in self._fetch_mod_storage_filenames(mod_id, headers):
            self._client().delete_package(filename)

        # Foreign key ON DELETE CASCADE in PostgreSQL automatically cleans up public.mod_releases
        headers["Prefer"] = "return=representation"
        mod_endpoint: str = f"{self.base_url}/rest/v1/mods?id=eq.{urllib.parse.quote(mod_id)}"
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
