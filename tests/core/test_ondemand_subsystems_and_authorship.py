"""Tests for on-demand sandbox/VFX particle systems and verified account linking."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import QRect

from pytoningans.core.api import DotShape, ModPackConfig, Pos2D
from pytoningans.core.config_schema import ModConfig
from pytoningans.core.entity.indicators import StatsOverlayWindow
from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.mod_manager import (
    ModManager,
    ModPackRegistry,
    attach_verified_account,
    is_valid_account_uuid,
    load_pack_manifest,
    read_local_author_info,
)
from pytoningans.core.mod_manager.config_io import save_config_file
from pytoningans.core.particle.types import ParticleConfig
from pytoningans.core.settings import HardwareAccelerationMode
from pytoningans.ui.mod_browser.auth import AuthManager
from pytoningans.ui.mod_browser.auth.models import AuthSession, UserProfile
from pytoningans.ui.mod_browser.client.local_scanner import LocalModScannerMixin
from pytoningans.ui.mod_browser.components.publish_dialog.manifest_helper import (
    stamp_publish_version,
)
from pytoningans.ui.mod_creation_dialog import ModCreationDialog

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager


def _make_cloud_session(
    user_id: str = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    username: str = "VerifiedModder",
    github_username: str = "verified-modder",
) -> AuthSession:
    return AuthSession(
        access_token="real_jwt_token",
        refresh_token="real_refresh_token",
        user=UserProfile(
            id=user_id,
            email="verified@example.com",
            username=username,
            primary_provider="github",
            providers=["github"],
            github_username=github_username,
            avatar_url="https://example.com/avatar.png",
            badges=["Verified Creator"],
        ),
    )


def _write_pack(
    mods_dir: Path,
    pack_id: str,
    *,
    author: str = "OfflineCreator",
    author_id: str | None = None,
    requires_sandbox: bool = False,
    script: str | None = None,
    with_sub_mod: bool = False,
) -> Path:
    pack_dir: Path = mods_dir / pack_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "id": pack_id,
        "name": pack_id.replace("_", " ").title(),
        "pack_type": "extension" if requires_sandbox else "content",
        "version": "1.0.0",
        "app_version": "0.18.0",
        "author": author,
        "description": f"Test pack {pack_id}",
        "shared_script": "pack.py",
        "sub_mods": ["entities/hero"] if with_sub_mod else [],
    }
    if author_id is not None:
        manifest["author_id"] = author_id
    if requires_sandbox:
        manifest["requires_sandbox"] = True
    (pack_dir / "pack.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if script is not None:
        (pack_dir / "pack.py").write_text(script, encoding="utf-8")
    if with_sub_mod:
        sub_dir = pack_dir / "entities" / "hero"
        sub_dir.mkdir(parents=True, exist_ok=True)
        (sub_dir / "config.json").write_text(
            json.dumps({"name": "Hero", "entity_type": "entity", "author": author}),
            encoding="utf-8",
        )
    return pack_dir


def _write_standalone_mod(
    mods_dir: Path,
    mod_id: str,
    *,
    author: str = "OfflineCreator",
    author_id: str | None = None,
) -> Path:
    mod_dir: Path = mods_dir / mod_id
    mod_dir.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        "name": mod_id.replace("_", " ").title(),
        "entity_type": "entity",
        "author": author,
    }
    if author_id is not None:
        data["author_id"] = author_id
    (mod_dir / "config.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return mod_dir


class _FakeScanner(LocalModScannerMixin):
    def __init__(self, mods_dir: Path) -> None:
        self.mods_dir = mods_dir
        self._catalog_items = []


def test_subsystems_start_dormant_and_ticks_do_not_wake_them(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        assert world.is_sandbox_active is False
        assert world.is_particle_system_active is False
        assert world.sandbox_count == 0
        assert world.particle_count == 0
        assert world.batched_particle_count == 0
        assert world.emitter_count == 0

        # Hot-path operations must never lazily instantiate either subsystem
        world.update_systems(16)
        world.sync_input_capture()
        world.update_taskbar_rects([QRect(0, 500, 800, 40)], 16)
        status = em.get_acceleration_status()
        assert status.active_load == 0
        assert world.is_sandbox_active is False
        assert world.is_particle_system_active is False

        # StatsOverlayWindow must report dormant without waking subsystems
        overlay = StatsOverlayWindow(em)
        try:
            overlay.refresh_now()
            assert overlay._snapshot.particles_active is False
            assert overlay._snapshot.sandbox_active is False
            assert world.is_sandbox_active is False
            assert world.is_particle_system_active is False
        finally:
            overlay.cleanup()
            overlay.close()
            overlay.deleteLater()
            qapp.processEvents()
    finally:
        em.shutdown()


def test_sandbox_on_demand_manifest_and_unload_teardown(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()

    default_cfg = ModPackConfig(id="basic", name="Basic Pack").to_dict()
    assert "requires_sandbox" not in default_cfg
    assert "author_id" not in default_cfg

    manifest_pack = _write_pack(mods_dir, "sb_manifest", requires_sandbox=True)
    parsed = load_pack_manifest(manifest_pack)
    assert parsed is not None
    assert parsed.requires_sandbox is True

    ctrl_pack = _write_pack(
        mods_dir,
        "sb_ctrl",
        requires_sandbox=False,
        script=(
            "from api import BaseModPack\n"
            "class PackController(BaseModPack):\n"
            "    requires_sandbox = True\n"
        ),
    )

    em = EntityManager(ModManager(mods_dir.as_posix()))
    try:
        world = em.active_worlds[0]
        assert em.has_sandbox_requiring_pack() is False

        loaded_ctrl = ModPackRegistry.get_or_load(ctrl_pack)
        assert loaded_ctrl is not None
        assert loaded_ctrl.requires_sandbox is True
        assert em.has_sandbox_requiring_pack() is True

        # Wake sandbox lazily
        _ = world.sandbox
        assert world.is_sandbox_active is True

        # Unloading the last sandbox-requiring pack tears down idle sandboxes
        ModPackRegistry.unload_pack("sb_ctrl")
        assert em.has_sandbox_requiring_pack() is False
        assert world.is_sandbox_active is False
    finally:
        em.shutdown()


def test_particle_system_lazy_batched_field_and_idle_reclamation(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS
    )
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        assert world.is_particle_system_active is False

        # Accessing particle_manager alone should keep batched_field unallocated
        pm = world.particle_manager
        assert world._particle_manager is pm
        assert world._batched_field is None

        # Spawning a procedural particle with batching enabled wakes batched_field
        handle = pm.spawn(
            DotShape(radius=3, color="#ff8800"),
            Pos2D(50.0, 50.0),
            Pos2D(0.0, 0.0),
            ParticleConfig(lifetime=0.2),
        )
        assert world._batched_field is not None
        assert world.batched_particle_count == 1

        # Destroy particle and advance past idle timeout -> full teardown (no entities)
        handle.destroy()
        assert world.has_particle_activity is False
        world.update_systems(2500)
        assert world.is_particle_system_active is True
        world.update_systems(2600)
        assert world.is_particle_system_active is False

        # With an entity alive, idle timeout detaches batched_field but keeps cached pm
        world.active_entities.append(object())  # type: ignore[arg-type]
        pm2 = world.particle_manager
        _ = world.batched_field
        assert world._batched_field is not None
        assert world.deactivate_particle_system(force=False) is False
        assert world._batched_field is None
        assert world._particle_manager is pm2
        world.active_entities.clear()
    finally:
        em.shutdown()


def test_attach_verified_account_validation_and_persistence(
    tmp_path: Path,
) -> None:
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()
    uid = "11111111-2222-3333-4444-555555555555"

    assert is_valid_account_uuid(uid) is True
    assert is_valid_account_uuid("local_alice") is False
    assert is_valid_account_uuid("") is False

    pack_dir = _write_pack(mods_dir, "offline_pack", with_sub_mod=True)
    bad = attach_verified_account(pack_dir, author="Alice", author_id="local_alice")
    assert bad.success is False

    res = attach_verified_account(pack_dir, author="VerifiedAlice", author_id=uid)
    assert res.success is True
    assert len(res.updated_files) == 2

    info = read_local_author_info(pack_dir, is_pack=True)
    assert info.author == "VerifiedAlice"
    assert info.author_id == uid

    sub_data = json.loads(
        (pack_dir / "entities" / "hero" / "config.json").read_text(encoding="utf-8")
    )
    assert sub_data["author"] == "VerifiedAlice"
    assert sub_data["author_id"] == uid

    # Standalone mod + save_config_file must preserve author_id
    mod_dir = _write_standalone_mod(mods_dir, "offline_mod")
    res_mod = attach_verified_account(mod_dir, author="VerifiedAlice", author_id=uid)
    assert res_mod.success is True
    cfg_path = mod_dir / "config.json"
    save_config_file(cfg_path, ModConfig(name="Offline Mod Updated"))
    saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert saved["author"] == "VerifiedAlice"
    assert saved["author_id"] == uid


def test_creation_publish_and_scanner_resolve_verified_account(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()
    uid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    auth: AuthManager = AuthManager.get()
    monkeypatch.setattr(
        auth._store,
        "current_session",
        _make_cloud_session(user_id=uid, username="VerifiedModder"),
    )

    dlg = ModCreationDialog(mods_dir)
    try:
        dlg._create_new_pack("signed_pack", "Signed Pack")
        pack_data = json.loads(
            (mods_dir / "signed_pack" / "pack.json").read_text(encoding="utf-8")
        )
        assert pack_data["author"] == "VerifiedModder"
        assert pack_data["author_id"] == uid

        cfg_path = mods_dir / "standalone_cfg.json"
        dlg._generate_default_config("Signed Entity", cfg_path)
        cfg_data = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert cfg_data["author"] == "VerifiedModder"
        assert cfg_data["author_id"] == uid
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()

    # Publish version stamping writes author_id onto both packs and standalone mods
    standalone_dir = _write_standalone_mod(mods_dir, "pub_mod", author="OldOffline")
    stamp_publish_version(
        standalone_dir,
        is_pack=False,
        version_str="1.2.0",
        author="VerifiedModder",
        author_id=uid,
        description="Updated",
    )
    stamped = json.loads((standalone_dir / "config.json").read_text(encoding="utf-8"))
    assert stamped["author"] == "VerifiedModder"
    assert stamped["author_id"] == uid

    # Scanner redirects local draft authored under old offline name when author_id matches
    _write_pack(mods_dir, "linked_pack", author="OldOffline", author_id=uid)
    scanner = _FakeScanner(mods_dir)
    items = {item.id: item for item in scanner.get_local_mod_items()}
    assert items["linked_pack"].author_id == uid
    assert items["linked_pack"].author == "VerifiedModder"
    assert items["linked_pack"].github_username == "verified-modder"
