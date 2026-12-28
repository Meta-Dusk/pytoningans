"""Builds the searchable navigation catalog combining Quick Help and offline docs."""
from __future__ import annotations

import posixpath
from pathlib import Path
from typing import Optional

from ...core.docs_manager import OfflineDocsStatus, doc_rel_path_to_online_url
from .builtin_guides import HelpTopic, get_builtin_help_topics

# Ordered navigation mirroring mkdocs.yml
_ORDERED_DOC_ENTRIES: tuple[tuple[str, str, str], ...] = (
    ("Home", "Overview", "index.md"),
    ("Home", "About", "about.md"),
    ("Getting Started", "Installation and Setup", "getting-started/installation.md"),
    ("Getting Started", "Building and Requirements", "getting-started/building.md"),
    ("Getting Started", "Quickstart Guide", "getting-started/quickstart.md"),
    ("User Guide", "Desktop Window Physics", "user-guide/desktop-physics.md"),
    ("User Guide", "Combat and Visual Feedback", "user-guide/combat-visuals.md"),
    ("User Guide", "Settings and Developer Tools", "user-guide/settings.md"),
    ("Modding", "Mod Architecture and Config", "modding/mod-structure.md"),
    ("Modding", "Modpacks and Shared Controllers", "modding/creating-packs.md"),
    ("Modding", "Security Audit and AST Sandbox", "modding/inspector-audit.md"),
    ("Modding", "Community Hub and Cloud Publishing", "modding/publishing.md"),
    ("Modding - Behaviors", "Scripts and Folder Structure", "modding/behaviors/start.md"),
    ("Modding - Behaviors", "Example Mod Behavior", "modding/behaviors/example-mod.md"),
    ("Modding - Behaviors", "Example Pack Behavior", "modding/behaviors/example-pack.md"),
    ("API Reference", "Documentation", "api/reference.md"),
    ("API Reference", "Modpack Controller", "api/modpack.md"),
    ("API Reference", "Core", "api/engine.md"),
    ("API Reference", "Custom UI", "api/ui.md"),
    ("API Reference", "Entity Protocols", "api/entity/entities.md"),
    ("API Reference", "Custom Behaviors", "api/entity/behaviors.md"),
    ("API Reference", "Entity Components", "api/entity/components.md"),
    ("API Reference", "Particle Examples", "api/particle/examples.md"),
    ("API Reference", "Particle System", "api/particle/system.md"),
    ("API Reference", "Particle Types", "api/particle/particle-types.md"),
    ("API Reference", "Particle Configurations", "api/particle/configs.md"),
    ("API Reference", "Available Presets", "api/particle/presets.md"),
    ("API Reference", "Color Types", "api/types/color-types.md"),
    ("API Reference", "Core and Geometry Types", "api/types/core-types-geom.md"),
    ("API Reference", "Graphical Types", "api/types/graphic-types.md"),
    ("API Reference", "Enums", "api/types/enums.md"),
    ("Documents", "Privacy Policy", "privacy.md"),
    ("Documents", "Code of Conduct", "code-of-conduct.md"),
    ("Documents", "Contribution Guidelines", "contributing.md"),
    ("Documents", "Security Policy", "security.md"),
    ("Documents", "Terms of Service", "terms-of-service.md"),
    ("Documents", "License", "license.md"),
)


def _humanize_doc_stem(stem: str) -> str:
    return stem.replace("-", " ").replace("_", " ").strip().title() or stem


def build_help_catalog(status: OfflineDocsStatus) -> list[HelpTopic]:
    """Combines always-available Quick Help topics with installed offline docs."""
    topics: list[HelpTopic] = list(get_builtin_help_topics())
    if not status.is_installed or status.docs_dir is None:
        return topics

    docs_dir: Path = status.docs_dir
    seen_rel: set[str] = set()

    for category, title, rel_path in _ORDERED_DOC_ENTRIES:
        candidate: Path = docs_dir / rel_path
        if not candidate.is_file():
            continue
        seen_rel.add(rel_path.lower())
        topics.append(
            HelpTopic(
                topic_id=f"doc:{rel_path}",
                category=category,
                title=title,
                markdown_body="",
                online_url=doc_rel_path_to_online_url(rel_path),
                keywords=(category.lower(), rel_path.lower()),
                file_path=candidate,
                source="offline",
                rel_path=rel_path,
            )
        )

    for md_file in sorted(docs_dir.rglob("*.md")):
        if not md_file.is_file():
            continue
        try:
            rel_posix = md_file.relative_to(docs_dir).as_posix()
        except ValueError:
            continue
        if rel_posix.lower() in seen_rel:
            continue
        parent_name = (
            _humanize_doc_stem(md_file.parent.name)
            if md_file.parent != docs_dir
            else "Other Docs"
        )
        topics.append(
            HelpTopic(
                topic_id=f"doc:{rel_posix}",
                category=parent_name,
                title=_humanize_doc_stem(md_file.stem),
                markdown_body="",
                online_url=doc_rel_path_to_online_url(rel_posix),
                keywords=(parent_name.lower(), rel_posix.lower()),
                file_path=md_file,
                source="offline",
                rel_path=rel_posix,
            )
        )

    return topics


def read_topic_markdown(topic: HelpTopic) -> str:
    """Returns Markdown body for built-in or file-backed offline documentation topics."""
    if topic.markdown_body:
        return topic.markdown_body
    if topic.file_path is None or not topic.file_path.is_file():
        return f"# {topic.title}\n\nThis documentation file could not be found."
    try:
        return topic.file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"# {topic.title}\n\nFailed to read documentation file: `{exc}`"


def filter_help_topics(
    topics: list[HelpTopic],
    query: str,
    *,
    content_cache: Optional[dict[str, str]] = None,
) -> list[HelpTopic]:
    """Filters topics case-insensitively across title, category, keywords, and body."""
    needle: str = query.strip().lower()
    if not needle:
        return list(topics)

    matches: list[HelpTopic] = []
    for topic in topics:
        if (
            needle in topic.title.lower() or
            needle in topic.category.lower() or
            any(needle in kw.lower() for kw in topic.keywords)
        ):
            matches.append(topic)
            continue
        if content_cache is not None and topic.topic_id in content_cache:
            body: str = content_cache[topic.topic_id]
        else:
            body = read_topic_markdown(topic)
            if content_cache is not None:
                content_cache[topic.topic_id] = body
        if needle in body.lower():
            matches.append(topic)
    return matches


def resolve_relative_doc_topic(
    current: HelpTopic,
    href: str,
    topics: list[HelpTopic],
) -> Optional[HelpTopic]:
    """Resolves a relative Markdown link inside an offline doc to a matching HelpTopic."""
    clean_href: str = href.split("#", 1)[0].split("?", 1)[0].strip()
    if not clean_href or clean_href.startswith(("http://", "https://", "mailto:")):
        return None
    if not clean_href.lower().endswith(".md"):
        return None

    base_dir_posix: str = (
        posixpath.dirname(current.rel_path.replace("\\", "/"))
        if current.rel_path else ""
    )
    joined: str = posixpath.normpath(posixpath.join(base_dir_posix, clean_href))
    if joined.startswith("../") or joined.startswith("/"):
        return None
    target_lower: str = joined.lower()
    for topic in topics:
        if topic.rel_path and topic.rel_path.replace("\\", "/").lower() == target_lower:
            return topic
    return None
