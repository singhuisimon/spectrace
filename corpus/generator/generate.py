"""Corpus generator: YAML source -> spec .docx + test script .xlsx + ground_truth.csv

Run from the repo root:
    python -m corpus.generator.generate

Everything under corpus/output/ is rebuilt on every run, so never edit the
generated documents by hand. Edit the YAML and regenerate.
"""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

import yaml
from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font

CORPUS_DIR = Path(__file__).resolve().parents[1]
SOURCE_DIR = CORPUS_DIR / "source"
OUTPUT_DIR = CORPUS_DIR / "output"

ORGANISATION = "Kestrel Bay Trading (fictional)"
TEST_COLUMNS = [
    "Object ID", "Scenario ID", "Scenario Title", "Test Case ID",
    "Test Case Title", "Requirement ID(s)", "Step No", "Action", "Expected Result",
]
GROUND_TRUTH_COLUMNS = ["defect_type", "object_id", "requirement_id", "test_case_id", "detail"]
# How the requirements are laid out in the spec: a table, one paragraph each, or one sub-heading each.
FORMATS = ["table", "paragraph", "sections"]


def clean(text: str) -> str:
    """Collapse the line breaks YAML folded text leaves behind."""
    return " ".join(str(text).split())


def all_cases(data: dict) -> list[dict]:
    return [case for scenario in data["scenarios"] for case in scenario["cases"]]


def cited_ids(case: dict) -> list[str]:
    """IDs written in the test script. Defaults to the true coverage."""
    return case["cites"] if "cites" in case else case.get("covers", [])


def validate(data: dict, source: Path) -> None:
    """Catch authoring mistakes early: a known format, and `covers` must point at real requirements."""
    spec_format = data["object"].get("format", "table")
    if spec_format not in FORMATS:
        raise ValueError(f"{source.name}: unknown format {spec_format!r}: use one of {FORMATS}")
    req_ids = {r["id"] for r in data["requirements"]}
    for case in all_cases(data):
        for req_id in case.get("covers", []):
            if req_id not in req_ids:
                raise ValueError(f"{source.name}: {case['id']} covers unknown requirement {req_id}")


# --- functional specification (.docx) ---------------------------------------

def write_spec(data: dict, path: Path) -> None:
    obj = data["object"]
    doc = Document()
    doc.add_heading(f"Functional Specification: {obj['title']}", level=0)

    header = doc.add_table(rows=0, cols=2)
    header.style = "Table Grid"
    for label, value in [
        ("Object ID", obj["id"]),
        ("Object Type", obj["type"]),
        ("Title", obj["title"]),
        ("Process Area", obj["process_area"]),
        ("Organisation", ORGANISATION),
    ]:
        cells = header.add_row().cells
        cells[0].text, cells[1].text = label, value

    doc.add_heading("1. Overview", level=1)
    doc.add_paragraph(clean(obj["overview"]))

    doc.add_heading("2. Functional Requirements", level=1)
    spec_format = obj.get("format", "table")
    if spec_format == "table":
        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        for cell, label in zip(table.rows[0].cells, ["Req ID", "Requirement", "Priority"]):
            cell.text = label
        for req in data["requirements"]:
            cells = table.add_row().cells
            cells[0].text, cells[1].text, cells[2].text = req["id"], clean(req["text"]), req["priority"]
    elif spec_format == "paragraph":
        for req in data["requirements"]:
            doc.add_paragraph(f"{req['id']}: {clean(req['text'])} (Priority: {req['priority']})")
    else:  # sections
        for req in data["requirements"]:
            doc.add_heading(req["id"], level=2)
            doc.add_paragraph(clean(req["text"]))
            doc.add_paragraph(f"Priority: {req['priority']}")

    doc.save(path)


# --- test script (.xlsx) -----------------------------------------------------

def write_tests(data: dict, path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Test Script"
    ws.append(TEST_COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for scenario in data["scenarios"]:
        for case in scenario["cases"]:
            for step_no, step in enumerate(case["steps"], start=1):
                ws.append([
                    data["object"]["id"], scenario["id"], scenario["title"],
                    case["id"], case["title"], ", ".join(cited_ids(case)),
                    step_no, clean(step["action"]), clean(step["expected"]),
                ])
    wb.save(path)


# --- ground truth -------------------------------------------------------------

def derive_ground_truth(data: dict) -> list[dict]:
    """Work out the planted defects from the YAML, so they cannot drift."""
    object_id = data["object"]["id"]
    req_ids = [r["id"] for r in data["requirements"]]
    cases = all_cases(data)
    truly_covered = {req_id for case in cases for req_id in case.get("covers", [])}
    rows: list[dict] = []

    def add(defect_type: str, requirement_id: str = "", test_case_id: str = "", detail: str = "") -> None:
        rows.append({
            "defect_type": defect_type, "object_id": object_id,
            "requirement_id": requirement_id, "test_case_id": test_case_id, "detail": detail,
        })

    for req_id in req_ids:
        if req_id not in truly_covered:
            add("uncovered_requirement", requirement_id=req_id, detail="No test case covers this requirement")

    for case in cases:
        for req_id in cited_ids(case):
            if req_id not in req_ids:
                add("orphan_test", req_id, case["id"], "Test cites a requirement ID that does not exist")
        for req_id in case.get("covers", []):
            if req_id not in cited_ids(case):
                add("implicit_link", req_id, case["id"], "Test covers the requirement but does not cite its ID")
        for item in case.get("inconsistent_with", []):
            add("inconsistency", item["requirement"], case["id"], clean(item["detail"]))
    return rows


def main() -> None:
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    (OUTPUT_DIR / "specs").mkdir(parents=True)
    (OUTPUT_DIR / "tests").mkdir(parents=True)

    ground_truth: list[dict] = []
    sources = sorted(SOURCE_DIR.glob("*.yaml"))
    for source in sources:
        data = yaml.safe_load(source.read_text(encoding="utf-8"))
        validate(data, source)
        object_id = data["object"]["id"]
        write_spec(data, OUTPUT_DIR / "specs" / f"FS_{object_id}.docx")
        write_tests(data, OUTPUT_DIR / "tests" / f"TS_{object_id}.xlsx")
        ground_truth.extend(derive_ground_truth(data))

    with open(OUTPUT_DIR / "ground_truth.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=GROUND_TRUTH_COLUMNS)
        writer.writeheader()
        writer.writerows(ground_truth)

    print(f"Generated {len(sources)} objects and {len(ground_truth)} planted defects in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
