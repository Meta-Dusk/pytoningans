"""Privacy-safe program alias presets and `<g>` group-tag editing helpers."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Optional

_OPEN_TAG = "<g>"
_CLOSE_TAG = "</g>"
_STRIP_TAGS_RE: re.Pattern[str] = re.compile(
    r"</?(?:g|nobr)>", re.IGNORECASE
)
_WRAPPED_PAIR_RE: re.Pattern[str] = re.compile(
    r"^<g>(.*)</g>$", re.DOTALL | re.IGNORECASE
)


@dataclass(frozen=True, slots=True, kw_only=True)
class AppAliasPreset:
    """Offline preset of privacy-safe window title keywords for a program."""

    name: str
    category: str
    aliases: tuple[str, ...]
    description: str = ""


PROGRAM_ALIAS_PRESETS: tuple[AppAliasPreset, ...] = (
    # Coding & Editors
    AppAliasPreset(
        name="Visual Studio Code",
        category="Coding and Editors",
        aliases=("visual studio code", "vscode", "code.exe"),
        description="Matches VS Code editor windows.",
    ),
    AppAliasPreset(
        name="Visual Studio",
        category="Coding and Editors",
        aliases=("microsoft visual studio", "devenv"),
        description="Matches Microsoft Visual Studio IDE windows.",
    ),
    AppAliasPreset(
        name="PyCharm / JetBrains",
        category="Coding and Editors",
        aliases=("pycharm", "intellij", "webstorm", "rider"),
        description="Matches JetBrains IDE windows.",
    ),
    AppAliasPreset(
        name="Notepad / Notepad++",
        category="Coding and Editors",
        aliases=("notepad++", "notepad"),
        description="Matches text editor windows.",
    ),
    AppAliasPreset(
        name="Terminal / PowerShell",
        category="Coding and Editors",
        aliases=("windows terminal", "powershell", "cmd.exe", "command prompt"),
        description="Matches command-line terminal windows.",
    ),
    AppAliasPreset(
        name="GitHub Desktop",
        category="Coding and Editors",
        aliases=("github desktop",),
        description="Matches GitHub Desktop windows.",
    ),
    # Web Browsers
    AppAliasPreset(
        name="Google Chrome",
        category="Web Browsers",
        aliases=("google chrome", "chrome"),
    ),
    AppAliasPreset(
        name="Mozilla Firefox",
        category="Web Browsers",
        aliases=("mozilla firefox", "firefox"),
    ),
    AppAliasPreset(
        name="Microsoft Edge",
        category="Web Browsers",
        aliases=("microsoft edge", "msedge"),
    ),
    AppAliasPreset(
        name="Brave Browser",
        category="Web Browsers",
        aliases=("brave",),
    ),
    # Chat & Gaming
    AppAliasPreset(
        name="Discord",
        category="Chat and Gaming",
        aliases=("discord",),
    ),
    AppAliasPreset(
        name="Slack",
        category="Chat and Gaming",
        aliases=("slack",),
    ),
    AppAliasPreset(
        name="Steam",
        category="Chat and Gaming",
        aliases=("steam",),
    ),
    AppAliasPreset(
        name="Minecraft",
        category="Chat and Gaming",
        aliases=("minecraft",),
    ),
    AppAliasPreset(
        name="Roblox",
        category="Chat and Gaming",
        aliases=("roblox",),
    ),
    # Art & Media
    AppAliasPreset(
        name="Aseprite",
        category="Art and Media",
        aliases=("aseprite",),
    ),
    AppAliasPreset(
        name="Photoshop",
        category="Art and Media",
        aliases=("adobe photoshop", "photoshop"),
    ),
    AppAliasPreset(
        name="Clip Studio Paint",
        category="Art and Media",
        aliases=("clip studio paint", "clip studio"),
    ),
    AppAliasPreset(
        name="Krita",
        category="Art and Media",
        aliases=("krita",),
    ),
    AppAliasPreset(
        name="GIMP",
        category="Art and Media",
        aliases=("gimp",),
    ),
    AppAliasPreset(
        name="Blender",
        category="Art and Media",
        aliases=("blender",),
    ),
    AppAliasPreset(
        name="OBS Studio",
        category="Art and Media",
        aliases=("obs studio", "obs64"),
    ),
    AppAliasPreset(
        name="Spotify",
        category="Art and Media",
        aliases=("spotify",),
    ),
    AppAliasPreset(
        name="YouTube",
        category="Art and Media",
        aliases=("youtube",),
    ),
    AppAliasPreset(
        name="Twitch",
        category="Art and Media",
        aliases=("twitch",),
    ),
    # Productivity
    AppAliasPreset(
        name="Microsoft Word",
        category="Productivity",
        aliases=("microsoft word", "winword"),
    ),
    AppAliasPreset(
        name="Microsoft Excel",
        category="Productivity",
        aliases=("microsoft excel", "excel"),
    ),
    AppAliasPreset(
        name="Notion",
        category="Productivity",
        aliases=("notion",),
    ),
    AppAliasPreset(
        name="Obsidian",
        category="Productivity",
        aliases=("obsidian",),
    ),
)

QUICK_KAOMOJI_SNIPPETS: tuple[tuple[str, str], ...] = (
    ("Happy", "(◕‿◕)"),
    ("Sparkle", "✧(｡•̀ᴗ-)✧"),
    ("Wave", "(・∀・)/"),
    ("Shrug", r"¯\_(ツ)_/¯"),
    ("Sleepy", "(-_-) zzZ"),
    ("Table Flip", "(╯°□°)╯︵ ┻━┻"),
    ("Cat", "(=^･ω･^=)"),
)


def get_preset_categories() -> list[str]:
    """Returns ordered unique preset category names."""
    seen: set[str] = set()
    categories: list[str] = []
    for preset in PROGRAM_ALIAS_PRESETS:
        if preset.category not in seen:
            seen.add(preset.category)
            categories.append(preset.category)
    return categories


def get_presets_for_category(category: str) -> list[AppAliasPreset]:
    """Returns all alias presets belonging to `category`."""
    return [p for p in PROGRAM_ALIAS_PRESETS if p.category == category]


def merge_window_aliases(existing_csv: str, new_aliases: Sequence[str]) -> str:
    """Merges comma-separated window match aliases without case-insensitive duplicates."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in existing_csv.split(","):
        cleaned: str = raw.strip()
        key: str = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    for raw in new_aliases:
        cleaned = raw.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return ", ".join(result)


def toggle_group_tag(text: str, start: int, end: int) -> tuple[str, int, int]:
    """
    Wraps or unwraps `<g>...</g>` around `[start, end]` in `text`.
    Returns `(new_text, new_sel_start, new_sel_end)`.
    """
    n: int = len(text)
    s: int = max(0, min(start, end, n))
    e: int = max(s, min(max(start, end), n))

    if s == e:
        inserted: str = f"{_OPEN_TAG}{_CLOSE_TAG}"
        new_text: str = f"{text[:s]}{inserted}{text[e:]}"
        cursor_pos: int = s + len(_OPEN_TAG)
        return new_text, cursor_pos, cursor_pos

    selected: str = text[s:e]

    # Case 1: Selection itself is "<g>...</g>"
    match: Optional[re.Match[str]] = _WRAPPED_PAIR_RE.match(selected)
    if match:
        inner: str = match.group(1)
        new_text = f"{text[:s]}{inner}{text[e:]}"
        return new_text, s, s + len(inner)

    # Case 2: Selection is directly surrounded by "<g>" and "</g>"
    before: str = text[max(0, s - len(_OPEN_TAG)) : s].lower()
    after: str = text[e : e + len(_CLOSE_TAG)].lower()
    if before == _OPEN_TAG and after == _CLOSE_TAG:
        new_text = f"{text[: s - len(_OPEN_TAG)]}{selected}{text[e + len(_CLOSE_TAG) :]}"
        new_s: int = s - len(_OPEN_TAG)
        return new_text, new_s, new_s + len(selected)

    # Case 3: Wrap selection in "<g>...</g>"
    wrapped: str = f"{_OPEN_TAG}{selected}{_CLOSE_TAG}"
    new_text = f"{text[:s]}{wrapped}{text[e:]}"
    return new_text, s, s + len(wrapped)


def strip_group_tags(text: str, start: int, end: int) -> tuple[str, int, int]:
    """
    Removes `<g>...</g>` and `<nobr>...</nobr>` tags from the selection,
    or from the whole string if there is no selection.
    """
    n: int = len(text)
    s: int = max(0, min(start, end, n))
    e: int = max(s, min(max(start, end), n))

    if s == e:
        cleaned: str = _STRIP_TAGS_RE.sub("", text)
        pos: int = min(s, len(cleaned))
        return cleaned, pos, pos

    selected: str = text[s:e]
    cleaned_sel: str = _STRIP_TAGS_RE.sub("", selected)
    new_text: str = f"{text[:s]}{cleaned_sel}{text[e:]}"
    return new_text, s, s + len(cleaned_sel)
