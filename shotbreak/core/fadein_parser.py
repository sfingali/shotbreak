"""Fade In (.fadein) parser — integrates open-fdx-toolkit with XML fallback.

Real Fade In Pro ``.fadein`` files are binary OSF ZIP archives containing
``document.xml`` (parsed by ``open-fdx-toolkit``'s ``fadein_parser``).
Plain-XML ``<document type="Fade In Pro"><content>...`` output produced by
``shotbreak.core.exporters.export_fadein`` is also supported.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import fadein_parser as _toolkit_fadein
from fadein_parser import parse_fadein_bytes

from shotbreak.core.fountain_parser import _parse_slugline as fountain_parse_slugline
from shotbreak.core.models import ParsedScene

__all__ = ["parse_fadein", "parse_fadein_bytes", "parse_file"]

# Fade In XML fallback paragraph types
SCENE_HEADING = "scene heading"
CHARACTER = "character"
DIALOGUE = "dialogue"
ACTION = "action"
TRANSITION = "transition"
PARENTHETICAL = "parenthetical"


def _get_text(el: ET.Element) -> str:
    """Join text from all <text> child runs."""
    return "".join("".join(t.itertext()) for t in el.findall("text")).strip()


def _detect_narrative(slugline: str) -> str | None:
    upper = slugline.upper()
    if "FLASHBACK" in upper:
        return "flashback"
    if "FLASH FORWARD" in upper:
        return "flashforward"
    if "DREAM" in upper:
        return "dream"
    if "MEMORY" in upper:
        return "memory"
    return None


def parse_fadein(text: str) -> list[ParsedScene]:
    """Parse Fade In XML text (OSF document.xml or Shotbreak Fade In XML) into scenes."""
    upper_text = text.upper()
    if "<!DOCTYPE" in upper_text or "<!ENTITY" in upper_text:
        raise ValueError(
            "Fade In XML containing DOCTYPE or ENTITY declarations is not allowed for security reasons"
        )

    root = ET.fromstring(text)

    # OSF document.xml format (<document><paragraphs><para>...): delegate to open-fdx-toolkit
    if root.find("paragraphs") is not None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("document.xml", text.encode("utf-8"))
        return _toolkit_fadein.parse_fadein_bytes(buf.getvalue())

    # Shotbreak export_fadein XML format (<document type="Fade In Pro"><content><paragraph>...)
    content = root.find("content")
    if content is None:
        return []

    paragraphs = content.findall("paragraph")
    scenes: list[ParsedScene] = []
    current: ParsedScene | None = None
    characters: list[str] = []
    body_lines: list[str] = []
    auto_num: int = 0

    for para in paragraphs:
        ptype = (para.get("type") or "").lower()
        para_text = _get_text(para)
        if not para_text:
            continue

        if ptype == SCENE_HEADING:
            if current is not None:
                current.characters = list(dict.fromkeys(characters))
                current.body_lines = body_lines.copy()
                current.page_eighths = max(1, round(len(body_lines) / (55 / 8)))
                scenes.append(current)

            scene_num = (para.get("number") or "").strip()
            parsed = fountain_parse_slugline(para_text)
            auto_num += 1
            current = ParsedScene(
                scene_number=scene_num or str(auto_num),
                scene_number_source="script" if scene_num else "auto",
                slugline=para_text,
                interior_exterior=parsed["interior_exterior"],
                location=parsed["location"],
                set_name=parsed["set_name"],
                time_of_day=parsed["time_of_day"],
                narrative_position_hint=_detect_narrative(para_text),
            )
            characters = []
            body_lines = []

        elif current is not None and ptype in (
            CHARACTER,
            DIALOGUE,
            ACTION,
            TRANSITION,
            PARENTHETICAL,
        ):
            body_lines.append(para_text)
            if ptype == CHARACTER:
                characters.append(para_text)

    if current is not None:
        current.characters = list(dict.fromkeys(characters))
        current.body_lines = body_lines.copy()
        current.page_eighths = max(1, round(len(body_lines) / (55 / 8)))
        scenes.append(current)

    return scenes


def parse_file(path: str | Path) -> list[ParsedScene]:
    """Parse a Fade In file (.fadein ZIP archive or XML) from disk."""
    raw_bytes = Path(path).read_bytes()
    if zipfile.is_zipfile(io.BytesIO(raw_bytes)):
        return parse_fadein_bytes(raw_bytes)
    return parse_fadein(raw_bytes.decode("utf-8"))
