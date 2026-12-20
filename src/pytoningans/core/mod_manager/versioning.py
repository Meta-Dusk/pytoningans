from __future__ import annotations

from collections.abc import Sequence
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


@dataclass(frozen=True, slots=True, kw_only=True)
class PackCompatibility:
    """Lightweight DTO describing a modpack's derived target version and compatibility."""

    effective_app_version: str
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


def get_pack_compatibility(
    pack_app_version: Optional[str],
    child_versions: Sequence[tuple[Optional[str], Optional[int]]],
    *,
    current_app_version: Optional[str] = None,
) -> PackCompatibility:
    """
    Derives a modpack's effective target app version and compatibility from its sub-mods.
    If the pack has sub-mods and all of them are up to date, the pack is treated as
    up to date even if `pack.json` lacks an `app_version` field.
    """
    cur_app: str = (current_app_version or get_app_version()).strip()
    if not child_versions:
        compat = get_mod_compatibility(pack_app_version, current_app_version=cur_app)
        return PackCompatibility(
            effective_app_version=(pack_app_version or "").strip(),
            is_outdated=compat.is_outdated,
            reason=compat.reason,
        )

    outdated_count: int = 0
    lowest_parsed: Optional[tuple[int, ...]] = None
    lowest_ver: str = ""
    for c_app, c_cfg in child_versions:
        c_compat = get_mod_compatibility(c_app, c_cfg, current_app_version=cur_app)
        if c_compat.is_outdated:
            outdated_count += 1
        cleaned: str = (c_app or "").strip()
        if cleaned.startswith(("v", "V")):
            cleaned = cleaned[1:].strip()
        parsed: Optional[tuple[int, ...]] = parse_semver(cleaned)
        if parsed is not None and (lowest_parsed is None or parsed < lowest_parsed):
            lowest_parsed = parsed
            lowest_ver = cleaned

    if outdated_count == 0:
        eff_ver: str = lowest_ver or cur_app
        return PackCompatibility(
            effective_app_version=eff_ver,
            is_outdated=False,
            reason=f"All {len(child_versions)} sub-mod(s) are up to date (v{eff_ver}).",
        )

    return PackCompatibility(
        effective_app_version=lowest_ver,
        is_outdated=True,
        reason=(
            f"{outdated_count} of {len(child_versions)} sub-mod(s) need updating "
            f"for PyToNingans v{cur_app}."
        ),
    )
