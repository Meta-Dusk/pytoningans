"""Tests for the static showcase website and /docs/ GitHub Pages URL mapping."""
from __future__ import annotations

from pathlib import Path

from pytoningans.core.docs_manager import DOCS_SITE_URL, doc_rel_path_to_online_url

ROOT_DIR: Path = Path(__file__).resolve().parent.parent


def test_docs_site_url_points_to_docs_subpath() -> None:
    assert DOCS_SITE_URL == "https://meta-dusk.github.io/pytoningans/docs/"
    assert doc_rel_path_to_online_url("index.md") == DOCS_SITE_URL
    assert (
        doc_rel_path_to_online_url("getting-started/installation.md")
        == f"{DOCS_SITE_URL}getting-started/installation/"
    )


def test_showcase_website_assets_and_links() -> None:
    site_dir: Path = ROOT_DIR / "website"
    index_html: Path = site_dir / "index.html"
    assert index_html.is_file()
    assert (site_dir / "styles.css").is_file()
    assert (site_dir / "app.js").is_file()
    assert (site_dir / "assets" / "logo.png").is_file()
    assert (site_dir / "assets" / "favicon.ico").is_file()

    content: str = index_html.read_text(encoding="utf-8")
    assert "./docs/" in content
    assert "google-site-verification" in content
    assert "website/assets/showcase/" not in content
    assert "api.github.com" not in content  # kept in app.js
    js_content: str = (site_dir / "app.js").read_text(encoding="utf-8")
    assert "api.github.com/repos/" in js_content
    assert "IS_LOCAL_PREVIEW" in js_content
    assert "new Image()" in js_content
    assert 'img.loading = "lazy"' not in js_content
    assert "innerHTML" not in js_content
