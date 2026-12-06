"""Final Draft XML (.fdx) parser — delegates to open-fdx-toolkit.

Kept as a thin compatibility wrapper for callers importing from
``shotbreak.core.fdx_parser``.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from fdx_parser import (
    DualDialoguePair,
    ParsedParagraph,
    ParsedScene,
    ScriptNote,
    _detect_narrative,
    _estimate_page_eighths,
    _parse_slugline,
    parse_fdx,
    parse_file,
)

__all__ = [
    "DualDialoguePair",
    "ParsedParagraph",
    "ParsedScene",
    "ScriptNote",
    "_detect_narrative",
    "_estimate_page_eighths",
    "_get_text",
    "_is_character_cue",
    "_parse_slugline",
    "parse_fdx",
    "parse_file",
]


def _is_character_cue(line: str) -> bool:
    """FDX Character paragraphs are always character names."""
    stripped = line.strip()
    return bool(stripped) and len(stripped) < 50 and not stripped.startswith("(")


def _get_text(el: ET.Element) -> str:
    """Join all <Text> children into a single string."""
    return "".join(t.text or "" for t in el.findall("Text"))


def parse_file_path(path: str | Path) -> list[ParsedScene]:
    """Alias for parse_file accepting str or Path."""
    return parse_file(path)
