"""Tests for the build-time installer sample modpack manifest and safe extractor."""
from __future__ import annotations

import io, json, zipfile
from typing import TYPE_CHECKING

import pytest

from tools.sample_mods import (
    extract_sample_archive,
    load_sample_manifest,
    stage_sample_mods,
)

if TYPE_CHECKING:
    from pathlib import Path


def _build_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_load_sample_manifest_validates_and_filters(tmp_path: Path) -> None:
    manifest: Path = tmp_path / "sample_mods.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "samples": [
                    {"id": "demo_pack", "repo": "Meta-Dusk/demo-pack", "ref": "main"},
                    {"id": "disabled_pack", "repo": "Meta-Dusk/other", "enabled": False},
                ],
            }
        ),
        encoding="utf-8",
    )
    specs = load_sample_manifest(manifest)
    assert len(specs) == 1
    assert specs[0].id == "demo_pack"
    assert specs[0].archive_url == "https://codeload.github.com/Meta-Dusk/demo-pack/zip/main"

    bad_manifest: Path = tmp_path / "bad.json"
    bad_manifest.write_text(
        json.dumps({"samples": [{"id": "../evil", "repo": "a/b"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid sample mod id"):
        load_sample_manifest(bad_manifest)


def test_extract_sample_archive_strips_root_and_rejects_traversal(tmp_path: Path) -> None:
    data: bytes = _build_zip(
        {
            "demo-main/pack.json": b'{"name":"Demo"}',
            "demo-main/sub/config.json": b'{"name":"Sub"}',
        }
    )
    out: Path = extract_sample_archive(data, tmp_path / "out")
    assert (out / "pack.json").is_file()
    assert (out / "sub" / "config.json").is_file()

    sub_out: Path = extract_sample_archive(data, tmp_path / "sub_out", subdir="sub")
    assert (sub_out / "config.json").is_file()
    assert not (sub_out / "pack.json").exists()
    
    # Evil Neuro??? (Boom)
    evil: bytes = _build_zip({"../escape.txt": b"boom"})
    with pytest.raises(ValueError, match="Unsafe archive entry path"):
        extract_sample_archive(evil, tmp_path / "evil")


def test_stage_sample_mods_with_mock_fetcher(tmp_path: Path) -> None:
    manifest: Path = tmp_path / "sample_mods.json"
    manifest.write_text(
        json.dumps(
            {
                "samples": [
                    {"id": "ok_pack", "repo": "Meta-Dusk/ok-pack"},
                    {"id": "fail_pack", "repo": "Meta-Dusk/fail-pack"},
                ]
            }
        ),
        encoding="utf-8",
    )
    ok_zip = _build_zip({"ok-main/pack.json": b'{"name":"OK"}'})

    def _fake_fetch(url: str) -> bytes:
        if "fail-pack" in url:
            raise OSError("offline")
        return ok_zip

    stage_dir: Path = tmp_path / "build_samples"
    res = stage_sample_mods(manifest, stage_dir, fetcher=_fake_fetch)
    assert res.staged == ("ok_pack",)
    assert len(res.errors) == 1
    assert (stage_dir / "ok_pack" / "pack.json").is_file()
    assert not (stage_dir / "fail_pack").exists()
