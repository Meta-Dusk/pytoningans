"""Unit tests for account-locked author handles in creation and collection dialogs."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from pytoningans.core.mod_manager import ModCollection, ModCollectionManager
from pytoningans.ui.mod_browser.auth import AuthManager
from pytoningans.ui.mod_browser.auth.models import AuthSession, UserProfile
from pytoningans.ui.mod_collections import CollectionEditorDialog
from pytoningans.ui.mod_creation_dialog import ModCreationDialog

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager


def _make_cloud_session(username: str = "CloudModder") -> AuthSession:
    return AuthSession(
        access_token="real_jwt_token",
        refresh_token="real_refresh_token",
        user=UserProfile(
            id="11111111-2222-3333-4444-555555555555",
            email="cloud@example.com",
            username=username,
            primary_provider="github",
            providers=["github"],
        ),
    )


def _make_local_session(username: str = "LocalAlice") -> AuthSession:
    return AuthSession(
        access_token="mock_local_token",
        refresh_token="mock_local_refresh",
        user=UserProfile(
            id="local_alice",
            email="",
            username=username,
            primary_provider="local",
            providers=["local"],
        ),
    )


def test_auth_manager_is_signed_in_account_distinguishes_cloud_vs_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth: AuthManager = AuthManager.get()

    monkeypatch.setattr(auth._store, "current_session", None)
    assert auth.is_signed_in_account is False

    monkeypatch.setattr(auth._store, "current_session", _make_local_session())
    assert auth.is_signed_in_account is False

    monkeypatch.setattr(auth._store, "current_session", _make_cloud_session())
    assert auth.is_signed_in_account is True


def test_mod_creation_dialog_locks_author_when_signed_in_and_allows_offline_edit(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth: AuthManager = AuthManager.get()
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()

    # Signed-in cloud account: locked and enforced on write
    monkeypatch.setattr(
        auth._store, "current_session", _make_cloud_session("CloudModder")
    )
    dlg = ModCreationDialog(mods_dir)
    try:
        assert dlg.author_input.isReadOnly() is True
        assert dlg.author_input.objectName() == "ReadOnlyInput"
        assert dlg.author_input.text() == "CloudModder"

        # Even if tampered with programmatically, pack.json and config.json keep the account handle
        dlg.author_input.setText("Spoofed")
        dlg._create_new_pack("locked_pack", "Locked Pack")
        pack_data: dict[str, Any] = json.loads(
            (mods_dir / "locked_pack" / "pack.json").read_text(encoding="utf-8")
        )
        assert pack_data["author"] == "CloudModder"

        cfg_path: Path = mods_dir / "config.json"
        dlg._generate_default_config("Locked Entity", cfg_path)
        cfg_data: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert cfg_data["author"] == "CloudModder"
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()

    # Offline / no session: editable and honors custom input
    monkeypatch.setattr(auth._store, "current_session", None)
    isolated_settings.update_settings(creator_name="OfflineAuthor")
    dlg_offline = ModCreationDialog(mods_dir)
    try:
        assert dlg_offline.author_input.isReadOnly() is False
        assert dlg_offline.author_input.text() == "OfflineAuthor"
        dlg_offline.author_input.setText("CustomOffline")
        dlg_offline._create_new_pack("offline_pack", "Offline Pack")
        offline_pack: dict[str, Any] = json.loads(
            (mods_dir / "offline_pack" / "pack.json").read_text(encoding="utf-8")
        )
        assert offline_pack["author"] == "CustomOffline"
    finally:
        dlg_offline.close()
        dlg_offline.deleteLater()
        qapp.processEvents()


def test_collection_editor_locks_author_when_signed_in(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth: AuthManager = AuthManager.get()
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()
    col_mgr = ModCollectionManager(storage_path=tmp_path / "collections.json")

    # Cloud session: new collection locks and enforces account handle
    monkeypatch.setattr(
        auth._store, "current_session", _make_cloud_session("CloudModder")
    )
    dlg_new = CollectionEditorDialog(mods_dir, col_mgr)
    try:
        assert dlg_new.author_edit.isReadOnly() is True
        assert dlg_new.author_edit.objectName() == "ReadOnlyInput"
        assert dlg_new.author_edit.text() == "CloudModder"
        dlg_new.name_edit.setText("My Cloud Collection")
        dlg_new.author_edit.setText("Spoofed")
        assert dlg_new.build_collection().author == "CloudModder"
    finally:
        dlg_new.close()
        dlg_new.deleteLater()
        qapp.processEvents()

    # Cloud session: editing someone else's collection locks field and preserves original author
    existing = ModCollection(
        id="other_col",
        name="Other Collection",
        author="OtherCreator",
    )
    dlg_existing = CollectionEditorDialog(mods_dir, col_mgr, existing=existing)
    try:
        assert dlg_existing.author_edit.isReadOnly() is True
        assert dlg_existing.author_edit.objectName() == "ReadOnlyInput"
        assert dlg_existing.author_edit.text() == "OtherCreator"
        assert dlg_existing.build_collection().author == "OtherCreator"
    finally:
        dlg_existing.close()
        dlg_existing.deleteLater()
        qapp.processEvents()

    # Offline session: author input stays editable
    monkeypatch.setattr(auth._store, "current_session", _make_local_session("LocalAlice"))
    dlg_local = CollectionEditorDialog(mods_dir, col_mgr)
    try:
        assert dlg_local.author_edit.isReadOnly() is False
        dlg_local.name_edit.setText("Local Collection")
        dlg_local.author_edit.setText("CustomLocalAuthor")
        assert dlg_local.build_collection().author == "CustomLocalAuthor"
    finally:
        dlg_local.close()
        dlg_local.deleteLater()
        qapp.processEvents()
