from __future__ import annotations

import json, time
from pprint import pprint
from typing import TYPE_CHECKING, Any, Optional
import urllib.error
import urllib.parse
import urllib.request

from .base import CloudResult, SupabaseBase

if TYPE_CHECKING:
    from ..auth import UserProfile


class SupabaseModerationMixin(SupabaseBase):
    """Admin role verification and mod review/approval endpoints."""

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
                print(f"[is_admin] User is{'' if data_check else ' NOT'} an admin [2/2]")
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
            err_body: str = self._decode_http_error(e)
            return False, f"Failed to verify mod (HTTP {e.code}): {err_body}"
        except Exception as e:
            return False, f"Failed to verify mod: {e}"
