"""Tests for mod/modpack archive export and safe extraction helpers."""
from __future__ import annotations

import json, stat
import zipfile
from pathlib import Path

from pytoningans.core.mod_manager.archive import (
    export_mod_or_pack_to_zip,
    extract_mod_or_pack_from_zip,
)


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
