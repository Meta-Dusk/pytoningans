"""Data models and legacy-text conversion helpers for revamped Hint Popups."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_TRAILING_COUNT_RE: re.Pattern[str] = re.compile(r"\s*\(\d+\)\s*$")
_TIP_PREFIXES: tuple[str, ...] = ("tip:", "note:", "hint:", "- ", "• ", "* ")


@dataclass(frozen=True, slots=True, kw_only=True)
class HintSpec:
    """Structured content displayed inside a `HintPopup`."""

    title: str
    summary: str
    tips: tuple[str, ...] = ()
    shortcuts: tuple[str, ...] = ()
    category: str = "Tip"
    help_topic: Optional[str] = None


def clean_hint_title(raw_label: str, *, fallback: str = "Tip") -> str:
    """Strips trailing colons, whitespace, and dynamic count suffixes like ` (0)`."""
    cleaned: str = raw_label.strip().rstrip(":").strip()
    cleaned = _TRAILING_COUNT_RE.sub("", cleaned)
    cleaned = cleaned.rstrip(":").strip()
    return cleaned or fallback


def hint_spec_from_text(
    title: str,
    raw_text: str,
    *,
    category: str = "Tip",
    shortcuts: tuple[str, ...] = (),
    help_topic: Optional[str] = None,
) -> HintSpec:
    """Builds a structured `HintSpec` from plain or multi-line tooltip text."""
    summary_parts: list[str] = []
    tips: list[str] = []

    for raw_line in raw_text.splitlines():
        line: str = raw_line.strip()
        if not line:
            continue
        low: str = line.lower()
        matched_prefix: Optional[str] = None
        for prefix in _TIP_PREFIXES:
            if low.startswith(prefix):
                matched_prefix = prefix
                break
        if matched_prefix is not None:
            tip_text: str = line[len(matched_prefix):].strip()
            if tip_text:
                tips.append(tip_text)
        else:
            summary_parts.append(line)

    summary: str = "\n".join(summary_parts).strip()
    if not summary and tips:
        summary = tips.pop(0)

    return HintSpec(
        title=clean_hint_title(title),
        summary=summary or "No additional details available.",
        tips=tuple(tips),
        shortcuts=shortcuts,
        category=category.strip() or "Tip",
        help_topic=help_topic,
    )
