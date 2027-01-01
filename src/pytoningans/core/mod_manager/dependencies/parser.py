"""PEP 440-style dependency specifier normalization and parsing."""
from __future__ import annotations

import re
from typing import Any, Optional

from .models import DependencySpec, VersionConstraint, parse_version_tuple

_SPEC_RE = re.compile(
    r"^\s*([A-Za-z0-9_.:/-]+?)(?:\s*((?:==|!=|>=|<=|~=|==|>|<).+))?\s*$"
)
_CONSTRAINT_RE = re.compile(
    r"^\s*(==|!=|>=|<=|~=|==|>|<)\s*(v?V?\d+(?:\.\d+)*(?:\.\*)?(?:[-+][A-Za-z0-9._-]+)?)\s*$"
)


def normalize_dependency_list(raw: Any) -> list[str]:
    """Cleans and deduplicates a dependency list while preserving order."""
    if not isinstance(raw, (list, tuple)):
        return []
    seen: set[str] = set()
    result: list[str] = []
    for entry in raw:
        if not isinstance(entry, str):
            continue
        cleaned: str = entry.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result


def parse_dependency_spec(
    raw: str, *, is_optional: bool = False
) -> DependencySpec:
    """
    Parses a PEP 440-style dependency specifier such as:
    - 'basketball_stuff'
    - 'basketball_stuff>=1.0.0'
    - 'my_pack:entities/hero>=1.2.0, <2.0.0'
    - 'festivities~=1.0'
    - 'core_lib==1.2.*'
    """
    cleaned: str = (raw or "").strip()
    if not cleaned:
        return DependencySpec(
            raw=cleaned,
            mod_id="",
            is_optional=is_optional,
            error="Dependency specifier cannot be empty.",
        )

    match: Optional[re.Match[str]] = _SPEC_RE.match(cleaned)
    if match is None:
        return DependencySpec(
            raw=cleaned,
            mod_id="",
            is_optional=is_optional,
            error=f"Invalid dependency syntax: '{cleaned}'.",
        )

    mod_id: str = match.group(1).strip()
    if mod_id.endswith((".", "/", ":")):
        return DependencySpec(
            raw=cleaned,
            mod_id=mod_id,
            is_optional=is_optional,
            error=f"Invalid mod ID '{mod_id}'.",
        )

    constraints_raw: Optional[str] = match.group(2)
    if not constraints_raw:
        return DependencySpec(
            raw=cleaned,
            mod_id=mod_id,
            is_optional=is_optional,
        )

    parsed_constraints: list[VersionConstraint] = []
    for segment in constraints_raw.split(","):
        seg_clean: str = segment.strip()
        if not seg_clean:
            return DependencySpec(
                raw=cleaned,
                mod_id=mod_id,
                is_optional=is_optional,
                error=f"Empty version constraint in '{cleaned}'.",
            )
        c_match: Optional[re.Match[str]] = _CONSTRAINT_RE.match(seg_clean)
        if c_match is None:
            return DependencySpec(
                raw=cleaned,
                mod_id=mod_id,
                is_optional=is_optional,
                error=f"Invalid version constraint '{seg_clean}' in '{cleaned}'.",
            )
        op: str = c_match.group(1)
        ver_str: str = c_match.group(2).strip()
        if ver_str.startswith(("v", "V")):
            ver_str = ver_str[1:].strip()

        is_wildcard: bool = ver_str.endswith(".*")
        if is_wildcard:
            if op not in ("==", "!="):
                return DependencySpec(
                    raw=cleaned,
                    mod_id=mod_id,
                    is_optional=is_optional,
                    error=(
                        "Wildcard '.*' only supported with '==' or '!=' in "
                        f"'{seg_clean}'."
                    ),
                )
            base_ver: str = ver_str[:-2]
        else:
            base_ver = ver_str

        ver_tuple: Optional[tuple[int, ...]] = parse_version_tuple(base_ver)
        if ver_tuple is None:
            return DependencySpec(
                raw=cleaned,
                mod_id=mod_id,
                is_optional=is_optional,
                error=f"Invalid version '{ver_str}' in '{cleaned}'.",
            )
        parsed_constraints.append(
            VersionConstraint(
                op=op,
                version=base_ver,
                parsed=ver_tuple,
                is_wildcard=is_wildcard,
            )
        )

    return DependencySpec(
        raw=cleaned,
        mod_id=mod_id,
        constraints=tuple(parsed_constraints),
        is_optional=is_optional,
    )
