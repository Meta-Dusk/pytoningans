"""Evaluation of parsed dependency specs against installed mod snapshots."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Optional

from .models import (
    DependencyCheckItem,
    DependencyReport,
    DependencySpec,
    DependencyStatus,
    InstalledModVersion,
)
from .parser import normalize_dependency_list, parse_dependency_spec


def _evaluate_single_spec(
    spec: DependencySpec,
    installed: Mapping[str, InstalledModVersion],
    *,
    check_enabled: bool,
) -> DependencyCheckItem:
    if not spec.is_valid:
        return DependencyCheckItem(
            spec=spec,
            status=DependencyStatus.INVALID,
            reason=spec.error or f"Invalid dependency '{spec.raw}'.",
        )

    entry: Optional[InstalledModVersion] = installed.get(spec.mod_id)
    if entry is None:
        return DependencyCheckItem(
            spec=spec,
            status=DependencyStatus.MISSING,
            reason=f"Missing '{spec.formatted}'.",
        )

    if not spec.matches_version(entry.version):
        return DependencyCheckItem(
            spec=spec,
            status=DependencyStatus.VERSION_MISMATCH,
            installed_version=entry.version,
            reason=f"Requires '{spec.formatted}', found v{entry.version}.",
        )

    if check_enabled and not entry.is_enabled:
        return DependencyCheckItem(
            spec=spec,
            status=DependencyStatus.DISABLED,
            installed_version=entry.version,
            reason=f"'{spec.mod_id}' (v{entry.version}) is disabled.",
        )

    return DependencyCheckItem(
        spec=spec,
        status=DependencyStatus.SATISFIED,
        installed_version=entry.version,
        reason=f"Installed v{entry.version}.",
    )


def evaluate_dependencies(
    required_specs: Sequence[str],
    optional_specs: Sequence[str],
    installed: Mapping[str, InstalledModVersion],
    *,
    check_enabled: bool = True,
) -> DependencyReport:
    """Evaluates required and optional dependency lists against `installed`."""
    req_items: list[DependencyCheckItem] = [
        _evaluate_single_spec(
            parse_dependency_spec(raw, is_optional=False),
            installed,
            check_enabled=check_enabled,
        )
        for raw in normalize_dependency_list(list(required_specs))
    ]
    opt_items: list[DependencyCheckItem] = [
        _evaluate_single_spec(
            parse_dependency_spec(raw, is_optional=True),
            installed,
            check_enabled=check_enabled,
        )
        for raw in normalize_dependency_list(list(optional_specs))
    ]
    return DependencyReport(
        required=tuple(req_items),
        optional=tuple(opt_items),
    )
