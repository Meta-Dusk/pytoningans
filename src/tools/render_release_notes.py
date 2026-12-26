"""
Smart Multi-PR Release Notes Compiler
=====================================
Collects all pull requests merged since the previous published release tag,
parses both the three-section changelog format (`## New Stuff`, `## Bug Fixes`,
`## Tweaks and Such`) and the repository's `.github/pull_request_template.md`,
and renders `.github/RELEASE_TEMPLATE.md` with deduplicated bullets and `(#N)`
PR references.
"""
from __future__ import annotations

import argparse, json, os, re, subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

CANONICAL_SECTIONS: tuple[str, ...] = (
    "New Stuff",
    "Bug Fixes",
    "Tweaks and Such",
)

_SECTION_ALIASES: dict[str, str] = {
    "new stuff": "New Stuff",
    "new features": "New Stuff",
    "features": "New Stuff",
    "added": "New Stuff",
    "bug fixes": "Bug Fixes",
    "bugfixes": "Bug Fixes",
    "fixes": "Bug Fixes",
    "fixed": "Bug Fixes",
    "tweaks and such": "Tweaks and Such",
    "tweaks & such": "Tweaks and Such",
    "tweaks": "Tweaks and Such",
    "changes": "Tweaks and Such",
    "improvements": "Tweaks and Such",
    "refactors": "Tweaks and Such",
    "chores": "Tweaks and Such",
    "documentation": "Tweaks and Such",
}

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
_BULLET_RE = re.compile(r"^\s*[-*•]\s+(.*\S)\s*$")
_CHECKED_BOX_RE = re.compile(r"^\s*[-*]\s+\[[xX]\]\s+(.+?)\s*$")
_MERGE_PR_RE = re.compile(r"Merge pull request #(\d+)\b")
_SQUASH_PR_RE = re.compile(r"\(#(\d+)\)\s*$")
_PR_REF_SUFFIX_RE = re.compile(r"\(#\d+\)\s*$")


@dataclass(frozen=True, slots=True, kw_only=True)
class PullRequestInfo:
    """Minimal PR metadata used to compile release notes."""

    number: int
    title: str
    body: str = ""
    labels: tuple[str, ...] = ()


def _strip_comments(text: str) -> str:
    return _HTML_COMMENT_RE.sub("", text)


def _append_pr_ref(line: str, pr_number: int) -> str:
    cleaned: str = line.strip()
    if pr_number <= 0:
        return cleaned
    if _PR_REF_SUFFIX_RE.search(cleaned):
        return cleaned
    return f"{cleaned} (#{pr_number})"


def _split_sections(body: str) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    current_heading: str = ""
    current_lines: list[str] = []

    for raw_line in body.splitlines():
        m: Optional[re.Match[str]] = _HEADING_RE.match(raw_line)
        if m is not None:
            if current_heading or current_lines:
                sections.append((current_heading, current_lines))
            current_heading = m.group(2).strip()
            current_lines = []
        else:
            current_lines.append(raw_line)

    if current_heading or current_lines:
        sections.append((current_heading, current_lines))
    return sections


def _extract_bullets(lines: Sequence[str]) -> list[str]:
    bullets: list[str] = []
    for line in lines:
        m: Optional[re.Match[str]] = _BULLET_RE.match(line)
        if m is not None:
            text: str = m.group(1).strip()
            # Ignore empty template placeholder bullets
            if text and not text.startswith("[ ]") and not text.startswith("[x]"):
                bullets.append(text)
    return bullets


def _classify_pr_template_section(type_lines: Sequence[str]) -> str:
    checked_labels: list[str] = []
    for line in type_lines:
        m: Optional[re.Match[str]] = _CHECKED_BOX_RE.match(line)
        if m is not None:
            checked_labels.append(m.group(1).lower())

    has_bug: bool = any("bug fix" in lbl for lbl in checked_labels)
    has_feat: bool = any("new feature" in lbl for lbl in checked_labels)
    if has_bug and not has_feat and len(checked_labels) == 1:
        return "Bug Fixes"
    if has_feat and not has_bug and len(checked_labels) == 1:
        return "New Stuff"
    return "Tweaks and Such"


def parse_pr_changelog(
    pr_number: int,
    title: str,
    body: str,
    labels: Sequence[str] = (),
) -> dict[str, list[str]]:
    """
    Extracts changelog entries grouped into canonical sections (`New Stuff`,
    `Bug Fixes`, `Tweaks and Such`) from a PR body.
    Supports both explicit 3-section changelogs and `.github/pull_request_template.md`.
    """
    lower_labels: set[str] = {lbl.strip().lower() for lbl in labels}
    if "skip-changelog" in lower_labels:
        return {}
    if body and "<!-- skip-changelog -->" in body.lower():
        return {}

    cleaned_body: str = _strip_comments(body or "")
    sections: list[tuple[str, list[str]]] = _split_sections(cleaned_body)
    grouped: dict[str, list[str]] = {}

    # 1. Explicit 3-header changelog sections
    for heading, lines in sections:
        canonical: Optional[str] = _SECTION_ALIASES.get(heading.strip().lower())
        if canonical is None:
            continue
        bullets: list[str] = _extract_bullets(lines)
        if bullets:
            target: list[str] = grouped.setdefault(canonical, [])
            for item in bullets:
                target.append(_append_pr_ref(item, pr_number))

    if grouped:
        return grouped

    # 2. `.github/pull_request_template.md` (`## Summary` + `## Type of Change`)
    summary_lines: list[str] = []
    type_lines: list[str] = []
    for heading, lines in sections:
        h_low: str = heading.strip().lower()
        if h_low == "summary":
            summary_lines = lines
        elif h_low == "type of change":
            type_lines = lines

    if summary_lines:
        summary_bullets = _extract_bullets(summary_lines)
        if not summary_bullets:
            summary_bullets = [
                ln.strip() for ln in summary_lines if ln.strip()
            ]
        if summary_bullets:
            target_sec = _classify_pr_template_section(type_lines)
            grouped[target_sec] = [
                _append_pr_ref(item, pr_number) for item in summary_bullets
            ]
            return grouped

    # 3. Fallback: PR title under Tweaks and Such
    clean_title: str = (title or "").strip()
    if clean_title:
        return {"Tweaks and Such": [_append_pr_ref(clean_title, pr_number)]}
    return {}


def compile_release_changelog(prs: Sequence[PullRequestInfo]) -> str:
    """Consolidates changelog entries across multiple PRs in canonical section order."""
    merged: dict[str, list[str]] = {sec: [] for sec in CANONICAL_SECTIONS}
    seen: dict[str, set[str]] = {sec: set() for sec in CANONICAL_SECTIONS}

    for pr in prs:
        parsed: dict[str, list[str]] = parse_pr_changelog(
            pr.number, pr.title, pr.body, pr.labels
        )
        for sec in CANONICAL_SECTIONS:
            for item in parsed.get(sec, ()):
                norm: str = item.strip().lower()
                if not norm or norm in seen[sec]:
                    continue
                seen[sec].add(norm)
                merged[sec].append(item)

    blocks: list[str] = []
    for sec in CANONICAL_SECTIONS:
        items = merged[sec]
        if not items:
            continue
        lines: list[str] = [f"## {sec}", ""] + [f"- {it}" for it in items]
        blocks.append("\n".join(lines))

    return "\n\n".join(blocks).strip()


def render_template(
    template_text: str, *, version: str, tag: str, pr_notes: str
) -> str:
    """Renders `.github/RELEASE_TEMPLATE.md` with version, tag, and PR notes."""
    effective_notes: str = pr_notes.strip() or "<!-- Paste PR changelog here -->"
    return (
        template_text.replace("{{VERSION}}", version)
        .replace("{{TAG}}", tag)
        .replace("{{PR_NOTES}}", effective_notes)
    )


def _run_cmd(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return proc.returncode, (proc.stdout or "").strip()
    except Exception:
        return 1, ""


def _find_previous_tag(current_tag: str) -> str:
    rc, out = _run_cmd(
        ["gh", "release", "list", "--exclude-drafts", "--limit", "20", "--json", "tagName"]
    )
    if rc == 0 and out:
        try:
            releases = json.loads(out)
            for rel in releases:
                t = str(rel.get("tagName") or "").strip()
                if t and t != current_tag:
                    return t
        except Exception:
            pass

    rc, out = _run_cmd(["git", "tag", "--sort=-v:refname"])
    if rc == 0 and out:
        for line in out.splitlines():
            t = line.strip()
            if t and t != current_tag:
                return t
    return ""


def _collect_pr_numbers(prev_tag: str, repo: str, head_sha: str) -> list[int]:
    numbers: list[int] = []
    seen: set[int] = set()

    def _add(num: int) -> None:
        if num > 0 and num not in seen:
            seen.add(num)
            numbers.append(num)

    git_range: str = f"{prev_tag}..HEAD" if prev_tag else "HEAD"
    rc, log_out = _run_cmd(["git", "log", "--format=%s", git_range])
    if rc == 0 and log_out:
        for subject in log_out.splitlines():
            m: Optional[re.Match[str]] = (
                _MERGE_PR_RE.search(subject) or
                _SQUASH_PR_RE.search(subject)
            )
            if m is not None:
                _add(int(m.group(1)))

    if repo and head_sha:
        rc, api_out = _run_cmd(
            ["gh", "api", f"repos/{repo}/commits/{head_sha}/pulls", "--jq", ".[].number"]
        )
        if rc == 0 and api_out:
            for line in api_out.splitlines():
                raw: str = line.strip()
                if raw.isdigit():
                    _add(int(raw))

    return numbers


def _fetch_pr_info(repo: str, number: int) -> PullRequestInfo | None:
    rc, out = _run_cmd(["gh", "api", f"repos/{repo}/pulls/{number}"])
    if rc != 0 or not out:
        return None
    try:
        data = json.loads(out)
        labels: tuple[str, ...] = tuple(
            str(lbl.get("name") or "")
            for lbl in (data.get("labels") or [])
            if isinstance(lbl, dict)
        )
        return PullRequestInfo(
            number=number,
            title=str(data.get("title") or ""),
            body=str(data.get("body") or ""),
            labels=labels,
        )
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile multi-PR release notes.")
    parser.add_argument("--version", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--template", default=".github/RELEASE_TEMPLATE.md")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    repo: str = os.environ.get("GITHUB_REPOSITORY", "").strip()
    head_sha: str = os.environ.get("GITHUB_SHA", "").strip()

    prev_tag: str = _find_previous_tag(args.tag)
    pr_numbers: list[int] = _collect_pr_numbers(prev_tag, repo, head_sha)
    prs: list[PullRequestInfo] = []
    if repo:
        for num in pr_numbers:
            info = _fetch_pr_info(repo, num)
            if info is not None:
                prs.append(info)

    pr_notes: str = compile_release_changelog(prs) if prs else ""
    template_text: str = Path(args.template).read_text(encoding="utf-8")
    rendered: str = render_template(
        template_text, version=args.version, tag=args.tag, pr_notes=pr_notes
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(
        f"Rendered release notes for {args.tag} "
        f"(prev={prev_tag or 'none'}, prs={pr_numbers})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
