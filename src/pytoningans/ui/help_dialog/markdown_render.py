"""Pure-Python safe Markdown-to-HTML renderer styled for Qt QTextBrowser."""
from __future__ import annotations

import html, re
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from ..theme.rich_text import render_rich_token_html

if TYPE_CHECKING:
    from ..theme.tokens import ThemePalette

_RICH_REF_RE = re.compile(r"\{(key|kbd|menu|ui|tag):([^{}]+)\}")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_CODE_SPAN_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+?)\*(?!\*)|(?<!_)_([^_]+?)_(?!_)")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_ADMONITION_RE = re.compile(r"^(!{3}|\?{3})\s+([a-zA-Z0-9_-]+)(?:\s+\"([^\"]*)\")?\s*$")
_LIST_UL_RE = re.compile(r"^[-*+]\s+(.*)$")
_LIST_OL_RE = re.compile(r"^\d+[.)]\s+(.*)$")
_HR_RE = re.compile(r"^(?:---|\*\*\*|___)\s*$")
_TABLE_SEP_RE = re.compile(r"^\|?[\s:\-]+\|[\s:\-|]+\|?$")


def _safe_local_image_uri(raw_src: str, base_dir: Optional[Path]) -> Optional[str]:
    src: str = raw_src.strip()
    if src.startswith(("http://", "https://", "data:")):
        return None
    if base_dir is None:
        return None
    try:
        candidate: Path = (base_dir / src).resolve()
        if candidate.is_file() and candidate.is_relative_to(base_dir.resolve()):
            return candidate.as_uri()
    except OSError:
        return None
    return None


def _render_inline(
    text: str,
    p: ThemePalette,
    *,
    base_dir: Optional[Path] = None,
) -> str:
    placeholders: list[str] = []

    def _stash(fragment: str) -> str:
        idx: int = len(placeholders)
        placeholders.append(fragment)
        return f"\x00PH{idx}\x00"

    def _replace_code(match: re.Match[str]) -> str:
        code: str = html.escape(match.group(1))
        return _stash(
            f"<code style='background-color:{p.input_bg}; color:{p.text_base}; "
            f"padding:1px 4px; font-family:{p.font_family};'>{code}</code>"
        )

    def _replace_image(match: re.Match[str]) -> str:
        alt: str = html.escape(match.group(1) or "Image")
        raw_src = match.group(2)
        uri: Optional[str] = _safe_local_image_uri(raw_src, base_dir)
        if uri is not None:
            return _stash(f"<p><img src='{html.escape(uri)}' alt='{alt}'></p>")
        return _stash(
            f"<span style='color:{p.helper_text}; font-style:italic;'>[Image: {alt}]</span>"
        )

    def _replace_link(match: re.Match[str]) -> str:
        label: str = _render_inline(match.group(1), p, base_dir=base_dir)
        href: str = html.escape(match.group(2).strip(), quote=True)
        return _stash(
            f"<a href='{href}' style='color:{p.accent}; text-decoration:underline;'>{label}</a>"
        )

    def _replace_rich_ref(match: re.Match[str]) -> str:
        return _stash(render_rich_token_html(match.group(1), match.group(2), p))

    working: str = _CODE_SPAN_RE.sub(_replace_code, text)
    working = _IMAGE_RE.sub(_replace_image, working)
    working = _LINK_RE.sub(_replace_link, working)
    working = _RICH_REF_RE.sub(_replace_rich_ref, working)
    working = html.escape(working)
    working = _BOLD_RE.sub(
        lambda m: f"<b>{m.group(1) or m.group(2)}</b>", working
    )
    working = _ITALIC_RE.sub(
        lambda m: f"<i>{m.group(1) or m.group(2)}</i>", working
    )
    for idx, fragment in enumerate(placeholders):
        working = working.replace(f"\x00PH{idx}\x00", fragment)
    return working


def _admonition_colors(kind: str, p: ThemePalette) -> tuple[str, str]:
    lower: str = kind.lower()
    if lower in ("warning", "caution", "important"):
        return p.warning_icon, p.badge_warning_text
    if lower in ("danger", "error", "bug"):
        return p.danger_icon, p.badge_danger_text
    if lower in ("tip", "hint", "success"):
        return p.success_icon, p.badge_success_text
    return p.accent, p.text_base


def _split_table_row(line: str) -> list[str]:
    stripped: str = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _render_callout(title: str, body_html: str, border_color: str, p: ThemePalette) -> str:
    return (
        f"<table width='100%' cellspacing='0' cellpadding='8' "
        f"style='margin:8px 0; background-color:{p.input_bg}; "
        f"border-left:4px solid {border_color}; border:1px solid {p.table_border};'>"
        f"<tr><td>"
        f"<div style='font-weight:bold; color:{border_color}; margin-bottom:4px;'>"
        f"{html.escape(title)}</div>"
        f"{body_html}"
        f"</td></tr></table>"
    )


def render_markdown_to_html(
    md_text: str,
    palette: ThemePalette,
    *,
    base_dir: Optional[Path] = None,
    online_url: Optional[str] = None,
) -> str:
    """Converts Markdown (including basic MkDocs syntax) into themed Qt HTML."""
    lines: list[str] = md_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    i: int = 0
    n: int = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code blocks
        if stripped.startswith("```"):
            lang = stripped[3:].strip().lower()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            if lang == "mermaid":
                link_html = (
                    f" <a href='{html.escape(online_url, quote=True)}' "
                    f"style='color:{palette.accent};'>View diagram online</a>."
                    if online_url
                    else ""
                )
                out.append(
                    _render_callout(
                        "Diagram (Mermaid)",
                        f"<span style='color:{palette.helper_text};'>"
                        f"Interactive diagrams are available in the online documentation."
                        f"{link_html}</span>",
                        palette.accent,
                        palette,
                    )
                )
            else:
                code_text = html.escape("\n".join(code_lines))
                header = (
                    f"<div style='color:{palette.helper_text}; font-size:11px; "
                    f"margin-bottom:4px;'>{html.escape(lang)}</div>"
                    if lang
                    else ""
                )
                out.append(
                    f"<table width='100%' cellspacing='0' cellpadding='8' "
                    f"style='margin:6px 0; background-color:{palette.input_bg}; "
                    f"border:1px solid {palette.table_border};'>"
                    f"<tr><td>{header}"
                    f"<pre style='margin:0; font-family:{palette.font_family}; "
                    f"color:{palette.text_base}; white-space:pre-wrap;'>{code_text}</pre>"
                    f"</td></tr></table>"
                )
            continue

        # MkDocstrings API directive
        if stripped.startswith(":::"):
            symbol = stripped[3:].strip()
            i += 1
            while i < n and (not lines[i].strip() or lines[i].startswith((" ", "\t"))):
                i += 1
            link_html = (
                f"<br><a href='{html.escape(online_url, quote=True)}' "
                f"style='color:{palette.accent};'>Open Online API Reference</a>"
                if online_url
                else ""
            )
            out.append(
                _render_callout(
                    "Auto-Generated API Reference",
                    f"Symbol: <code>{html.escape(symbol)}</code><br>"
                    f"<span style='color:{palette.helper_text};'>"
                    f"Full docstrings and signatures are rendered on GitHub Pages."
                    f"</span>{link_html}",
                    palette.accent,
                    palette,
                )
            )
            continue

        # MkDocs admonitions
        adm_match: Optional[re.Match[str]] = _ADMONITION_RE.match(stripped)
        if adm_match:
            adm_kind = adm_match.group(2)
            adm_title = adm_match.group(3) or adm_kind.replace("-", " ").title()
            body_lines: list[str] = []
            i += 1
            while i < n:
                nxt = lines[i]
                if not nxt.strip():
                    body_lines.append("")
                    i += 1
                    continue
                if nxt.startswith(("    ", "\t")):
                    body_lines.append(nxt[4:] if nxt.startswith("    ") else nxt[1:])
                    i += 1
                    continue
                break
            border_color, _ = _admonition_colors(adm_kind, palette)
            body_html = render_markdown_to_html(
                "\n".join(body_lines),
                palette,
                base_dir=base_dir,
                online_url=online_url,
            )
            out.append(_render_callout(adm_title, body_html, border_color, palette))
            continue

        # Headings
        h_match: Optional[re.Match[str]] = _HEADING_RE.match(stripped)
        if h_match:
            level: int = min(4, len(h_match.group(1)))
            title_html: str = _render_inline(h_match.group(2).strip(), palette, base_dir=base_dir)
            if level == 1:
                out.append(
                    f"<h1 style='color:{palette.text_base}; margin-top:4px; margin-bottom:8px; "
                    f"border-bottom:1px solid {palette.table_border}; padding-bottom:4px;'>"
                    f"{title_html}</h1>"
                )
            elif level == 2:
                out.append(
                    f"<h2 style='color:{palette.section_header}; margin-top:14px; "
                    f"margin-bottom:6px;'>{title_html}</h2>"
                )
            else:
                out.append(
                    f"<h{level} style='color:{palette.text_base}; margin-top:10px; "
                    f"margin-bottom:4px;'>{title_html}</h{level}>"
                )
            i += 1
            continue

        # Horizontal rule
        if _HR_RE.match(stripped):
            out.append(
                f"<hr style='border:0; border-top:1px solid {palette.table_border}; "
                f"margin:10px 0;'>"
            )
            i += 1
            continue

        # Tables
        if "|" in stripped and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            headers: list[str] = _split_table_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_split_table_row(lines[i].strip()))
                i += 1
            th_html = "".join(
                f"<th align='left' style='background-color:{palette.header_bg}; "
                f"color:{palette.header_text}; border:1px solid {palette.table_border}; "
                f"padding:5px 8px;'>{_render_inline(h, palette, base_dir=base_dir)}</th>"
                for h in headers
            )
            tr_html_parts: list[str] = []
            for r_idx, row in enumerate(rows):
                row_bg: str = palette.table_alt_bg if r_idx % 2 == 1 else palette.table_bg
                cells: list[str] = row + [""] * max(0, len(headers) - len(row))
                td_html: str = "".join(
                    f"<td style='background-color:{row_bg}; "
                    f"border:1px solid {palette.table_border}; padding:5px 8px;'>"
                    f"{_render_inline(c, palette, base_dir=base_dir)}</td>"
                    for c in cells[: len(headers)]
                )
                tr_html_parts.append(f"<tr>{td_html}</tr>")
            out.append(
                f"<table width='100%' cellspacing='0' cellpadding='0' "
                f"style='border-collapse:collapse; margin:8px 0;'>"
                f"<thead><tr>{th_html}</tr></thead>"
                f"<tbody>{''.join(tr_html_parts)}</tbody></table>"
            )
            continue

        # Blockquote
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip()[1:].lstrip())
                i += 1
            q_html: str = _render_inline(
                " ".join(quote_lines), palette, base_dir=base_dir
            )
            out.append(
                f"<table width='100%' cellspacing='0' cellpadding='6' "
                f"style='margin:6px 0; border-left:3px solid {palette.accent}; "
                f"background-color:{palette.input_bg};'><tr>"
                f"<td style='color:{palette.helper_text};'>{q_html}</td>"
                f"</tr></table>"
            )
            continue

        # Unordered list
        if _LIST_UL_RE.match(stripped):
            items: list[str] = []
            while i < n:
                m: Optional[re.Match[str]] = _LIST_UL_RE.match(lines[i].strip())
                if not m:
                    break
                items.append(
                    f"<li style='margin:2px 0;'>"
                    f"{_render_inline(m.group(1), palette, base_dir=base_dir)}</li>"
                )
                i += 1
            out.append(f"<ul style='margin:4px 0 8px 18px;'>{''.join(items)}</ul>")
            continue

        # Ordered list
        if _LIST_OL_RE.match(stripped):
            items = []
            while i < n:
                m = _LIST_OL_RE.match(lines[i].strip())
                if not m:
                    break
                items.append(
                    f"<li style='margin:2px 0;'>"
                    f"{_render_inline(m.group(1), palette, base_dir=base_dir)}</li>"
                )
                i += 1
            out.append(f"<ol style='margin:4px 0 8px 18px;'>{''.join(items)}</ol>")
            continue

        # Paragraph
        para_lines: list[str] = []
        while i < n:
            cur: str = lines[i].strip()
            if (
                not cur or
                cur.startswith(("```", ":::", ">")) or
                _HEADING_RE.match(cur) or
                _ADMONITION_RE.match(cur) or
                _HR_RE.match(cur) or
                _LIST_UL_RE.match(cur) or
                _LIST_OL_RE.match(cur) or
                ("|" in cur and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1].strip()))
            ):
                break
            para_lines.append(cur)
            i += 1
        para_html = _render_inline(" ".join(para_lines), palette, base_dir=base_dir)
        out.append(f"<p style='margin:4px 0 8px 0; line-height:1.45;'>{para_html}</p>")

    return (
        f"<html><body style='color:{palette.text_base}; "
        f"font-family:{palette.font_family}; font-size:13px;'>"
        f"{''.join(out)}</body></html>"
    )
