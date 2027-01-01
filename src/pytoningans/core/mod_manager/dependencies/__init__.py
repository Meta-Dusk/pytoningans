"""
PyToNingans Dependency Parser, Evaluator & Fixed-Point Resolver
===============================================================
Pure-Python PEP 440-style dependency parsing and runtime resolution for mods
and modpacks. Intentionally avoids importing `discovery` or `modpack` so it
never triggers circular imports or executes untrusted `pack.py` scripts.
"""
from __future__ import annotations

from . import cache, resolver
from .cache import (
    clear_startup_catalog_cache,
    invalidate_dependency_cache,
    reset_startup_catalog_memory_cache,
)
from .evaluator import evaluate_dependencies
from .models import (
    DEFAULT_IGNORED_MOD_FOLDERS,
    DependencyCheckItem,
    DependencyReport,
    DependencyResolutionSnapshot,
    DependencySpec,
    DependencyStatus,
    InstalledModVersion,
    VersionConstraint,
    parse_version_tuple,
)
from .parser import normalize_dependency_list, parse_dependency_spec
from .resolver import resolve_dependency_states

__all__ = [
    "DEFAULT_IGNORED_MOD_FOLDERS",
    "DependencyStatus",
    "VersionConstraint",
    "DependencySpec",
    "InstalledModVersion",
    "DependencyCheckItem",
    "DependencyReport",
    "DependencyResolutionSnapshot",
    "parse_version_tuple",
    "normalize_dependency_list",
    "parse_dependency_spec",
    "evaluate_dependencies",
    "invalidate_dependency_cache",
    "clear_startup_catalog_cache",
    "reset_startup_catalog_memory_cache",
    "resolve_dependency_states",
    "cache",
    "resolver",
]
