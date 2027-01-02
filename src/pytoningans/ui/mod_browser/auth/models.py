"""
PyToNingans Mod Browser - Auth Data Models
==========================================
Pure data containers for user identity and session state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pytoningans.core.roles import is_developer_account


def is_known_developer(
    user_id: str = "",
    username: str = "",
    github_username: Optional[str] = None,
    app_metadata: Optional[dict[str, Any]] = None,
    user_metadata: Optional[dict[str, Any]] = None,
) -> bool:
    """
    Returns True if the user account is recognized as an official PyToNingans core developer.
    Evaluates:
    1. Supabase Auth app_metadata (e.g. role == 'developer')
    2. Supabase Auth user_metadata
    3. The public.creator_roles database table (cached locally by user_id UUID)
    """
    return is_developer_account(
        user_id=user_id,
        handle=username or (github_username or ""),
        app_metadata=app_metadata,
        user_metadata=user_metadata,
    )


@dataclass(slots=True, kw_only=True)
class UserProfile:
    """Represents a signed-in community creator account."""
    id: str
    email: str
    username: str
    created_at: str = ""
    avatar_url: Optional[str] = None
    custom_avatar_path: Optional[str] = None
    bio: str = ""
    primary_provider: str = "email"
    providers: list[str] = field(default_factory=list)
    github_username: Optional[str] = None
    google_email: Optional[str] = None
    email_verified: bool = False
    is_developer: bool = False
    badges: list[str] = field(default_factory=list)

    @property
    def effective_avatar_source(self) -> Optional[str]:
        """Returns an existing custom avatar path, else provider URL, else GitHub avatar."""
        custom: str = (self.custom_avatar_path or "").strip()
        if custom and Path(custom).is_file():
            return custom
        url: str = (self.avatar_url or "").strip()
        if url:
            return url
        if self.github_username:
            return f"https://github.com/{self.github_username}.png?size=64"
        return None

    @property
    def display_provider(self) -> str:
        """Returns human-readable primary provider label."""
        provider: str = self.primary_provider.lower()
        if provider == "github":
            return "GitHub"
        elif provider == "google":
            return "Google"
        elif provider == "email":
            return "Email / Password"
        elif provider == "local":
            return "Offline Local"
        return provider.capitalize()


# Session lifetime policy (seconds)
INACTIVITY_TIMEOUT_SECONDS: int = 7 * 86400        # 7 days without activity
DEFAULT_MAX_SESSION_SECONDS: int = 14 * 86400      # 14-day hard cap (default)
REMEMBER_ME_MAX_SESSION_SECONDS: int = 30 * 86400  # 30-day hard cap ("Keep me signed in")


@dataclass(slots=True, kw_only=True)
class AuthSession:
    """Represents persistent session tokens and user state."""
    access_token: str
    refresh_token: str
    user: UserProfile
    expires_at: float = 0.0
    signed_in_at: float = 0.0
    last_active_at: float = 0.0
    session_expires_at: float = 0.0
    remember_me: bool = False
