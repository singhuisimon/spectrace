"""Extract the RICEFW object header and its requirements from a spec .docx.

Requirements can appear in two layouts, and the parser handles both:
  - a table row whose first cell is a requirement ID
  - a paragraph that starts with a requirement ID, e.g. "REQ-WF001-01: text (Priority: Must)"
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document

REQ_ID = re.compile(r"REQ-[A-Z]+\d+-\d+")
REQ_PARAGRAPH = re.compile(
    r"^(REQ-[A-Z]+\d+-\d+)\s*[:–-]\s*(.+?)(?:\s*\(Priority:\s*(\w+)\))?\s*$"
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

    for paragraph in doc.paragraphs:
        match = REQ_PARAGRAPH.match(paragraph.text.strip())
        if match:
            requirements.append(ParsedRequirement(match[1], match[2], match[3] or ""))

    if "Object ID" not in header:
        raise ValueError(f"{path.name}: no Object ID found in the header table")

    return ParsedSpec(
        object_id=header["Object ID"],
        object_type=header.get("Object Type", ""),
        title=header.get("Title", ""),
        source_file=path.name,
        requirements=requirements,
    )
