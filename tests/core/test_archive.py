"""Tests for mod/modpack archive export and safe extraction helpers."""
from __future__ import annotations

import json, stat, sys
import zipfile
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from pytoningans.core.mod_manager import archive as archive_mod
from pytoningans.core.mod_manager.archive import (
    export_mod_or_pack_to_zip,
    extract_mod_or_pack_from_zip,
)

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


def test_export_excludes_cache_and_pyc(tmp_path: Path) -> None:
    src = tmp_path / "my_mod"
    (src / "__pycache__").mkdir(parents=True)
    (src / "config.json").write_text('{"name":"My Mod"}', encoding="utf-8")
    (src / "__pycache__" / "junk.pyc").write_bytes(b"123")
    (src / "script.pyc").write_bytes(b"456")

    out_zip: Path = tmp_path / "out.zip"
    res = export_mod_or_pack_to_zip(src, out_zip)
    assert res.success is True
    with zipfile.ZipFile(out_zip, "r") as zf:
        names: list[str] = zf.namelist()
    assert "config.json" in names
    assert all("__pycache__" not in n and not n.endswith(".pyc") for n in names)


def test_extract_single_wrapper_manifest_id_and_duplicates(tmp_path: Path) -> None:
    zip_path: Path = tmp_path / "demo_v1.0.0.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("wrapper/pack.json", json.dumps({"id": "cool_pack", "name": "Cool"}))
        zf.writestr("wrapper/entities/a/config.json", "{}")

    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()

    r1 = extract_mod_or_pack_from_zip(zip_path, mods_dir)
    assert r1.success is True
    assert r1.path == mods_dir / "cool_pack"
    assert (mods_dir / "cool_pack" / "pack.json").is_file()

    r2 = extract_mod_or_pack_from_zip(zip_path, mods_dir, overwrite=False)
    assert r2.success is True
    assert r2.path == mods_dir / "cool_pack_1"

    r3 = extract_mod_or_pack_from_zip(zip_path, mods_dir, overwrite=True)
    assert r3.success is True
    assert r3.path == mods_dir / "cool_pack"


def test_extract_rejects_traversal_and_symlinks(tmp_path: Path) -> None:
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()

    trav_zip: Path = tmp_path / "trav.zip"
    with zipfile.ZipFile(trav_zip, "w") as zf:
        zf.writestr("../escape.txt", "bad")
    res_trav = extract_mod_or_pack_from_zip(trav_zip, mods_dir)
    assert res_trav.success is False
    assert "traversal" in res_trav.message.lower()

    sym_zip: Path = tmp_path / "sym.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        info = zipfile.ZipInfo("evil_link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    res_sym = extract_mod_or_pack_from_zip(sym_zip, mods_dir)
    assert res_sym.success is False
    assert "symbolic link" in res_sym.message.lower()


def _windows_short_path(path: Path) -> str:
    if sys.platform != "win32":
        return str(path)
    import ctypes

    buf = ctypes.create_unicode_buffer(4096)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, len(buf))
    return buf.value if length > 0 else str(path)


def test_extract_handles_unnormalized_temp_stage_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zip_path: Path = tmp_path / "pack.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("wrapper/pack.json", json.dumps({"id": "short_path_pack"}))
        zf.writestr("wrapper/entities/a/config.json", "{}")

    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()

    real_stage: Path = tmp_path / "runneradmin_temp_dir"
    real_stage.mkdir()
    nested_dir: Path = real_stage / "nested"
    nested_dir.mkdir()

    candidate_temps: list[str] = [str(nested_dir / "..")]
    short_stage: str = _windows_short_path(real_stage)
    if short_stage != str(real_stage):
        candidate_temps.append(short_stage)

    for idx, fake_temp in enumerate(candidate_temps):
        @contextmanager
        def _fake_temp_dir(_temp: str = fake_temp) -> Generator[str]:
            yield _temp

        monkeypatch.setattr(archive_mod.tempfile, "TemporaryDirectory", _fake_temp_dir)
        dest_name: str = f"short_path_pack_{idx}"
        res = extract_mod_or_pack_from_zip(
            zip_path, mods_dir, dest_folder_name=dest_name
        )
        assert res.success is True
        assert (mods_dir / dest_name / "pack.json").is_file()
        assert (mods_dir / dest_name / "entities" / "a" / "config.json").is_file()
