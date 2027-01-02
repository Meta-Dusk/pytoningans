"""Tests for centralized input validation and dependency helpers."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pytoningans.core.mod_manager.dependencies import normalize_dependency_list
from pytoningans.core.validation import (
    MAX_CREATOR_BIO_LEN,
    MAX_CREATOR_HANDLE_LEN,
    MOD_SIZE_LARGE_BYTES,
    MOD_SIZE_WARN_BYTES,
    classify_mod_size,
    normalize_tags,
    resolve_safe_child_dir,
    sanitize_github_username,
    validate_creator_bio,
    validate_creator_handle,
    validate_safe_mod_id,
)

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Optional


def test_validate_safe_mod_id_and_traversal_protection(tmp_path: Path) -> None:
    ok, _ = validate_safe_mod_id("cool_mod-1")
    assert ok is True

    for bad in ("", ".", "..", "../escape", "a/b", "a\\b", "pack:sub", "bad\x00id"):
        ok, _ = validate_safe_mod_id(bad)
        assert ok is False, f"Expected '{bad}' to be rejected"

    safe: Optional[Path] = resolve_safe_child_dir(tmp_path, "valid_mod")
    assert safe == (tmp_path / "valid_mod").resolve()
    assert resolve_safe_child_dir(tmp_path, "../escape") is None


def test_classify_mod_size() -> None:
    assert classify_mod_size(1024) == "normal"
    assert classify_mod_size(MOD_SIZE_WARN_BYTES) == "warn"
    assert classify_mod_size(MOD_SIZE_LARGE_BYTES) == "large"


def test_creator_validation_and_tags() -> None:
    assert validate_creator_handle("Meta-Dusk")[0] is True
    assert validate_creator_handle("")[0] is False
    assert validate_creator_handle("a" * (MAX_CREATOR_HANDLE_LEN + 1))[0] is False

    assert validate_creator_bio("Hello\nworld!")[0] is True
    assert validate_creator_bio("b" * (MAX_CREATOR_BIO_LEN + 1))[0] is False

    assert sanitize_github_username("@Meta-Dusk") == "Meta-Dusk"
    assert sanitize_github_username("bad/user") is None

    assert normalize_tags("Fun, fun, Physics, ") == ["fun", "physics"]


def test_normalize_dependency_list() -> None:
    deps: list[str] = normalize_dependency_list(
        ["mod_b", "Mod_A", "mod_b", "  ", "mod_c"]
    )
    assert len(deps) == len(set(deps))
    assert "mod_b" in deps
    assert "mod_c" in deps
