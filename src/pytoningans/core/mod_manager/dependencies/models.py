"""Data models, enums, and version-tuple helpers for mod dependencies."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import Optional

DEFAULT_IGNORED_MOD_FOLDERS: frozenset[str] = frozenset({"api", "__pycache__"})
_SCRIPT_HELPER_FOLDERS: frozenset[str] = frozenset(
    {"scripts", "helpers", "utils", "lib", "src"}
)


@unique
class DependencyStatus(StrEnum):
    """Evaluation status of a single required or optional dependency."""

    SATISFIED = "satisfied"
    MISSING = "missing"
    VERSION_MISMATCH = "version_mismatch"
    DISABLED = "disabled"
    INVALID = "invalid"


def parse_version_tuple(raw: Optional[str]) -> Optional[tuple[int, ...]]:
    """
    Parses a version string (e.g. '1.2.3', 'v0.12.0-beta') into an integer tuple.
    Strips leading 'v'/'V' and any pre-release/build suffix after '-' or '+'.
    """
    if not raw:
        return None
    cleaned: str = str(raw).strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:].strip()
    if not cleaned:
        return None
    # Strip pre-release or local build suffix
    cleaned = re.split(r"[-+]", cleaned, maxsplit=1)[0].strip()
    if not cleaned:
        return None
    parts: list[int] = []
    for seg in cleaned.split("."):
        seg = seg.strip()
        if not seg.isdigit():
            return None
        parts.append(int(seg))
    return tuple(parts) if parts else None


def _pad_versions(
    a: tuple[int, ...], b: tuple[int, ...]
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    target_len: int = max(len(a), len(b))
    pa: tuple[int, ...] = a + (0,) * (target_len - len(a))
    pb: tuple[int, ...] = b + (0,) * (target_len - len(b))
    return pa, pb


@dataclass(frozen=True, slots=True, kw_only=True)
class VersionConstraint:
    """Single PEP 440-style version comparison operator and target version."""

    op: str
    version: str
    parsed: tuple[int, ...]
    is_wildcard: bool = False

    def matches(self, installed_version: str) -> bool:
        """Returns True if `installed_version` satisfies this version constraint."""
        inst_tuple: Optional[tuple[int, ...]] = parse_version_tuple(installed_version)
        if inst_tuple is None or not self.parsed:
            return False

        if self.is_wildcard:
            prefix_len: int = len(self.parsed)
            padded_inst, _ = _pad_versions(inst_tuple, self.parsed)
            matches_prefix: bool = padded_inst[:prefix_len] == self.parsed
            if self.op == "==":
                return matches_prefix
            if self.op == "!=":
                return not matches_prefix
            return False

        lhs, rhs = _pad_versions(inst_tuple, self.parsed)
        match self.op:
            case "==":
                return lhs == rhs
            case "!=":
                return lhs != rhs
            case ">=":
                return lhs >= rhs
            case "<=":
                return lhs <= rhs
            case ">":
                return lhs > rhs
            case "<":
                return lhs < rhs
            case "~=":
                if lhs < rhs:
                    return False
                # PEP 440 compatible release:
                # ~=X.Y     => >=X.Y, <(X+1).0
                # ~=X.Y.Z   => >=X.Y.Z, <X.(Y+1).0
                if len(self.parsed) == 1:
                    upper = (self.parsed[0] + 1,)
                else:
                    upper = self.parsed[:-2] + (self.parsed[-2] + 1,) + (0,)
                u_lhs, u_rhs = _pad_versions(inst_tuple, upper)
                return u_lhs < u_rhs
            case _:
                return False

    @property
    def formatted(self) -> str:
        suffix: str = ".*" if self.is_wildcard else ""
        return f"{self.op}{self.version}{suffix}"


@dataclass(frozen=True, slots=True, kw_only=True)
class DependencySpec:
    """Parsed dependency specifier (`mod_id` with optional version constraints)."""

    raw: str
    mod_id: str
    constraints: tuple[VersionConstraint, ...] = ()
    is_optional: bool = False
    error: str = ""

    @property
    def is_valid(self) -> bool:
        return not self.error and bool(self.mod_id)

    @property
    def formatted(self) -> str:
        if not self.is_valid:
            return self.raw
        if not self.constraints:
            return self.mod_id
        joined: str = ", ".join(c.formatted for c in self.constraints)
        return f"{self.mod_id}{joined}"

    def matches_version(self, installed_version: Optional[str]) -> bool:
        if not self.is_valid:
            return False
        if not self.constraints:
            return installed_version is not None
        if installed_version is None:
            return False
        return all(c.matches(installed_version) for c in self.constraints)


@dataclass(frozen=True, slots=True, kw_only=True)
class InstalledModVersion:
    """Lightweight version and enablement snapshot of an installed mod or modpack."""

    mod_id: str
    version: str
    is_enabled: bool
    is_pack: bool
    display_name: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class DependencyCheckItem:
    """Result of evaluating one dependency specifier against installed mods."""

    spec: DependencySpec
    status: DependencyStatus
    installed_version: Optional[str] = None
    reason: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class DependencyReport:
    """Aggregated evaluation report for a mod or modpack's dependencies."""

    required: tuple[DependencyCheckItem, ...] = ()
    optional: tuple[DependencyCheckItem, ...] = ()

    @property
    def is_satisfied(self) -> bool:
        return all(item.status == DependencyStatus.SATISFIED for item in self.required)

    @property
    def missing_required(self) -> tuple[DependencyCheckItem, ...]:
        return tuple(
            item for item in self.required if item.status != DependencyStatus.SATISFIED
        )

    @property
    def has_any(self) -> bool:
        return bool(self.required or self.optional)

    @property
    def summary_reason(self) -> str:
        missing: tuple[DependencyCheckItem, ...] = self.missing_required
        if not missing:
            return ""
        parts: list[str] = [item.reason for item in missing if item.reason]
        return "; ".join(parts)


@dataclass(frozen=True, slots=True, kw_only=True)
class DependencyResolutionSnapshot:
    """Fixed-point dependency resolution result across a mods directory."""

    installed: dict[str, InstalledModVersion]
    pack_reports: dict[str, DependencyReport]
    mod_reports: dict[str, DependencyReport]
    disabled_packs_by_dep: dict[str, str]
    disabled_mods_by_dep: dict[str, str]


@dataclass(frozen=True, slots=True, kw_only=True)
class _DiskItem:
    """Lightweight on-disk mod/pack dependency metadata record."""

    item_id: str
    version: str
    display_name: str
    is_pack: bool
    parent_pack_id: Optional[str]
    required: tuple[str, ...]
    optional: tuple[str, ...]
