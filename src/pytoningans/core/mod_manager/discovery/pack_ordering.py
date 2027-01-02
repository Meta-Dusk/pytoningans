"""Topological dependency ordering for modpack directories."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from ...api.modpack import ModPackType
from ..dependencies import parse_dependency_spec
from ..modpack import load_pack_manifest

if TYPE_CHECKING:
    from pathlib import Path
    from ...api.modpack import ModPackConfig

__all__ = ["order_pack_dirs_by_dependencies"]

type _PackGraphEntry = tuple[Path, ModPackType, tuple[str, ...]]


def _collect_pack_dep_graph(
    pack_dirs: list[Path],
) -> tuple[dict[str, _PackGraphEntry], dict[str, int], dict[str, list[str]]]:
    info_by_id: dict[str, _PackGraphEntry] = {}
    for pdir in pack_dirs:
        manifest: Optional[ModPackConfig] = load_pack_manifest(pdir)
        pid: str = manifest.id if manifest is not None else pdir.name
        ptype: ModPackType = (
            manifest.pack_type if manifest is not None else ModPackType.CONTENT
        )
        raw_deps: list[str] = []
        if manifest is not None:
            raw_deps.extend(manifest.dependencies)
            raw_deps.extend(manifest.optional_dependencies)
        dep_ids: tuple[str, ...] = tuple(
            spec.mod_id
            for raw in raw_deps
            if (spec := parse_dependency_spec(raw)).is_valid and spec.mod_id
        )
        info_by_id[pid] = (pdir, ptype, dep_ids)

    in_degree: dict[str, int] = {pid: 0 for pid in info_by_id}
    dependents: dict[str, list[str]] = {pid: [] for pid in info_by_id}
    for pid, (_, _, deps) in info_by_id.items():
        seen_deps: set[str] = set()
        for raw_dep_id in deps:
            dep_pack_id: str = raw_dep_id.split(":", 1)[0]
            if (
                dep_pack_id == pid or
                dep_pack_id not in info_by_id or
                dep_pack_id in seen_deps
            ):
                continue
            seen_deps.add(dep_pack_id)
            dependents[dep_pack_id].append(pid)
            in_degree[pid] += 1

    return info_by_id, in_degree, dependents


def order_pack_dirs_by_dependencies(pack_dirs: list[Path]) -> list[Path]:
    """
    Orders modpack directories with Kahn's topological sort so dependencies
    (especially `library` packs) load before packs that depend on them.
    Cycles are broken deterministically without raising or dropping packs.
    """
    if len(pack_dirs) <= 1:
        return list(pack_dirs)

    info_by_id, in_degree, dependents = _collect_pack_dep_graph(pack_dirs)

    def _sort_key(pid: str) -> tuple[int, str]:
        ptype: ModPackType = info_by_id[pid][1]
        return (0 if ptype == ModPackType.LIBRARY else 1, pid.lower())

    ready: list[str] = sorted(
        (pid for pid, deg in in_degree.items() if deg == 0), key=_sort_key
    )
    ordered_ids: list[str] = []
    while ready:
        current: str = ready.pop(0)
        ordered_ids.append(current)
        for dep_pid in dependents[current]:
            in_degree[dep_pid] -= 1
            if in_degree[dep_pid] == 0:
                ready.append(dep_pid)
        ready.sort(key=_sort_key)

    if len(ordered_ids) < len(info_by_id):
        remaining: list[str] = sorted(
            (pid for pid in info_by_id if pid not in ordered_ids), key=_sort_key
        )
        ordered_ids.extend(remaining)

    return [info_by_id[pid][0] for pid in ordered_ids]
