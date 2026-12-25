from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..github_hosting import download_github_package
from .base import SupabaseBase


class SupabaseStorageMixin(SupabaseBase):
    """Package download helper delegating to GitHub-hosted archives."""

    def download_package(
        self,
        download_url: str,
        destination_path: Path,
        *,
        expected_sha256: Optional[str] = None,
    ) -> tuple[bool, str]:
        """Downloads a GitHub-hosted zip package into destination_path."""
        res = download_github_package(
            download_url,
            destination_path,
            expected_sha256=expected_sha256,
        )
        return res.success, res.message
