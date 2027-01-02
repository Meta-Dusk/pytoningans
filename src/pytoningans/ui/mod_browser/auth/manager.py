"""
PyToNingans Mod Browser - Auth Manager
=======================================
Singleton QObject that composes AuthConfig, AuthSessionStore, and the auth mixin classes
into a single, unified authentication manager for the mod browser.
"""
from __future__ import annotations

import threading, time
import urllib.request
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QObject, Signal

from .config import AuthConfig
from .session import AuthSessionStore, is_local_session
from .models import (
    AuthSession,
    DEFAULT_MAX_SESSION_SECONDS,
    INACTIVITY_TIMEOUT_SECONDS,
    REMEMBER_ME_MAX_SESSION_SECONDS,
    UserProfile,
)
from .profile import AuthProfileMixin
from .sign_in import AuthSignInMixin
from .oauth import AuthOAuthMixin

if TYPE_CHECKING:
    from ..oauth_handler import OAuthCallbackServer


class AuthManager(QObject, AuthProfileMixin, AuthSignInMixin, AuthOAuthMixin):
    """
    Manages user authentication against Supabase Auth (or offline local storage).
    Emits auth_state_changed whenever sign-in, sign-up, or sign-out occurs.

    Composition:
    - ``_config``  — AuthConfig: credential loading/saving and header building
    - ``_store``   — AuthSessionStore: on-disk session persistence and token refresh
    - AuthProfileMixin: creator profile read/write
    - AuthSignInMixin: email/password and local offline sign-in
    - AuthOAuthMixin: OAuth browser-redirect flows
    """

    auth_state_changed = Signal(object)
    """Emits Optional[UserProfile] — None on sign-out."""

    session_expired = Signal(str)
    """Emits human-readable reason when a cloud session expires or is revoked."""

    _instance: Optional[AuthManager] = None

    def __init__(self) -> None:
        super().__init__()
        self._config = AuthConfig()
        self._store = AuthSessionStore(self._config, on_expired=self._handle_session_expired)
        self._oauth_server: Optional[OAuthCallbackServer] = None
        self._oauth_thread: Optional[threading.Thread] = None
            
        self._store.load(on_refresh=self._on_refresh)

    # ------------------------------------------------------------------
    # Singleton access
    # ------------------------------------------------------------------

    @classmethod
    def get(cls) -> AuthManager:
        if cls._instance is None:
            cls._instance = AuthManager()
        return cls._instance

    # ------------------------------------------------------------------
    # Core properties
    # ------------------------------------------------------------------

    @property
    def current_user(self) -> Optional[UserProfile]:
        return (
            self._store.current_session.user if
            self._store.current_session is not None else None
        )

    @property
    def is_authenticated(self) -> bool:
        return self._store.current_session is not None

    @property
    def is_signed_in_account(self) -> bool:
        """
        Returns True when signed into a real cloud account (not a local/offline profile).
        """
        session: Optional[AuthSession] = self._store.current_session
        return session is not None and not is_local_session(session)

    @property
    def is_cloud_configured(self) -> bool:
        return self._config.is_cloud_configured
    
    @property
    def supabase_pub_key(self) -> str:
        return self._config.supabase_pub_key
    
    @property
    def supabase_url(self) -> str:
        return self._config.supabase_url

    # ------------------------------------------------------------------
    # Config delegation (backward-compatible surface)
    # ------------------------------------------------------------------

    def save_config(self, url: str, anon_key: str) -> None:
        """Persists Supabase credentials. Delegates to AuthConfig."""
        self._config.save(url, anon_key)

    # ------------------------------------------------------------------
    # Sign-out
    # ------------------------------------------------------------------

    def sign_out(self) -> None:
        """
        Clears local authentication session immediately, notifies cloud in the
        background if connected, and emits `auth_state_changed(None)`.
        """
        logout_endpoint: Optional[str] = None
        logout_headers: Optional[dict[str, str]] = None
        if (
            self.is_cloud_configured and
            self._store.current_session and
            self._store.current_session.access_token and
            self._store.current_session.access_token != "mock_local_token"
        ):
            try:
                logout_endpoint = self._config.auth_endpoint("/auth/v1/logout")
                logout_headers = self._config.build_headers(
                    auth_token=self._store.current_session.access_token
                )
            except Exception:
                logout_endpoint = None
                logout_headers = None

        self._store.current_session = None
        self._store.save()
        self.auth_state_changed.emit(None)

        if logout_endpoint is not None and logout_headers is not None:
            def _send_logout(
                endpoint: str = logout_endpoint,
                headers: dict[str, str] = logout_headers,
            ) -> None:
                try:
                    logout_req = urllib.request.Request(
                        endpoint,
                        data=b"{}",
                        headers=headers,
                        method="POST",
                    )
                    with urllib.request.urlopen(logout_req, timeout=3) as _:
                        pass
                except Exception:
                    pass

            threading.Thread(
                target=_send_logout,
                name="pytoningans-cloud-logout",
                daemon=True,
            ).start()

    # ------------------------------------------------------------------
    # Session delegation (backward-compatible surface)
    # ------------------------------------------------------------------
    
    def _handle_session_expired(self, reason: str) -> None:
        self.auth_state_changed.emit(None)
        self.session_expired.emit(reason)

    def _create_cloud_session(
        self,
        access_token: str,
        refresh_token: str,
        user: UserProfile,
        expires_in: int = 3600,
        *,
        remember_me: bool = False,
    ) -> AuthSession:
        """
        Creates and persists a cloud AuthSession with inactivity & hard-cap deadlines.
        """
        now: float = time.time()
        max_ttl: int = (
            REMEMBER_ME_MAX_SESSION_SECONDS if remember_me else DEFAULT_MAX_SESSION_SECONDS
        )
        session = AuthSession(
            access_token=access_token,
            refresh_token=refresh_token,
            user=user,
            expires_at=now + int(expires_in),
            signed_in_at=now,
            last_active_at=now,
            session_expires_at=now + max_ttl,
            remember_me=bool(remember_me),
        )
        self._store.last_expiry_reason = None
        self._store.current_session = session
        self._store.save()
        self.auth_state_changed.emit(user)
        return session

    def check_session_validity(self) -> bool:
        """Evaluates local expiry policy immediately, expiring stale sessions cleanly."""
        is_expired, reason = self._store.check_session_expiry()
        if is_expired:
            self._store._expire_session(
                reason or "Your session has expired. Please sign in again."
            )
            return False
        return self.is_authenticated

    def get_session_expiry_summary(self) -> Optional[str]:
        """Returns a concise human-readable remaining lifetime string for cloud sessions."""
        session: Optional[AuthSession] = self._store.current_session
        if session is None or is_local_session(session):
            return None
        now: float = time.time()
        if session.remember_me:
            remaining: float = max(0.0, session.session_expires_at - now)
            label = "Keep signed in"
        else:
            hard_rem: float = (
                session.session_expires_at - now
                if session.session_expires_at > 0 else
                float(INACTIVITY_TIMEOUT_SECONDS)
            )
            inact_rem: float = (
                (session.last_active_at + INACTIVITY_TIMEOUT_SECONDS) - now
                if session.last_active_at > 0 else
                float(INACTIVITY_TIMEOUT_SECONDS)
            )
            remaining = max(0.0, min(hard_rem, inact_rem))
            label = "Expires on inactivity"
        days: int = int(remaining // 86400)
        hours: int = int((remaining % 86400) // 3600)
        if days > 0:
            return f"{label}: {days}d {hours}h remaining"
        return f"{label}: {max(1, hours)}h remaining"

    def _on_refresh(self) -> None:
        self.refresh_session()

    def refresh_session(self) -> bool:
        """Refreshes the current access token. Delegates to AuthSessionStore."""
        return self._store.refresh()

    def ensure_valid_session(self) -> bool:
        """
        Ensures the session token is valid
        (checks expiry, records activity, refreshes JWT).
        """
        return self._store.ensure_valid()
