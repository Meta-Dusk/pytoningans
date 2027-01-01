"""Semantic inline reference formatters for keybinds, menus, UI labels, and tags."""
from __future__ import annotations

import html, re
from collections.abc import Sequence
from typing import Optional

from ...core.keybinds import KeybindManager
from .loader import get_active_palette
from .tokens import ThemePalette
from .widgets import PillTone

_TOKEN_RE: re.Pattern[str] = re.compile(r"\{(key|kbd|menu|ui|tag):([^{}]+)\}")
_MENU_SPLIT_RE: re.Pattern[str] = re.compile(r"\s*(?:>|→|›)\s*")


def _resolve_key_label(action_id: str) -> tuple[str, bool]:
    """Returns `(display_label, is_unbound)` for a keybind action ID."""
    resolved: Optional[str] = KeybindManager.get().get_display_text_by_id(action_id)
    if resolved is not None:
        return resolved, (resolved.lower() == "unbound")
    return action_id.strip(), False


def _render_keycap_html(label: str, p: ThemePalette, *, unbound: bool = False) -> str:
    fg: str = p.helper_text if unbound else p.text_base
    esc: str = html.escape(label)
    return (
        f"<code style='background-color:{p.btn_hover_bg}; color:{fg}; "
        f"font-family:{p.font_family}; font-weight:bold; font-size:11px; "
        f"padding:1px 4px;'>[{esc}]</code>"
        if unbound
        else (
            f"<code style='background-color:{p.btn_hover_bg}; color:{fg}; "
            f"font-family:{p.font_family}; font-weight:bold; font-size:11px; "
            f"padding:1px 4px;'>&nbsp;{esc}&nbsp;</code>"
        )
    )


def _render_menu_html(path_text: str, p: ThemePalette) -> str:
    parts: list[str] = [
        seg.strip() for seg in _MENU_SPLIT_RE.split(path_text) if seg.strip()
    ]
    if not parts:
        return ""
    sep: str = f"<span style='color:{p.helper_text}; font-weight:bold;'> › </span>"
    spans: list[str] = [
        (
            f"<span style='background-color:{p.badge_info_bg}; "
            f"color:{p.badge_info_text}; "
            f"font-weight:bold; font-size:11px;'>&nbsp;{html.escape(seg)}&nbsp;</span>"
        )
        for seg in parts
    ]
    return sep.join(spans)


def render_rich_token_html(
    kind: str,
    payload: str,
    palette: Optional[ThemePalette] = None,
) -> str:
    """Renders a single semantic reference token (`key`, `kbd`, `menu`, `ui`, `tag`)."""
    p: ThemePalette = palette if palette is not None else get_active_palette()
    clean_kind: str = kind.strip().lower()
    clean_val: str = payload.strip()

    if clean_kind == "key":
        label, unbound = _resolve_key_label(clean_val)
        return _render_keycap_html(label, p, unbound=unbound)
    if clean_kind == "kbd":
        return _render_keycap_html(clean_val, p, unbound=False)
    if clean_kind == "menu":
        return _render_menu_html(clean_val, p)
    if clean_kind == "ui":
        return (
            f"<span style='background-color:{p.badge_info_bg}; color:{p.badge_info_text}; "
            f"font-weight:bold; font-size:11px;'>&nbsp;{html.escape(clean_val)}&nbsp;</span>"
        )
    if clean_kind == "tag":
        return (
            f"<span style='background-color:{p.tag_badge_bg}; color:{p.tag_badge_text}; "
            f"font-weight:bold; font-size:11px;'>&nbsp;{html.escape(clean_val)}&nbsp;</span>"
        )
    return html.escape(clean_val)


def format_ui_rich_text(
    text: str,
    palette: Optional[ThemePalette] = None,
) -> str:
    """
    Formats plain prose containing `{key:...}`, `{kbd:...}`, `{menu:...}`, `{ui:...}`,
    and `{tag:...}` tokens into safe theme-aware Qt rich-text HTML.
    """
    p: ThemePalette = palette if palette is not None else get_active_palette()
    parts: list[str] = []
    last_end: int = 0
    for match in _TOKEN_RE.finditer(text):
        prefix: str = text[last_end : match.start()]
        if prefix:
            parts.append(html.escape(prefix).replace("\n", "<br>"))
        parts.append(render_rich_token_html(match.group(1), match.group(2), p))
        last_end = match.end()

    tail: str = text[last_end:]
    if tail:
        parts.append(html.escape(tail).replace("\n", "<br>"))
    return "".join(parts)


def strip_rich_tokens(text: str) -> str:
    """Resolves semantic tokens to clean plain text (for tooltips, logs, and tests)."""

    def _replace(match: re.Match[str]) -> str:
        kind: str = match.group(1).lower()
        val: str = match.group(2).strip()
        if kind == "key":
            label, _ = _resolve_key_label(val)
            return label
        if kind == "menu":
            segs = [seg.strip() for seg in _MENU_SPLIT_RE.split(val) if seg.strip()]
            return " › ".join(segs)
        return val

    return _TOKEN_RE.sub(_replace, text)


def resolve_shortcut_pills(
    items: Sequence[str],
    *,
    default_tone: PillTone = PillTone.KEYCAP,
) -> list[tuple[str, PillTone]]:
    """Converts shortcut/tip strings (or `{key:...}` / `{menu:...}` tokens) to pills."""
    out: list[tuple[str, PillTone]] = []
    for raw in items:
        cleaned: str = raw.strip()
        if not cleaned:
            continue
        m: Optional[re.Match[str]] = _TOKEN_RE.fullmatch(cleaned)
        if m is not None:
            kind: str = m.group(1).lower()
            val: str = m.group(2).strip()
            if kind == "key":
                label, unbound = _resolve_key_label(val)
                out.append((label, PillTone.MUTED if unbound else PillTone.KEYCAP))
            elif kind == "kbd":
                out.append((val, PillTone.KEYCAP))
            elif kind == "menu":
                segs = [seg.strip() for seg in _MENU_SPLIT_RE.split(val) if seg.strip()]
                out.append((" › ".join(segs), PillTone.MENU))
            elif kind == "ui":
                out.append((val, PillTone.INFO))
            elif kind == "tag":
                out.append((val, PillTone.TAG))
            else:
                out.append((val, default_tone))
            continue
        resolved_plain: str = strip_rich_tokens(cleaned)
        out.append((resolved_plain, default_tone))
    return out


__all__ = [
    "format_ui_rich_text",
    "render_rich_token_html",
    "resolve_shortcut_pills",
    "strip_rich_tokens",
]
