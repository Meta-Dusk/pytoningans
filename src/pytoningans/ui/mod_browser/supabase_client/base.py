from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional, cast
import urllib.error
import urllib.parse

from pytoningans.utils import get_app_version
from ..auth import AuthManager

if TYPE_CHECKING:
    from ..auth import AuthSession
    from . import SupabaseClient


@dataclass(frozen=True, slots=True, kw_only=True)
class CloudResult[T]:
    """Lightweight generic DTO returned by Supabase cloud operations."""

    success: bool
    message: str
    data: T


class SupabaseBase:
    """Shared configuration, auth headers, and URL/error helpers for Supabase mixins."""

    def __init__(self, auth: Optional[AuthManager] = None) -> None:
        self.auth: AuthManager = auth or AuthManager.get()

    def _client(self) -> SupabaseClient:
        """Returns `self` typed as the composed `SupabaseClient`."""
        return cast("SupabaseClient", self)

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

        current_sesh: Optional[AuthSession] = self.auth._store.current_session
        token: Optional[str] = current_sesh.access_token if current_sesh is not None else None

        if token and token != "mock_local_token" and token != "mock_google_token":
            print("[_headers] Using JWT")
            headers["Authorization"] = f"Bearer {token}"
        else:
            print("[_headers] Using default pub key")
            headers["Authorization"] = f"Bearer {self.publishable_key}"

        return headers

    @staticmethod
    def _decode_http_error(err: urllib.error.HTTPError) -> str:
        try:
            return err.read().decode("utf-8", errors="replace")
        except Exception:
            return str(err)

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
