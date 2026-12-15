"""Offline contract check for tracked relative Markdown links (universal-asset-discovery#2506)."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(
    r"(!?\[(?:[^\[\]`]|`[^`]*`)*\]\(\s*(?:<([^<>\n]+)>|([^)\s]+))(?:\s+\"[^\"]*\")?\s*\))"
    r"|(`[^`]*`)"
)
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _tracked_markdown_files() -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "*.md"], text=True
    )
    return [line for line in out.splitlines() if line]


def _relative_targets(text: str):
    opener = None
    for lineno, line in enumerate(text.splitlines(), 1):
        fm = FENCE.match(line)
        if opener is not None:
            if fm and fm.group(1).startswith(opener) and not fm.group(2).strip():
                opener = None
            continue
        if fm and (fm.group(1)[0] != "`" or "`" not in fm.group(2)):
            opener = fm.group(1)
            continue
        for m in LINK.finditer(line):
            if m.group(4) is not None:
                continue
            target = m.group(2) if m.group(2) is not None else m.group(3)
            if not target or target.startswith("#") or SCHEME.match(target) or target.startswith("//"):
                continue
            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if path_part:
                yield lineno, target, path_part


def test_all_tracked_relative_markdown_links_resolve() -> None:
    root = ROOT.resolve()
    missing: list[str] = []
    checked = 0
    for rel_path in _tracked_markdown_files():
        source = root / rel_path
        for lineno, target, path_part in _relative_targets(source.read_text(encoding="utf-8")):
            checked += 1
            resolved = (source.parent / path_part).resolve()
            try:
                resolved.relative_to(root)
            except ValueError:
                missing.append(f"{rel_path}:{lineno}: escapes repository: {target}")
                continue
            if not resolved.exists():
                missing.append(f"{rel_path}:{lineno}: missing target: {target}")
    assert checked >= 2000, f"expected >= 2000 relative links, checked {checked}"
    assert not missing, "broken relative Markdown links:\n" + "\n".join(missing)
