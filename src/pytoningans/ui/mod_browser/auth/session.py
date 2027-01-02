"""
PyToNingans Mod Browser - Auth Session Persistence and Refresh
==============================================================
Handles loading, saving, and refreshing Supabase auth sessions using OS Keychains
for token storage and disk storage for non-sensitive metadata.
"""
from __future__ import annotations

import json, threading, time, keyring, logging
import urllib.request
import urllib.error

from keyring.errors import PasswordDeleteError
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

from pytoningans.utils import get_settings_path
from pytoningans.core.settings import SettingsManager
from .models import (
    AuthSession,
    INACTIVITY_TIMEOUT_SECONDS,
    UserProfile,
    is_known_developer,
)

if TYPE_CHECKING:
    from .config import AuthConfig


logger: logging.Logger = logging.getLogger(__name__)

KEYRING_SERVICE_NAME = "PyToNingans"
KEYRING_ACCOUNT_NAME = "supabase_tokens"


@dataclass(frozen=True, slots=True, kw_only=True)
class _ResolvedProviders:
    providers: list[str]
    primary: str
    github_username: Optional[str] = None
    google_email: Optional[str] = None


def is_local_session(session: Optional[AuthSession]) -> bool:
    """Returns True if the session represents a local/offline mock creator account."""
    if session is None:
        return False
    return (
        session.user.id.startswith("local_") or
        session.access_token in ("mock_local_token", "mock_google_token") or
        session.refresh_token.startswith("mock_")
    )


class AuthSessionStore:
    """
    Manages session persistence, expiration policy, and Supabase token refresh.
    Tokens are stored securely in the native OS Keychain (macOS / Windows),
    while non-sensitive user profile and session-timing metadata live on disk.
    """

    def __init__(
        self,
        config: AuthConfig,
        on_expired: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._config = config
        self._on_expired: Optional[Callable[[str], None]] = on_expired
        self._session_path: Path = get_settings_path().parent / "auth_session.json"
        self.current_session: Optional[AuthSession] = None
        self.is_offline: bool = False
        self.last_expiry_reason: Optional[str] = None
        self._last_touch_save_at: float = 0.0
        self._refresh_lock: threading.RLock = threading.RLock()
        self._refresh_token_loaded: bool = False

    def _ensure_refresh_token_loaded(self) -> str:
        """Lazily reads the refresh token from OS Keychain on first cloud access."""
        session: Optional[AuthSession] = self.current_session
        if session is None or is_local_session(session):
            return ""
        if not self._refresh_token_loaded:
            try:
                stored: str = (
                    keyring.get_password(
                        KEYRING_SERVICE_NAME, KEYRING_ACCOUNT_NAME
                    ) or ""
                )
            except Exception as e:
                logger.warning(f"Failed to read refresh token from OS Keychain: {e}")
                stored = ""
            session.refresh_token = stored
            self._refresh_token_loaded = True
        return session.refresh_token

    # ------------------------------------------------------------------
    # Expiration policy helpers
    # ------------------------------------------------------------------

    def check_session_expiry(
        self, now: Optional[float] = None
    ) -> tuple[bool, Optional[str]]:
        """
        Evaluates whether the current cloud session has exceeded its inactivity
        timeout (7 days) or hard maximum lifetime (14 days default / 30 days remember_me).
        Offline local sessions never expire.
        """
        session: Optional[AuthSession] = self.current_session
        if session is None or is_local_session(session):
            return False, None

        ts: float = time.time() if now is None else now
        if session.session_expires_at > 0 and ts >= session.session_expires_at:
            return True, "Your session has expired. Please sign in again."

        if (
            not session.remember_me and
            session.last_active_at > 0 and
            (ts - session.last_active_at) >= INACTIVITY_TIMEOUT_SECONDS
        ):
            return (
                True,
                "Your session expired after 7 days of inactivity. Please sign in again.",
            )

        return False, None

    def _expire_session(self, reason: str) -> None:
        """Clears an expired/revoked session from memory, disk, and OS Keychain."""
        logger.info("Auth session expired: %s", reason)
        self.last_expiry_reason = reason
        self.current_session = None
        self.save()
        if self._on_expired is not None:
            try:
                self._on_expired(reason)
            except Exception as e:
                logger.error("Error in session expiry callback: %s", e)

    def _save_metadata_only(self) -> None:
        """Writes non-sensitive session metadata without touching the OS Keychain."""
        if self.current_session is None:
            return
        try:
            self._session_path.parent.mkdir(parents=True, exist_ok=True)
            metadata_payload: dict[str, Any] = {
                "expires_at": self.current_session.expires_at,
                "signed_in_at": self.current_session.signed_in_at,
                "last_active_at": self.current_session.last_active_at,
                "session_expires_at": self.current_session.session_expires_at,
                "remember_me": self.current_session.remember_me,
                "user": asdict(self.current_session.user),
            }
            self._session_path.write_text(
                json.dumps(metadata_payload, indent=2), encoding="utf-8"
            )
        except Exception as e:
            err_msg: str = f"Failed to update auth session metadata: {e}"
            logger.error(err_msg)
            print(err_msg)

    def touch_activity(
        self, *, persist: bool = True, now: Optional[float] = None
    ) -> None:
        """Updates last_active_at for the active session, throttling disk writes to 5 min."""
        if self.current_session is None or is_local_session(self.current_session):
            return
        ts: float = time.time() if now is None else now
        self.current_session.last_active_at = ts
        if persist and (ts - self._last_touch_save_at) >= 300.0:
            self._last_touch_save_at = ts
            self._save_metadata_only()

    # ------------------------------------------------------------------
    # Session persistence
    # ------------------------------------------------------------------

    def load(self, on_refresh: Optional[Callable[[], None]] = None) -> None:
        """
        Restores user profile metadata from disk and the refresh token from OS Keychain.
        Enforces expiration policy BEFORE allowing any token refresh. Does not eagerly
        refresh tokens on startup — tokens are refreshed lazily on authenticated requests.
        """
        if not self._session_path.exists():
            return

        try:
            data: dict[str, Any] = json.loads(
                self._session_path.read_text(encoding="utf-8")
            )
            user: UserProfile = self._build_user_from_session_data(data.get("user", {}))

            now: float = time.time()
            raw_signed_in = data.get("signed_in_at")
            migrated_legacy: bool = raw_signed_in is None
            signed_in_at: float = (
                float(raw_signed_in) if raw_signed_in is not None else now
            )
            last_active_at: float = float(data.get("last_active_at", signed_in_at))
            remember_me: bool = bool(data.get("remember_me", False))
            session_expires_at: float = float(
                data.get("session_expires_at", signed_in_at + INACTIVITY_TIMEOUT_SECONDS)
            )

            self.current_session = AuthSession(
                access_token="",  #? Populated lazily on demand when within valid window
                refresh_token="",  #? Loaded lazily from OS Keychain on first cloud call
                user=user,
                expires_at=float(data.get("expires_at", 0.0)),
                signed_in_at=signed_in_at,
                last_active_at=last_active_at,
                session_expires_at=session_expires_at,
                remember_me=remember_me,
            )
            self._refresh_token_loaded = is_local_session(self.current_session)

            is_expired, reason = self.check_session_expiry(now=now)
            if is_expired:
                self._expire_session(
                    reason or "Your session has expired. Please sign in again."
                )
                return

            if migrated_legacy and not is_local_session(self.current_session):
                self._save_metadata_only()

            if on_refresh is not None and (
                self.current_session.refresh_token and
                not is_local_session(self.current_session) and
                self.current_session.access_token and
                now >= self.current_session.expires_at - 60
            ):
                threading.Thread(target=on_refresh, daemon=True).start()
        except Exception as e:
            err_msg: str = f"Failed to load local auth session: {e}"
            logger.error(err_msg)
            print(err_msg)
            self.current_session = None

    def save(self) -> None:
        """
        Persists the short refresh token to the OS Keychain and user metadata to disk.
        """
        if self.current_session is None:
            self._refresh_token_loaded = True
            if self._session_path.exists():
                try:
                    self._session_path.unlink()
                except Exception:
                    pass
            try:
                keyring.delete_password(KEYRING_SERVICE_NAME, KEYRING_ACCOUNT_NAME)
            except (PasswordDeleteError, Exception):
                pass
            return

        try:
            # Store ONLY the short refresh token in OS Keychain
            # ?(bypasses Windows 512-byte limit)
            if self.current_session.refresh_token:
                keyring.set_password(
                    KEYRING_SERVICE_NAME,
                    KEYRING_ACCOUNT_NAME,
                    self.current_session.refresh_token,
                )
                self._refresh_token_loaded = True

            self._save_metadata_only()
            self._last_touch_save_at = time.time()
        except Exception as e:
            err_msg: str = f"Failed to save auth session: {e}"
            logger.error(err_msg)
            print(err_msg)

    # ------------------------------------------------------------------
    # Token refresh & verification
    # ------------------------------------------------------------------

    def refresh(self) -> bool:
        """
        Refreshes the access token using the current refresh token against Supabase Auth.
        Enforces local session expiration policy and preserves the original hard deadline.
        """
        with self._refresh_lock:
            if (
                self.current_session is None or
                not self._config.is_cloud_configured or
                is_local_session(self.current_session)
            ):
                return False

            refresh_token: str = self._ensure_refresh_token_loaded()
            if not refresh_token:
                return False

            is_expired, reason = self.check_session_expiry()
            if is_expired:
                self._expire_session(reason or "Your session has expired. Please sign in again.")
                return False

            endpoint: str = self._config.auth_endpoint("/auth/v1/token?grant_type=refresh_token")
            payload: bytes = json.dumps({"refresh_token": refresh_token}).encode("utf-8")
            req = urllib.request.Request(
                endpoint, data=payload, headers=self._config.build_headers(), method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
                    new_access_token: str = data.get("access_token", "")
                    if new_access_token:
                        now: float = time.time()
                        self.current_session.access_token = new_access_token
                        self.current_session.refresh_token = data.get(
                            "refresh_token", self.current_session.refresh_token
                        )
                        self.current_session.expires_at = now + int(data.get("expires_in", 3600))
                        self.current_session.last_active_at = now
                        #? signed_in_at, session_expires_at, and remember_me stay intact
                        self.save()
                        return True
            except urllib.error.HTTPError as err:
                # 400 / 401: Refresh token invalid or revoked -> perform full logout + notify UI
                if err.code in (400, 401):
                    self._expire_session(
                        "Your session expired or was revoked on the server. Please sign in again."
                    )
                else:
                    self.is_offline = True
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                # Network connection error -> retain session for offline mode
                err_msg: str = f"Network unavailable during token refresh ({err}). Operating offline."
                logger.info(err_msg)
                print(err_msg)
                self.is_offline = True
            except Exception as e:
                err_msg: str = f"Unexpected error during refresh: {e}"
                logger.error(err_msg)
                print(err_msg)
                self.is_offline = True

            return False

    def verify_with_server(self) -> bool:
        """
        Verifies the active access token against Supabase `/auth/v1/user` so server-side
        revocations are caught immediately. Network errors keep the session alive offline.
        """
        session: Optional[AuthSession] = self.current_session
        if (
            session is None or
            is_local_session(session) or
            not self._config.is_cloud_configured or
            not session.access_token
        ):
            return session is not None

        endpoint: str = self._config.auth_endpoint("/auth/v1/user")
        headers: dict[str, str] = self._config.build_headers(auth_token=session.access_token)
        req = urllib.request.Request(endpoint, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=6):
                return True
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                self._expire_session(
                    "Your session expired or was revoked on the server. Please sign in again."
                )
                return False
            self.is_offline = True
        except (urllib.error.URLError, TimeoutError, OSError):
            self.is_offline = True
        return True

    def ensure_valid(self) -> bool:
        """
        Checks session expiry first, records activity, and refreshes the JWT
        only if it is missing or expires within 60 seconds.
        """
        with self._refresh_lock:
            if (
                self.current_session is None or
                is_local_session(self.current_session) or
                not self._config.is_cloud_configured
            ):
                return True

            is_expired, reason = self.check_session_expiry()
            if is_expired:
                self._expire_session(
                    reason or "Your session has expired. Please sign in again."
                )
                return False

            self.touch_activity()
            if (
                not self.current_session.access_token or
                time.time() >= self.current_session.expires_at - 60
            ):
                return self.refresh()
            return True

    # ------------------------------------------------------------------
    # Session data deserialization
    # ------------------------------------------------------------------

    def _build_user_from_session_data(self, user_data: dict[str, Any]) -> UserProfile:
        """
        Deserializes raw session JSON into a UserProfile.
        Applies backward-compatibility provider deduction and badge assignment.
        """
        user_email: str = user_data.get("email", "creator@pytoningans.local")
        user_name: str = user_data.get("username", "Modder")
        user_gh = user_data.get("github_username")
        user_goog = user_data.get("google_email")
        user_prov = user_data.get("primary_provider", "email")
        user_provs: list[str] = list(user_data.get("providers", []))
        resolved_provs = self._resolve_providers(
            user_data, user_provs, user_prov, user_gh, user_goog, user_name
        )
        user_provs = resolved_provs.providers
        user_prov = resolved_provs.primary
        user_gh = resolved_provs.github_username
        user_goog = resolved_provs.google_email
        user_cust = self._resolve_custom_avatar(user_data)
        is_dev, badges = self._resolve_developer_and_badges(user_data, user_name, user_gh, user_provs)

        return UserProfile(
            id=user_data.get("id", "local_user"),
            email=user_email,
            username=user_name,
            created_at=user_data.get("created_at", ""),
            avatar_url=user_data.get("avatar_url"),
            custom_avatar_path=user_cust,
            bio=user_data.get("bio", ""),
            primary_provider=user_prov,
            providers=user_provs,
            github_username=user_gh,
            google_email=user_goog,
            email_verified=user_data.get("email_verified", False),
            is_developer=is_dev,
            badges=badges,
        )

    @staticmethod
    def _resolve_providers(
        user_data: dict[str, Any],
        user_provs: list[str],
        user_prov: str,
        user_gh: Optional[str],
        user_goog: Optional[str],
        user_name: str,
    ) -> _ResolvedProviders:
        """
        Applies backward-compatible provider list deduction and fills in
        github_username / google_email from context where missing.
        """
        if not user_provs and user_prov:
            user_provs = [user_prov]

        avatar_url_str: str = str(user_data.get("avatar_url", "")).lower()

        if (
            avatar_url_str and
            "github" in avatar_url_str or
            user_gh is not None or
            user_prov == "github" or
            "github" in user_provs
        ):
            if "github" not in user_provs:
                user_provs.append("github")
            user_prov = "github"
            if not user_gh and "github" in user_provs:
                user_gh = user_name

        if "google" in avatar_url_str or user_prov == "google":
            if "google" not in user_provs:
                user_provs.append("google")
        if "google" not in user_provs and user_prov != "google":
            user_goog = None

        return _ResolvedProviders(
            providers=user_provs,
            primary=user_prov,
            github_username=user_gh,
            google_email=user_goog,
        )

    @staticmethod
    def _resolve_custom_avatar(user_data: dict[str, Any]) -> Optional[str]:
        """Returns a valid existing custom avatar path from session data or settings fallback."""
        user_avatar: str = str(user_data.get("custom_avatar_path") or "").strip()
        if user_avatar and Path(user_avatar).is_file():
            return user_avatar
        try:
            settings_avatar: str = (
                SettingsManager.get().settings.creator_avatar_path.strip()
            )
            if settings_avatar and Path(settings_avatar).is_file():
                return settings_avatar
        except Exception:
            pass
        return None

    @staticmethod
    def _resolve_developer_and_badges(
        user_data: dict[str, Any],
        username: str,
        github_username: Optional[str],
        providers: list[str],
    ) -> tuple[bool, list[str]]:
        """Resolves developer status and assembles the badge list for the user."""
        is_dev: Optional[bool] = user_data.get("is_developer")
        if is_dev is None:
            is_dev = is_known_developer(
                user_id=str(user_data.get("id", "")),
                username=username,
                github_username=github_username,
            )

        badges: list[str] = list(user_data.get("badges", []))
        if is_dev and "Developer" not in badges:
            badges.insert(0, "Developer")
        if (
            ("github" in providers or "google" in providers)
            and "Verified Creator" not in badges
            and not str(user_data.get("id", "")).startswith("local_")
        ):
            badges.append("Verified Creator")
        if str(user_data.get("id", "")).startswith("local_") and "Offline Creator" not in badges:
            badges.append("Offline Creator")

        return bool(is_dev), badges
