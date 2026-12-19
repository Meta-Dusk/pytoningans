"""
PyToNingans Mod Browser - Supabase Cloud REST Client
===================================================
Provides PostgREST API operations and Storage bucket management for community mods,
releases, package archives, and ratings.
Designed with timeouts and graceful error handling for robust offline/online resilience.
"""
from __future__ import annotations

import json, time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional
from pprint import pprint
import urllib.error, urllib.parse, urllib.request

from ...utils import get_app_version, _DEFAULT_APP_VERSION
from pytoningans.core.roles import save_cached_roles
from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.constants import VerificationStatus
from .models import parse_semver as _psv
from .auth import AuthManager

if TYPE_CHECKING:
    from .auth import AuthSession, UserProfile


@dataclass(frozen=True, slots=True, kw_only=True)
class CloudResult[T]:
    """Lightweight generic DTO returned by Supabase cloud operations."""

    success: bool
    message: str
    data: T


# TODO: Refactor SupabaseClient to use mixins or just separate into different modules
class SupabaseClient:
    """Client for querying and updating Supabase database tables and storage."""

    def __init__(self, auth: Optional[AuthManager] = None) -> None:
        self.auth: AuthManager = auth or AuthManager.get()

    @property
    def is_configured(self) -> bool:
        return bool(self.auth.supabase_url and self.auth.supabase_pub_key)

    @property
    def base_url(self) -> str:
        return self.auth.supabase_url

    @property
    def publishable_key(self) -> str:
        return self.auth.supabase_pub_key

    def _headers(self, requires_auth: bool = False, is_upload: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {
            "apikey": self.publishable_key,
            "User-Agent": f"PyToNingans/{get_app_version()}",
        }
        if not is_upload:
            headers["Content-Type"] = "application/json"

        self.auth.ensure_valid_session()

        # user = self.auth.current_user
        current_sesh: Optional[AuthSession] = self.auth._store.current_session
        token: Optional[str] = current_sesh.access_token if current_sesh is not None else None

        if token and token != "mock_local_token" and token != "mock_google_token":
            print("[_headers] Using JWT")
            headers["Authorization"] = f"Bearer {token}"
        elif requires_auth:
            print("[_headers] Using default pub key")
            headers["Authorization"] = f"Bearer {self.publishable_key}"
        else:
            print("[_headers] Using default pub key")
            headers["Authorization"] = f"Bearer {self.publishable_key}"

        return headers

    def fetch_creator_roles(self) -> list[dict[str, Any]]:
        """
        Fetches creator roles from public.creator_roles and caches them locally.
        Gracefully returns empty list if table does not exist or network fails.
        """
        if not self.is_configured:
            return []

        endpoint: str = (
            self.base_url +
            "/rest/v1/creator_roles?select=user_id,role,handle,github_username,email"
        )
        headers: dict[str, str] = self._headers(requires_auth=False)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
                save_cached_roles(data)
                return data
        except Exception:
            pass
        return []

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
                formatted_items: list[dict[str, Any]] = []

                for row in data:
                    ratings_list: list[dict[str, Any]] = row.get("mod_ratings", [])
                    rating_count = len(ratings_list)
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
                    # incorrectly appear outdated (Supabase rows may carry old values
                    # if only the releases table was updated).
                    latest_release: dict[str, Any] = releases_list[0] if releases_list else {}
                    effective_config_version: int = max(
                        int(row.get("config_version", CURRENT_CONFIG_VERSION)),
                        int(latest_release.get("config_version", CURRENT_CONFIG_VERSION)),
                    )
                    # Pick whichever target_app_version is higher between the row and the latest release.
                    row_app_ver: str = row.get("target_app_version") or _DEFAULT_APP_VERSION
                    rel_app_ver: str = latest_release.get("target_app_version") or _DEFAULT_APP_VERSION
                    effective_target_app_version: str = (
                        rel_app_ver if _psv(rel_app_ver) >= _psv(row_app_ver) else row_app_ver
                    )

                    formatted_items.append({
                        "id": row.get("id"),
                        "name": row.get("name"),
                        "entity_type": row.get("entity_type"),
                        "version": row.get("version"),
                        "author": row.get("author"),
                        "author_id": row.get("author_id"),
                        "description": row.get("description", ""),
                        "tags": list(row.get("tags") or []),
                        "rating": avg_rating,
                        "rating_count": rating_count,
                        "downloads": int(row.get("downloads", 0)),
                        "size_bytes": int(row.get("size_bytes", 0)),
                        "is_pack": bool(row.get("is_pack", False)),
                        "contained_entities": list(row.get("contained_entities") or []),
                        "icon_url": row.get("icon_url"),
                        "package_url": row.get("package_url"),
                        "config_version": effective_config_version,
                        "target_app_version": effective_target_app_version,
                        "created_at": str(row.get("created_at", ""))[:10],
                        "updated_at": str(row.get("updated_at", ""))[:10],
                        "verification_status": row.get("verification_status", VerificationStatus.PENDING.value),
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
                            }
                            for r in releases_list
                        ],
                    })

                return CloudResult(
                    success=True,
                    message=f"Loaded {len(formatted_items)} mods from cloud.",
                    data=formatted_items,
                )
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

    def upload_package(self, zip_path: Path, filename: str) -> CloudResult[Optional[str]]:
        """
        Uploads a package zip archive to the 'mods' storage bucket and returns its public URL.
        """
        if not self.is_configured:
            print(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                " msg=\"Cloud storage not configured.\"\n"
                " url=None"
            )
            return CloudResult(
                success=False, message="Cloud storage not configured.", data=None
            )

        if not zip_path.exists():
            print(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                f" msg=\"Zip file does not exist: {zip_path}\"\n"
                " url=None"
            )
            return CloudResult(
                success=False,
                message=f"Zip file does not exist: {zip_path}",
                data=None,
            )
        
        print(f"Zip file created at: {zip_path}")

        clean_filename: str = urllib.parse.quote(filename.replace(" ", "_"), safe="/")
        endpoint: str = f"{self.base_url}/storage/v1/object/mods/{clean_filename}"

        headers: dict[str, str] = self._headers(requires_auth=True, is_upload=True)
        headers["Content-Type"] = "application/zip"
        headers["x-upsert"] = "true"

        data_bytes: bytes = zip_path.read_bytes()
        req = urllib.request.Request(endpoint, data=data_bytes, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                public_url = f"{self.base_url}/storage/v1/object/public/mods/{clean_filename}"
                print(
                    "[upload_package] Upload status...\n"
                    " ok=True\n"
                    " msg=\"Uploaded package to cloud storage.\"\n"
                    f" url={public_url}"
                )
                return CloudResult(
                    success=True,
                    message="Uploaded package to cloud storage.",
                    data=public_url,
                )
        except urllib.error.HTTPError as e:
            try:
                err_text = e.read().decode("utf-8")
            except Exception:
                err_text = str(e)
            pprint(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                f" msg=\"Storage upload failed (HTTP {e.code}): {err_text}\"\n"
                " url=None"
            )
            return CloudResult(
                success=False,
                message=f"Storage upload failed (HTTP {e.code}): {err_text}",
                data=None,
            )
        except Exception as e:
            print(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                f" msg=\"Failed to upload package: {e}\"\n"
                " url=None"
            )
            return CloudResult(
                success=False, message=f"Failed to upload package: {e}", data=None
            )

    def publish_new_mod(self, mod_data: dict[str, Any], release_data: dict[str, Any]) -> tuple[bool, str]:
        """Inserts a new mod and its initial release into public.mods and public.mod_releases."""
        if not self.is_configured:
            print("[publish_new_mod] Cloud database not configured.")
            return False, "Cloud database not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)
        # Upsert handling allows retries without 409 Conflict errors
        headers["Prefer"] = "resolution=merge-duplicates,return=representation"

        # Register or update parent mod record
        mods_endpoint: str = f"{self.base_url}/rest/v1/mods"
        payload: bytes = json.dumps(mod_data).encode("utf-8")
        req = urllib.request.Request(mods_endpoint, data=payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            pprint(f"[publish_new_mod] Failed to register mod (HTTP {e.code}): {err_body}")
            return False, f"Failed to register mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            print(f"[publish_new_mod] Connection error registering mod: {e}")
            return False, f"Connection error registering mod: {e}"

        # Insert initial release record
        rel_endpoint: str = f"{self.base_url}/rest/v1/mod_releases"
        rel_payload: bytes = json.dumps(release_data).encode("utf-8")
        rel_req = urllib.request.Request(rel_endpoint, data=rel_payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(rel_req, timeout=10):
                print("[publish_new_mod] Successfully registered mod and release in cloud database.")
                return True, "Successfully registered mod and release in cloud database."
        except urllib.error.HTTPError as e:
            err_body: str = e.read().decode("utf-8", errors="replace")
            pprint(f"[publish_new_mod] Mod registered, but release entry failed (HTTP {e.code}): {err_body}")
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

        # Update mods table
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

        # Insert new release row
        rel_endpoint: str = f"{self.base_url}/rest/v1/mod_releases"
        headers["Prefer"] = "resolution=merge-duplicates"
        rel_payload: bytes = json.dumps(release_data).encode("utf-8")
        rel_req = urllib.request.Request(rel_endpoint, data=rel_payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(rel_req, timeout=10):
                return True, "Successfully published release update to cloud."
        except Exception as e:
            return False, f"Failed to register release in cloud: {e}"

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

    def download_package(self, download_url: str, destination_path: Path) -> tuple[bool, str]:
        """Downloads a zip package from a remote URL into destination_path."""
        headers: dict[str, str] = self._headers(requires_auth=False)
        req = urllib.request.Request(download_url, headers=headers, method="GET")

        try:
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(req, timeout=30) as resp, open(destination_path, "wb") as f:
                while chunk := resp.read(65536):
                    f.write(chunk)
            return True, f"Package downloaded ({destination_path.stat().st_size} bytes)."
        except Exception as e:
            if destination_path.exists():
                destination_path.unlink()
            return False, f"Failed to download package: {e}"

    def is_admin(self, *, allow_devs: bool = False) -> bool:
        """Checks if the current authenticated user is an admin."""
        print("[is_admin] Checking if user is an admin... [1/2]")
        if not self.is_configured:
            print("[is_admin] Cloud Client not configured! [2/2]")
            return False

        user: Optional[UserProfile] = self.auth.current_user
        if user is None or not user.id:
            print("[is_admin] Current user is nonexistent. [2/2]")
            return False
        
        if allow_devs and user.is_developer:
            print("[is_admin] Detected developer (allow_devs). [2/2]")
            return True

        endpoint: str = f"{self.base_url}/rest/v1/admins?select=user_id&user_id=eq.{user.id}"
        headers: dict[str, str] = self._headers(requires_auth=True)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
                data_check: bool = len(data) > 0
                print(f"[is_admin] User is{"" if data_check else " NOT"} an admin [2/2]")
                return data_check
        except Exception as e:
            pprint(f"[is_admin] Failed to check [2/2]:\n{e}")
            return False

    def fetch_pending_mods(self) -> CloudResult[list[dict[str, Any]]]:
        """Fetches all mods with `verification_status = 'pending'` for admin review."""
        if not self.is_configured:
            return CloudResult(
                success=False, message="Supabase cloud is not configured.", data=[]
            )

        endpoint: str = (
            f"{self.base_url}/rest/v1/mods?select=*,"
            "mod_releases(*)&verification_status=eq.pending&order=created_at.desc"
        )
        headers: dict[str, str] = self._headers(requires_auth=True)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
                return CloudResult(
                    success=True,
                    message=f"Loaded {len(data)} pending mods.",
                    data=data,
                )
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

    def verify_mod(
        self, mod_id: str, status: str, verified_by: str,
    ) -> tuple[bool, str]:
        """
        Approves or rejects a mod's verification status (admin only).

        Args:
            mod_id (str): Mod ID
            status (str): Mod verification status "(approved | pending | rejected)"
            verified_by (str): UUID of who verified

        Returns:
            tuple[bool, str]: (success, msg)
        """
        if not self.is_configured:
            return False, "Supabase cloud is not configured."

        if status not in ("approved", "rejected"):
            return False, "Invalid verification status. Must be 'approved' or 'rejected'."

        endpoint: str = f"{self.base_url}/rest/v1/mods?id=eq.{urllib.parse.quote(mod_id)}"
        headers: dict[str, str] = self._headers(requires_auth=True)
        headers["Prefer"] = "return=representation"

        payload: dict[str, Any] = {
            "verification_status": status,
            "verified_by": verified_by,
            "verified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        payload_bytes: bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(endpoint, data=payload_bytes, headers=headers, method="PATCH")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data: list[dict[str, Any]] = json.loads(resp.read().decode("utf-8"))
                if data:
                    return True, f"Mod {mod_id} {status} successfully."
                return False, f"Mod {mod_id} not found or not updated."
        except urllib.error.HTTPError as e:
            err_body: str = e.read().decode("utf-8", errors="replace")
            return False, f"Failed to verify mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Failed to verify mod: {e}"
    
    def delete_package(self, filename: str) -> tuple[bool, str]:
        """Deletes a package zip archive from the 'mods' storage bucket."""
        if not self.is_configured:
            return False, "Cloud storage not configured."

        clean_filename: str = urllib.parse.quote(filename.replace(" ", "_"), safe="/")
        endpoint: str = f"{self.base_url}/storage/v1/object/mods/{clean_filename}"
        headers: dict[str, str] = self._headers(requires_auth=True, is_upload=True)

        req = urllib.request.Request(endpoint, headers=headers, method="DELETE")

        try:
            with urllib.request.urlopen(req, timeout=10):
                print(f"[delete_package] Successfully deleted '{filename}' from cloud storage.")
                return True, f"Deleted package '{filename}' from cloud storage."
        except urllib.error.HTTPError as e:
            err_text = e.read().decode("utf-8", errors="replace")
            pprint(f"[delete_package] Failed to delete '{filename}' (HTTP {e.code}): {err_text}")
            return False, f"Storage delete failed (HTTP {e.code}): {err_text}"
        except Exception as e:
            print(f"[delete_package] Connection error deleting package '{filename}': {e}")
            return False, f"Failed to delete package: {e}"

    def unpublish_mod(self, mod_id: str) -> tuple[bool, str]:
        """Deletes a mod, its associated releases, and its storage package files from the cloud."""
        if not self.is_configured:
            return False, "Supabase cloud is not configured."

        headers: dict[str, str] = self._headers(requires_auth=True)

        # Fetch mod and release package URLs prior to DB row deletion
        fetch_url: str = (
            f"{self.base_url}/rest/v1/mods?"
            f"id=eq.{urllib.parse.quote(mod_id)}&select=package_url,mod_releases(download_url)"
        )
        fetch_req = urllib.request.Request(fetch_url, headers=headers, method="GET")

        filenames_to_delete: set[str] = set()
        try:
            with urllib.request.urlopen(fetch_req, timeout=8) as resp:
                raw_fetch = resp.read().decode("utf-8").strip()
                if raw_fetch:
                    mod_rows = json.loads(raw_fetch)
                    if mod_rows:
                        mod_data = mod_rows[0]
                        # Extract main mod package filename
                        if fname := self._extract_storage_filename(mod_data.get("package_url")):
                            filenames_to_delete.add(fname)
                        # Extract release package filenames
                        for rel in mod_data.get("mod_releases", []):
                            if fname := self._extract_storage_filename(rel.get("download_url")):
                                filenames_to_delete.add(fname)
        except Exception as e:
            print(f"[unpublish_mod] Warning: Could not pre-fetch package files for cleanup: {e}")

        # Delete storage files
        for filename in filenames_to_delete:
            self.delete_package(filename)

        # Delete row from public.mods
        #? Note: Foreign key ON DELETE CASCADE in PostgreSQL automatically cleans up public.mod_releases
        headers["Prefer"] = "return=representation"
        mod_endpoint: str = f"{self.base_url}/rest/v1/mods?id=eq.{urllib.parse.quote(mod_id)}"
        mod_req = urllib.request.Request(mod_endpoint, headers=headers, method="DELETE")

        try:
            with urllib.request.urlopen(mod_req, timeout=10) as resp:
                raw_body = resp.read().decode("utf-8").strip()
                data = json.loads(raw_body) if raw_body else []
                if data or resp.status in (200, 204):
                    return True, f"Mod '{mod_id}' unpublished successfully."
                return False, f"Mod '{mod_id}' not found or not deleted."
        except urllib.error.HTTPError as e:
            err_body: str = e.read().decode("utf-8", errors="replace")
            return False, f"Failed to unpublish mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Failed to unpublish mod: {e}"

    @staticmethod
    def _extract_storage_filename(url: Optional[str]) -> Optional[str]:
        """Extracts the decoded object filename from a Supabase Storage public URL."""
        if not url:
            return None
        path: str = urllib.parse.urlparse(url).path
        marker: str = "/storage/v1/object/public/mods/"
        if marker in path:
            raw: str = path.split(marker, 1)[1]
        else:
            raw = path.rstrip("/").rsplit("/", 1)[-1]
        decoded: str = urllib.parse.unquote(raw).lstrip("/")
        return decoded or None

    def list_bucket_files(
        self, prefix: str = "", limit: int = 1000
    ) -> CloudResult[list[dict[str, Any]]]:
        """Lists all object entries in the 'mods' Supabase Storage bucket."""
        if not self.is_configured:
            return CloudResult(
                success=False, message="Cloud storage not configured.", data=[]
            )

        endpoint: str = f"{self.base_url}/storage/v1/object/list/mods"
        headers: dict[str, str] = self._headers(requires_auth=True)
        all_items: list[dict[str, Any]] = []
        offset: int = 0

        try:
            while True:
                payload: bytes = json.dumps({
                    "prefix": prefix,
                    "limit": limit,
                    "offset": offset,
                    "sortBy": {"column": "name", "order": "asc"},
                }).encode("utf-8")
                req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw: str = resp.read().decode("utf-8").strip()
                    batch: list[dict[str, Any]] = json.loads(raw) if raw else []
                if not isinstance(batch, list):
                    break
                for entry in batch:
                    if isinstance(entry, dict) and entry.get("name") and entry.get("id") is not None:
                        all_items.append(entry)
                if len(batch) < limit:
                    break
                offset += limit
            return CloudResult(
                success=True,
                message=f"Listed {len(all_items)} files.",
                data=all_items,
            )
        except urllib.error.HTTPError as e:
            err_body: str = e.read().decode("utf-8", errors="replace")
            return CloudResult(
                success=False,
                message=f"Storage list failed (HTTP {e.code}): {err_body}",
                data=[],
            )
        except Exception as e:
            return CloudResult(
                success=False,
                message=f"Failed to list storage bucket: {e}",
                data=[],
            )

    def cleanup_old_packages(
        self,
        mod_id: str,
        keep_filename: str,
        extra_urls: Optional[list[Optional[str]]] = None,
    ) -> tuple[int, list[str]]:
        """
        Deletes superseded zip archives for `mod_id` from the 'mods' bucket,
        keeping `keep_filename`.
        """
        if not self.is_configured:
            return 0, ["Cloud storage not configured."]

        keep_set: set[str] = {
            keep_filename,
            keep_filename.replace(" ", "_"),
            urllib.parse.unquote(keep_filename),
        }
        candidates: set[str] = set()

        for url in extra_urls or []:
            if (fname := self._extract_storage_filename(url)) is not None:
                candidates.add(fname)

        try:
            headers: dict[str, str] = self._headers(requires_auth=True)
            fetch_url: str = (
                f"{self.base_url}/rest/v1/mods?"
                f"id=eq.{urllib.parse.quote(mod_id)}&select=package_url,mod_releases(download_url)"
            )
            req = urllib.request.Request(fetch_url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw: str = resp.read().decode("utf-8").strip()
                rows: list[dict[str, Any]] = json.loads(raw) if raw else []
                if rows:
                    row: dict[str, Any] = rows[0]
                    if (
                        fname := self._extract_storage_filename(row.get("package_url"))
                    ) is not None:
                        candidates.add(fname)
                    for rel in row.get("mod_releases") or []:
                        if fname := self._extract_storage_filename(rel.get("download_url")):
                            candidates.add(fname)
        except Exception:
            pass

        try:
            list_res = self.list_bucket_files()
            if list_res.success:
                mod_prefix: str = f"{mod_id}_v"
                norm_prefix: str = f"{mod_id.replace(' ', '_')}_v"
                for entry in list_res.data:
                    fname = str(entry.get("name", ""))
                    if (
                        (fname.startswith(mod_prefix) or fname.startswith(norm_prefix))
                        and fname.endswith(".zip")
                    ):
                        candidates.add(fname)
        except Exception:
            pass

        stale: list[str] = sorted(
            fname for fname in candidates
            if fname not in keep_set and fname.replace(" ", "_") not in keep_set
        )
        deleted_count: int = 0
        errors: list[str] = []
        for fname in stale:
            del_ok, del_msg = self.delete_package(fname)
            if del_ok:
                deleted_count += 1
            else:
                errors.append(del_msg)

        return deleted_count, errors

    def purge_all_old_packages(self) -> CloudResult[dict[str, int]]:
        """
        Admin-only cleanup: deletes all superseded or orphaned `.zip` archives
        from the 'mods' storage bucket while keeping the latest version of every mod.
        """
        if not self.is_configured:
            return CloudResult(
                success=False, message="Supabase cloud is not configured.", data={}
            )

        if not self.is_admin():
            return CloudResult(
                success=False,
                message="Access denied: Admin privileges are required to purge cloud storage.",
                data={},
            )

        headers: dict[str, str] = self._headers(requires_auth=True)
        endpoint: str = (
            f"{self.base_url}/rest/v1/mods"
            "?select=id,version,package_url,mod_releases(version,download_url)"
        )
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw: str = resp.read().decode("utf-8").strip()
                mod_rows: list[dict[str, Any]] = json.loads(raw) if raw else []
        except urllib.error.HTTPError as e:
            err_body: str = e.read().decode("utf-8", errors="replace")
            return CloudResult(
                success=False,
                message=f"Failed to fetch mods metadata (HTTP {e.code}): {err_body}",
                data={},
            )
        except Exception as e:
            return CloudResult(
                success=False, message=f"Failed to fetch mods metadata: {e}", data={}
            )

        active_filenames: set[str] = set()
        release_filenames: set[str] = set()

        for row in mod_rows:
            main_fname: Optional[str] = self._extract_storage_filename(row.get("package_url"))
            releases: list[dict[str, Any]] = row.get("mod_releases") or []
            if main_fname:
                active_filenames.add(main_fname)
                active_filenames.add(main_fname.replace(" ", "_"))
            elif releases:
                best_rel = max(
                    (r for r in releases if r.get("download_url")),
                    key=lambda r: _psv(str(r.get("version") or "0.0.0")),
                    default=None,
                )
                if best_rel is not None:
                    best_fname = self._extract_storage_filename(best_rel.get("download_url"))
                    if best_fname:
                        active_filenames.add(best_fname)
                        active_filenames.add(best_fname.replace(" ", "_"))

            for rel in releases:
                if rf := self._extract_storage_filename(rel.get("download_url")):
                    release_filenames.add(rf)

        list_res = self.list_bucket_files()
        size_map: dict[str, int] = {}
        bucket_zips: set[str] = set()
        if list_res.success:
            for entry in list_res.data:
                fname: str = str(entry.get("name", ""))
                meta: dict[str, Any] = entry.get("metadata") or {}
                raw_size = meta.get("size", 0)
                try:
                    size_map[fname] = int(raw_size or 0)
                except (TypeError, ValueError):
                    size_map[fname] = 0
                if fname.endswith(".zip"):
                    bucket_zips.add(fname)

        stale: list[str] = sorted(
            fname for fname in (release_filenames | bucket_zips)
            if fname not in active_filenames and fname.replace(" ", "_") not in active_filenames
        )

        deleted: int = 0
        failed: int = 0
        freed_bytes: int = 0
        for fname in stale:
            del_ok, _ = self.delete_package(fname)
            if del_ok:
                deleted += 1
                freed_bytes += size_map.get(fname, 0)
            else:
                failed += 1

        kept: int = len({f.replace(" ", "_") for f in active_filenames})
        if deleted == 0 and failed == 0:
            summary: str = f"Supabase Storage is already clean ({kept} active package(s) kept)."
        else:
            size_note: str = ""
            if freed_bytes >= 1024 * 1024:
                size_note = f" ({freed_bytes / (1024 * 1024):.2f} MB freed)"
            elif freed_bytes > 0:
                size_note = f" ({freed_bytes / 1024:.1f} KB freed)"
            summary = (
                f"Purged {deleted} old archive(s){size_note}; kept {kept} active package(s)."
            )
            if failed > 0:
                summary += f" ({failed} deletion(s) failed.)"

        return CloudResult(
            success=True,
            message=summary,
            data={
                "deleted": deleted,
                "failed": failed,
                "kept": kept,
                "freed_bytes": freed_bytes,
            },
        )
