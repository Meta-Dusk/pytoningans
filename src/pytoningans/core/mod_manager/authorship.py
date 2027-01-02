"""Helpers for reading and linking verified online accounts to local mods/packs."""
from __future__ import annotations

import json, uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from .discovery import invalidate_mod_list_cache
from .modpack import ModPackRegistry

__all__ = [
    "AccountLinkResult",
    "LocalAuthorInfo",
    "attach_verified_account",
    "is_valid_account_uuid",
    "read_local_author_info",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalAuthorInfo:
    """Author metadata read from a local modpack (`pack.json`) or mod (`config.json`)."""

    author: str = ""
    author_id: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountLinkResult:
    """Result returned when attaching a verified account to a local mod or modpack."""

    success: bool
    message: str
    updated_files: tuple[Path, ...] = ()


def is_valid_account_uuid(raw: Optional[str]) -> bool:
    """Returns True when `raw` is a canonical non-local RFC 4122 UUID string."""
    clean: str = (raw or "").strip()
    if not clean or clean.startswith("local_"):
        return False
    try:
        uuid.UUID(clean)
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def _read_json_dict(path: Path) -> dict[str, Any]:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _is_ignored_config(path: Path) -> bool:
    return any(part.startswith(".") or part == "__pycache__" for part in path.parts)


def read_local_author_info(
    target_dir: Path, *, is_pack: Optional[bool] = None
) -> LocalAuthorInfo:
    """Reads `(author, author_id)` from `pack.json` or `config.json` in `target_dir`."""
    if not target_dir.is_dir():
        return LocalAuthorInfo()

    pack_json: Path = target_dir / "pack.json"
    cfg_json: Path = target_dir / "config.json"
    manifest_path: Optional[Path]
    if is_pack is True:
        manifest_path = pack_json if pack_json.is_file() else None
    elif is_pack is False:
        manifest_path = cfg_json if cfg_json.is_file() else None
    else:
        manifest_path = (
            pack_json if pack_json.is_file()
            else (cfg_json if cfg_json.is_file() else None)
        )

    if manifest_path is None:
        return LocalAuthorInfo()
    try:
        data: dict[str, Any] = _read_json_dict(manifest_path)
        author: str = str(data.get("author") or "").strip()
        author_id: str = str(data.get("author_id") or "").strip()
        return LocalAuthorInfo(author=author, author_id=author_id)
    except Exception:
        return LocalAuthorInfo()


def _write_author_fields(
    manifest_path: Path, *, author: str, author_id: str
) -> None:
    data: dict[str, Any] = _read_json_dict(manifest_path)
    data["author"] = author
    data["author_id"] = author_id
    manifest_path.write_text(json.dumps(data, indent=4), encoding="utf-8")


def attach_verified_account(
    target_dir: Path,
    *,
    author: str,
    author_id: str,
    include_sub_mods: bool = True,
) -> AccountLinkResult:
    """Stamps a verified creator handle and account UUID into local mod/pack manifests."""
    clean_author: str = (author or "").strip()
    clean_id: str = (author_id or "").strip()
    if not clean_author:
        return AccountLinkResult(
            success=False,
            message="Creator handle cannot be empty.",
        )
    if not is_valid_account_uuid(clean_id):
        return AccountLinkResult(
            success=False,
            message="A verified online account UUID is required to link authorship.",
        )
    if not target_dir.is_dir():
        return AccountLinkResult(
            success=False,
            message=f"Target folder does not exist: {target_dir}",
        )

    updated: list[Path] = []
    pack_json: Path = target_dir / "pack.json"
    cfg_json: Path = target_dir / "config.json"

    try:
        if pack_json.is_file():
            _write_author_fields(pack_json, author=clean_author, author_id=clean_id)
            updated.append(pack_json)
            if include_sub_mods:
                for sub_cfg in sorted(target_dir.rglob("config.json")):
                    if _is_ignored_config(sub_cfg):
                        continue
                    _write_author_fields(
                        sub_cfg, author=clean_author, author_id=clean_id
                    )
                    updated.append(sub_cfg)
            ModPackRegistry.clear()
            invalidate_mod_list_cache(target_dir.parent)
            return AccountLinkResult(
                success=True,
                message=(
                    f"Linked '{target_dir.name}' ({len(updated)} manifest file(s)) "
                    f"to verified account '{clean_author}'."
                ),
                updated_files=tuple(updated),
            )

        if cfg_json.is_file():
            _write_author_fields(cfg_json, author=clean_author, author_id=clean_id)
            updated.append(cfg_json)
            invalidate_mod_list_cache(target_dir.parent)
            return AccountLinkResult(
                success=True,
                message=(
                    f"Linked '{target_dir.name}' to verified account '{clean_author}'."
                ),
                updated_files=tuple(updated),
            )

        return AccountLinkResult(
            success=False,
            message=f"No pack.json or config.json found in '{target_dir.name}'.",
        )
    except Exception as exc:
        return AccountLinkResult(
            success=False,
            message=f"Failed to update author metadata: {exc}",
        )
