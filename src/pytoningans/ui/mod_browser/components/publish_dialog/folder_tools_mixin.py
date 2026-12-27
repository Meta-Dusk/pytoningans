"""Local folder preparation, open-folder, and GitHub setup guide helpers."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from ...repo_prep import prepare_or_upgrade_mod_folder
from .base import PublishModDialogBase
from .manifest_helper import resolve_publish_target_dir


class PublishFolderToolsMixin(PublishModDialogBase):
    """Handles Prepare / Upgrade, Open Folder, and GitHub Setup Guide actions."""

    def _on_show_github_guide(self) -> None:
        QMessageBox.information(
            self,
            "Host Your Mod on GitHub",
            "1. Click 'Prepare / Upgrade' to add .gitignore, pyproject.toml, README.md, "
            "and a default icon.png (and upgrade legacy manifests).\n"
            "2. Optionally place a banner.png at the repo root for a wide preview "
            "inside the Mod Browser contents drawer.\n"
            "3. Create a new public repository on GitHub (e.g. my-mod).\n"
            "4. Push your mod or modpack folder so config.json or pack.json sits at "
            "the repo root.\n"
            "5. Paste the repository URL (or /tree/<tag>) below and click Verify Repo.\n\n"
            "PyToNingans pins each release to its exact commit SHA and SHA-256 hash "
            "so users always download the reviewed version.",
        )

    def _on_prepare_mod_folder(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if not target_id:
            return
        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        if target_dir is None or not target_dir.exists():
            return

        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Prepare / Upgrade Folder for GitHub",
            f"Prepare '{target_dir.name}' for GitHub hosting?\n\n"
            "This adds missing repo files (.gitignore, pyproject.toml, README.md, "
            "icon.png) and upgrades legacy manifest version fields.\n"
            "Existing custom files will NOT be overwritten.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        author: str = self.author_input.text().strip()
        res = prepare_or_upgrade_mod_folder(
            target_dir, mod_id=target_id, author=author
        )
        if not res.success:
            QMessageBox.warning(self, "Prepare Failed", res.message)
            return

        self._dlg()._on_target_changed()
        QMessageBox.information(self, "Folder Ready for GitHub", res.message)

    def _on_open_mod_folder(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if not target_id:
            return
        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        if target_dir is not None and target_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir)))
