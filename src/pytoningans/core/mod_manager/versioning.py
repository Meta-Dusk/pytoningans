from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..config_schema import CURRENT_CONFIG_VERSION
from ...utils.paths import get_app_version


@dataclass(frozen=True, slots=True, kw_only=True)
class ModCompatibility:
    """
    Lightweight DTO describing a mod/pack's version compatibility with the running app.
    """

    is_outdated: bool
    reason: str


def parse_semver(version_str: Optional[str]) -> Optional[tuple[int, ...]]:
    """
    Parses a dotted numeric version string (e.g. '0.9.0' or 'v1.2.3') into a tuple of ints.
    """
    if not version_str:
        return None
    cleaned: str = version_str.strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:].strip()
    if not cleaned:
        return None
    parts: list[int] = []
    for seg in cleaned.split("."):
        seg = seg.strip()
        if not seg.isdigit():
            return None
        parts.append(int(seg))
    return tuple(parts) if parts else None


def get_mod_compatibility(
    app_version: Optional[str],
    config_version: Optional[int] = None,
    *,
    current_app_version: Optional[str] = None,
) -> ModCompatibility:
    """
    Checks whether a mod or modpack built for `app_version` (and optional `config_version`)
    is outdated relative to the running app.
    """
    cur_app: str = (current_app_version or get_app_version()).strip()
    mod_app: str = (app_version or "").strip()
    if mod_app.startswith(("v", "V")):
        mod_app = mod_app[1:].strip()

    if not mod_app:
        if config_version is not None and config_version < CURRENT_CONFIG_VERSION:
            return ModCompatibility(
                is_outdated=True,
                reason=(
                    f"No target app version recorded (config schema v{config_version}, "
                    f"current app is v{cur_app} / schema v{CURRENT_CONFIG_VERSION})."
                ),
            )
        return ModCompatibility(
            is_outdated=True,
            reason=f"No target app version recorded (current app is v{cur_app}).",
        )

    parsed_mod: Optional[tuple[int, ...]] = parse_semver(mod_app)
    parsed_cur: Optional[tuple[int, ...]] = parse_semver(cur_app)
    if parsed_mod is not None and parsed_cur is not None and parsed_mod < parsed_cur:
        return ModCompatibility(
            is_outdated=True,
            reason=f"Built for PyToNingans v{mod_app} (current app is v{cur_app}).",
        )

    if config_version is not None and config_version < CURRENT_CONFIG_VERSION:
        return ModCompatibility(
            is_outdated=True,
            reason=(
                f"Uses older config schema v{config_version} "
                f"(current is v{CURRENT_CONFIG_VERSION})."
            ),
        )

    return ModCompatibility(
        is_outdated=False,
        reason=f"Built for PyToNingans v{mod_app}.",
    )
