"""
PyToNingans Dependency Parser, Evaluator & Fixed-Point Resolver
===============================================================
Pure-Python PEP 440-style dependency parsing and runtime resolution for mods
and modpacks. Intentionally avoids importing `discovery` or `modpack` so it
never triggers circular imports or executes untrusted `pack.py` scripts.
"""
from __future__ import annotations

import hashlib, json, os, re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum, unique
from pathlib import Path
from typing import Any, Optional

from ...utils.paths import get_startup_catalog_cache_path
from ..settings import SettingsManager

DEFAULT_IGNORED_MOD_FOLDERS: frozenset[str] = frozenset({"api", "__pycache__"})
_SCRIPT_HELPER_FOLDERS: frozenset[str] = frozenset(
    {"scripts", "helpers", "utils", "lib", "src"}
)
_SPEC_RE = re.compile(
    r"^\s*([A-Za-z0-9_.:/-]+?)(?:\s*((?:==|!=|>=|<=|~=|==|>|<).+))?\s*$"
)
_CONSTRAINT_RE = re.compile(
    r"^\s*(==|!=|>=|<=|~=|==|>|<)\s*(v?V?\d+(?:\.\d+)*(?:\.\*)?(?:[-+][A-Za-z0-9._-]+)?)\s*$"
)

type _DepCacheKey = tuple[
    Path, frozenset[str], tuple[str, ...], tuple[str, ...]
]
_DEP_CACHE: dict[_DepCacheKey, DependencyResolutionSnapshot] = {}
_STARTUP_CATALOG_SCHEMA_VERSION: int = 1
_DISK_CATALOG_CACHE: dict[str, Any] = {}
_DISK_CATALOG_LOADED: bool = False

# TODO: Refactor the dependencies script to be more modular or have mixins
def _ensure_startup_catalog_loaded(cache_path: Optional[Path] = None) -> None:
    global _DISK_CATALOG_LOADED, _DISK_CATALOG_CACHE
    if _DISK_CATALOG_LOADED and cache_path is None:
        return
    path: Path = (
        cache_path if cache_path is not None else get_startup_catalog_cache_path()
    )
    if cache_path is None:
        _DISK_CATALOG_LOADED = True
    if not path.is_file():
        if cache_path is None:
            _DISK_CATALOG_CACHE = {}
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(raw, dict)
            and raw.get("version") == _STARTUP_CATALOG_SCHEMA_VERSION
            and isinstance(raw.get("roots"), dict)
        ):
            if cache_path is None:
                _DISK_CATALOG_CACHE = raw["roots"]
            else:
                _DISK_CATALOG_CACHE.update(raw["roots"])
    except Exception:
        if cache_path is None:
            _DISK_CATALOG_CACHE = {}


def _save_startup_catalog_cache(cache_path: Optional[Path] = None) -> None:
    path: Path = (
        cache_path if cache_path is not None else get_startup_catalog_cache_path()
    )
    tmp_path: Path = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "version": _STARTUP_CATALOG_SCHEMA_VERSION,
            "roots": _DISK_CATALOG_CACHE,
        }
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def clear_startup_catalog_cache(cache_path: Optional[Path] = None) -> None:
    """Clears the persistent startup catalog dependency cache from memory and disk."""
    global _DISK_CATALOG_LOADED
    _DISK_CATALOG_CACHE.clear()
    _DISK_CATALOG_LOADED = False
    try:
        path: Path = (
            cache_path if cache_path is not None else get_startup_catalog_cache_path()
        )
        if path.is_file():
            path.unlink(missing_ok=True)
    except OSError:
        pass


def _stat_sig(path: Path) -> str:
    try:
        st = path.stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return "-"


def _compute_mods_dir_fingerprint(
    mods_dir: Path, ignored_folders: frozenset[str]
) -> str:
    """Computes a fast directory fingerprint from mod/pack manifest stats."""
    parts: list[str] = [f"v{_STARTUP_CATALOG_SCHEMA_VERSION}"]
    if not mods_dir.exists():
        return "missing"
    try:
        entries: list[Path] = sorted(mods_dir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return "unreadable"
    for entry in entries:
        if (
            not entry.is_dir() or
            entry.name.startswith(("_", ".")) or
            entry.name.lower() in ignored_folders
        ):
            continue
        pack_json: Path = entry / "pack.json"
        if pack_json.is_file():
            parts.append(f"P:{entry.name}:{_stat_sig(pack_json)}")
            for sub_dir, rel_name in _iter_pack_subdirs(entry):
                parts.append(
                    f"S:{entry.name}/{rel_name}:"
                    f"{_stat_sig(sub_dir / 'config.json')}:"
                    f"{int((sub_dir / 'sprite_sheet.png').exists())}"
                )
            continue
        cfg_json: Path = entry / "config.json"
        has_sheet: bool = (entry / "sprite_sheet.png").exists()
        if has_sheet or cfg_json.is_file():
            parts.append(
                f"M:{entry.name}:{_stat_sig(cfg_json)}:{int(has_sheet)}"
            )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _serialize_disk_item(item: _DiskItem) -> dict[str, Any]:
    return {
        "item_id": item.item_id,
        "version": item.version,
        "display_name": item.display_name,
        "is_pack": item.is_pack,
        "parent_pack_id": item.parent_pack_id,
        "required": list(item.required),
        "optional": list(item.optional),
    }


def _deserialize_disk_item(raw: Any) -> Optional[_DiskItem]:
    if not isinstance(raw, dict):
        return None
    item_id = raw.get("item_id")
    if not isinstance(item_id, str) or not item_id:
        return None
    parent_id = raw.get("parent_pack_id")
    return _DiskItem(
        item_id=item_id,
        version=str(raw.get("version", "1.0.0")),
        display_name=str(raw.get("display_name", item_id)),
        is_pack=bool(raw.get("is_pack", False)),
        parent_pack_id=str(parent_id) if isinstance(parent_id, str) else None,
        required=tuple(str(x) for x in raw.get("required", []) if isinstance(x, str)),
        optional=tuple(str(x) for x in raw.get("optional", []) if isinstance(x, str)),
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


def _pad_versions(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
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
            reason=(
                f"Requires '{spec.formatted}', found v{entry.version}."
            ),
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


def invalidate_dependency_cache(mods_dir: Optional[Path] = None) -> None:
    """Clears cached dependency resolution snapshots for `mods_dir` (or all)."""
    if mods_dir is None:
        _DEP_CACHE.clear()
        return
    resolved: Path = mods_dir.resolve()
    for key in [k for k in _DEP_CACHE if k[0] == resolved]:
        _DEP_CACHE.pop(key, None)


def _read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _extract_mod_version(data: dict[str, Any]) -> str:
    if "mod_version" in data and str(data["mod_version"]).strip():
        return str(data["mod_version"]).strip()
    raw_v: Any = data.get("version")
    if isinstance(raw_v, str) and ("." in raw_v or not raw_v.strip().isdigit()):
        return raw_v.strip() or "1.0.0"
    return "1.0.0"


def _iter_pack_subdirs(pack_dir: Path) -> list[tuple[Path, str]]:
    discovered: list[tuple[Path, str]] = []
    found_dirs: set[Path] = set()
    for cat_name in ("entities", "items", "structures"):
        cat_dir: Path = pack_dir / cat_name
        if not cat_dir.is_dir():
            continue
        for sub_dir in sorted(cat_dir.iterdir(), key=lambda p: p.name.lower()):
            if (
                not sub_dir.is_dir() or
                sub_dir.name.startswith(("_", ".")) or
                sub_dir.name == "__pycache__"
            ):
                continue
            if (
                not (sub_dir / "sprite_sheet.png").exists() and
                not (sub_dir / "config.json").exists()
            ):
                continue
            found_dirs.add(sub_dir.resolve())
            discovered.append((sub_dir, f"{cat_name}/{sub_dir.name}"))

    excluded_direct: frozenset[str] = _SCRIPT_HELPER_FOLDERS | frozenset(
        {"entities", "items", "structures", "__pycache__", "assets"}
    )
    for sub_dir in sorted(pack_dir.iterdir(), key=lambda p: p.name.lower()):
        if (
            not sub_dir.is_dir() or
            sub_dir.name.startswith(("_", ".")) or
            sub_dir.name in excluded_direct or
            sub_dir.resolve() in found_dirs
        ):
            continue
        if (
            not (sub_dir / "sprite_sheet.png").exists() and
            not (sub_dir / "config.json").exists()
        ):
            continue
        discovered.append((sub_dir, sub_dir.name))
    return discovered


@dataclass(frozen=True, slots=True, kw_only=True)
class _DiskItem:
    item_id: str
    version: str
    display_name: str
    is_pack: bool
    parent_pack_id: Optional[str]
    required: tuple[str, ...]
    optional: tuple[str, ...]


def _scan_disk_items(
    mods_dir: Path,
    ignored_folders: frozenset[str],
    *,
    use_disk_cache: bool = True,
    cache_path: Optional[Path] = None,
) -> dict[str, _DiskItem]:
    items: dict[str, _DiskItem] = {}
    if not mods_dir.exists():
        return items

    root_key: str = f"{mods_dir.resolve()}|{'|'.join(sorted(ignored_folders))}"
    fingerprint: str = _compute_mods_dir_fingerprint(mods_dir, ignored_folders)
    if use_disk_cache:
        _ensure_startup_catalog_loaded(cache_path)
        cached_root = _DISK_CATALOG_CACHE.get(root_key)
        if (
            isinstance(cached_root, dict) and
            cached_root.get("fingerprint") == fingerprint and
            isinstance(cached_root.get("items"), dict)
        ):
            restored: dict[str, _DiskItem] = {}
            valid: bool = True
            for k, v in cached_root["items"].items():
                deser = _deserialize_disk_item(v)
                if deser is None:
                    valid = False
                    break
                restored[str(k)] = deser
            if valid:
                return restored

    for entry in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower()):
        if (
            not entry.is_dir() or
            entry.name.startswith(("_", ".")) or
            entry.name.lower() in ignored_folders
        ):
            continue

        pack_json: Path = entry / "pack.json"
        if pack_json.is_file():
            data: dict[str, Any] = _read_json_safe(pack_json)
            pack_id: str = str(data.get("id", entry.name)).strip() or entry.name
            pack_name: str = str(data.get("name", pack_id)).strip() or pack_id
            pack_ver: str = str(data.get("version", "1.0.0")).strip() or "1.0.0"
            items[pack_id] = _DiskItem(
                item_id=pack_id,
                version=pack_ver,
                display_name=pack_name,
                is_pack=True,
                parent_pack_id=None,
                required=tuple(normalize_dependency_list(data.get("dependencies"))),
                optional=tuple(
                    normalize_dependency_list(data.get("optional_dependencies"))
                ),
            )
            for sub_dir, rel_name in _iter_pack_subdirs(entry):
                sub_id: str = f"{pack_id}:{rel_name}"
                sub_data: dict[str, Any] = _read_json_safe(sub_dir / "config.json")
                sub_ver: str = (
                    _extract_mod_version(sub_data)
                    if (
                        "mod_version" in sub_data or
                        isinstance(sub_data.get("version"), str)
                    )
                    else pack_ver
                )
                sub_name: str = str(sub_data.get("name", sub_dir.name)).strip() or sub_dir.name
                items[sub_id] = _DiskItem(
                    item_id=sub_id,
                    version=sub_ver,
                    display_name=sub_name,
                    is_pack=False,
                    parent_pack_id=pack_id,
                    required=tuple(
                        normalize_dependency_list(sub_data.get("dependencies"))
                    ),
                    optional=tuple(
                        normalize_dependency_list(sub_data.get("optional_dependencies"))
                    ),
                )
            continue

        if (entry / "sprite_sheet.png").exists() or (entry / "config.json").exists():
            cfg_data: dict[str, Any] = _read_json_safe(entry / "config.json")
            mod_name: str = str(cfg_data.get("name", entry.name)).strip() or entry.name
            items[entry.name] = _DiskItem(
                item_id=entry.name,
                version=_extract_mod_version(cfg_data),
                display_name=mod_name,
                is_pack=False,
                parent_pack_id=None,
                required=tuple(normalize_dependency_list(cfg_data.get("dependencies"))),
                optional=tuple(
                    normalize_dependency_list(cfg_data.get("optional_dependencies"))
                ),
            )

    _ensure_startup_catalog_loaded(cache_path)
    _DISK_CATALOG_CACHE[root_key] = {
        "fingerprint": fingerprint,
        "items": {k: _serialize_disk_item(v) for k, v in items.items()},
    }
    _save_startup_catalog_cache(cache_path)
    return items


def resolve_dependency_states(
    mods_dir: Path,
    ignored_folders: set[str] | frozenset[str] = DEFAULT_IGNORED_MOD_FOLDERS,
    *,
    force_refresh: bool = False,
) -> DependencyResolutionSnapshot:
    """
    Runs a bounded fixed-point dependency resolution pass over `mods_dir`.
    Never writes to SettingsManager; mods with missing required dependencies are
    marked disabled only in the returned snapshot and re-enable automatically
    once their dependencies are detected and enabled.
    """
    settings_mgr: SettingsManager = SettingsManager.get()
    ignored_fs: frozenset[str] = frozenset(s.lower() for s in ignored_folders)
    cache_key: _DepCacheKey = (
        mods_dir.resolve(),
        ignored_fs,
        tuple(settings_mgr.settings.disabled_mods),
        tuple(settings_mgr.settings.disabled_packs),
    )
    if not force_refresh and cache_key in _DEP_CACHE:
        return _DEP_CACHE[cache_key]

    disk_items: dict[str, _DiskItem] = _scan_disk_items(
        mods_dir, ignored_fs, use_disk_cache=not force_refresh
    )
    effective_enabled: dict[str, bool] = {}
    for item_id, d_item in disk_items.items():
        if d_item.is_pack:
            effective_enabled[item_id] = not settings_mgr.is_pack_disabled(item_id)
        else:
            effective_enabled[item_id] = not settings_mgr.is_mod_disabled(item_id)

    disabled_packs_by_dep: dict[str, str] = {}
    disabled_mods_by_dep: dict[str, str] = {}
    max_iters: int = len(disk_items) + 2

    def _snapshot_installed() -> dict[str, InstalledModVersion]:
        return {
            iid: InstalledModVersion(
                mod_id=iid,
                version=d.version,
                is_enabled=effective_enabled.get(iid, False),
                is_pack=d.is_pack,
                display_name=d.display_name,
            )
            for iid, d in disk_items.items()
        }

    for _ in range(max_iters):
        changed: bool = False
        # Propagate disabled pack state to child sub-mods first
        for iid, d_item in disk_items.items():
            if d_item.parent_pack_id is not None and not effective_enabled.get(
                d_item.parent_pack_id, False
            ):
                if effective_enabled.get(iid, False):
                    effective_enabled[iid] = False
                    changed = True

        installed_now: dict[str, InstalledModVersion] = _snapshot_installed()
        for iid, d_item in disk_items.items():
            if not effective_enabled.get(iid, False) or not d_item.required:
                continue
            report = evaluate_dependencies(
                d_item.required, (), installed_now, check_enabled=True
            )
            if not report.is_satisfied:
                effective_enabled[iid] = False
                reason: str = report.summary_reason or "Missing required dependency."
                if d_item.is_pack:
                    disabled_packs_by_dep[iid] = reason
                else:
                    disabled_mods_by_dep[iid] = reason
                changed = True

        if not changed:
            break

    # Final propagation & evaluation reports
    final_installed: dict[str, InstalledModVersion] = _snapshot_installed()
    pack_reports: dict[str, DependencyReport] = {}
    mod_reports: dict[str, DependencyReport] = {}
    for iid, d_item in disk_items.items():
        if d_item.is_pack:
            pack_reports[iid] = evaluate_dependencies(
                d_item.required, d_item.optional, final_installed, check_enabled=True
            )
            continue
        mod_reports[iid] = evaluate_dependencies(
            d_item.required, d_item.optional, final_installed, check_enabled=True
        )
        if (
            d_item.parent_pack_id is not None and
            d_item.parent_pack_id in disabled_packs_by_dep and
            iid not in disabled_mods_by_dep
        ):
            disabled_mods_by_dep[iid] = disabled_packs_by_dep[d_item.parent_pack_id]

    snapshot = DependencyResolutionSnapshot(
        installed=final_installed,
        pack_reports=pack_reports,
        mod_reports=mod_reports,
        disabled_packs_by_dep=disabled_packs_by_dep,
        disabled_mods_by_dep=disabled_mods_by_dep,
    )
    _DEP_CACHE[cache_key] = snapshot
    return snapshot
