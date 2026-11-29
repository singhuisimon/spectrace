"""Extract the RICEFW object header and its requirements from a spec .docx.

Requirements can appear in three layouts, and the parser handles all of them:
  - table:     a table row whose first cell is a requirement ID
  - paragraph: a paragraph that starts with a requirement ID,
               e.g. "REQ-WF001-01: text (Priority: Must)"
  - sections:  a heading that contains a requirement ID, followed by one or
               more paragraphs of text and a line "Priority: Must"

A requirement ID that appears twice, or that has no text, is an error in the
specification. The parser stops with a message naming the file and the ID.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document

REQ_ID = re.compile(r"REQ-[A-Z]+\d+-\d+")
REQ_PARAGRAPH = re.compile(
    r"^(REQ-[A-Z]+\d+-\d+)\s*[:–-]\s*(.*?)(?:\s*\(Priority:\s*(\w+)\))?\s*$"
)
HEADER_LABELS = {"Object ID", "Object Type", "Title"}


@dataclass
class ParsedRequirement:
    id: str
    text: str
    priority: str = ""


@dataclass
class ParsedSpec:
    object_id: str
    object_type: str
    title: str
    source_file: str
    requirements: list[ParsedRequirement] = field(default_factory=list)


def parse_spec(path: Path) -> ParsedSpec:
    doc = Document(str(path))
    header: dict[str, str] = {}
    requirements: list[ParsedRequirement] = []

    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if len(cells) == 2 and cells[0] in HEADER_LABELS:
                header[cells[0]] = cells[1]
            elif len(cells) >= 2 and REQ_ID.fullmatch(cells[0]):
                priority = cells[2] if len(cells) > 2 else ""
                requirements.append(ParsedRequirement(cells[0], cells[1], priority))

    section = None  # sections layout: the requirement whose heading we are under
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if paragraph.style.name.startswith("Heading"):
            # A heading with a requirement ID starts a section; any other heading ends it.
            match = REQ_ID.search(text)
            section = ParsedRequirement(match[0], "") if match else None
            if section:
                requirements.append(section)
        elif section:
            if text.startswith("Priority:"):
                section.priority = text.removeprefix("Priority:").strip()
            else:
                section.text = f"{section.text} {text}".strip()
        else:
            match = REQ_PARAGRAPH.match(text)
            if match:
                requirements.append(ParsedRequirement(match[1], match[2], match[3] or ""))

    if not header.get("Object ID"):
        raise ValueError(f"{path.name}: no Object ID found in the header table")
    seen = set()
    for req in requirements:
        if not req.text:
            raise ValueError(f"{path.name}: requirement {req.id} has no text")
        if req.id in seen:
            raise ValueError(f"{path.name}: requirement {req.id} appears more than once")
        seen.add(req.id)

    return ParsedSpec(
        object_id=header["Object ID"],
        object_type=header.get("Object Type", ""),
        title=header.get("Title", ""),
        source_file=path.name,
        requirements=requirements,
    )
