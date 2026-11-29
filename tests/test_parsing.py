"""Parser checks on documents built by hand in a temporary folder.
The corpus generator is not used, so the parsers are tested independently of it.
Run from the repo root:  pytest
"""
import pytest
from docx import Document
from openpyxl import Workbook

from backend.app import pipeline
from backend.app.parsing.spec_docx import parse_spec
from backend.app.parsing.tests_xlsx import parse_test_script

COLUMNS = [
    "Object ID", "Scenario ID", "Scenario Title", "Test Case ID",
    "Test Case Title", "Requirement ID(s)", "Step No", "Action", "Expected Result",
]


# --- helpers: specifications -----------------------------------------------

def spec_with_header(object_id="ABC-P2P-001"):
    """A new document holding only the header table. Pass None to leave the Object ID row out."""
    doc = Document()
    table = doc.add_table(rows=0, cols=2)
    rows = [("Object Type", "Enhancement"), ("Title", "Demo object")]
    if object_id is not None:
        rows.insert(0, ("Object ID", object_id))
    for label, value in rows:
        cells = table.add_row().cells
        cells[0].text, cells[1].text = label, value
    return doc


def add_requirement_table(doc, rows):
    table = doc.add_table(rows=0, cols=3)
    for row in [("Req ID", "Requirement", "Priority")] + rows:
        for cell, value in zip(table.add_row().cells, row):
            cell.text = value


def save(doc, folder, name="spec.docx"):
    doc.save(folder / name)
    return folder / name


def as_tuples(spec):
    return [(req.id, req.text, req.priority) for req in spec.requirements]


# --- helpers: test scripts ---------------------------------------------------

def step_row(case_id="TC-ABC001-01", cited="REQ-ABC001-01", step_no=1):
    """One row of a test script, as a dict from column name to value."""
    return {
        "Object ID": "ABC-P2P-001", "Scenario ID": "TS-ABC001-01", "Scenario Title": "Demo scenario",
        "Test Case ID": case_id, "Test Case Title": f"Title of {case_id}", "Requirement ID(s)": cited,
        "Step No": step_no, "Action": f"Action {step_no}", "Expected Result": f"Result {step_no}",
    }


def save_script(folder, rows, columns=COLUMNS):
    """Write the rows under the given columns, in the given order. An empty dict makes a blank row."""
    wb = Workbook()
    ws = wb.active
    ws.append(columns)
    for row in rows:
        ws.append([row.get(column) for column in columns])
    wb.save(folder / "script.xlsx")
    return folder / "script.xlsx"


# --- the three specification layouts ----------------------------------------

def test_spec_table_layout(tmp_path):
    doc = spec_with_header()
    add_requirement_table(doc, [
        ("REQ-ABC001-01", "The system shall do one thing.", "Must"),
        ("REQ-ABC001-02", "The system shall do another thing.", "Should"),
    ])
    spec = parse_spec(save(doc, tmp_path))
    assert (spec.object_id, spec.object_type, spec.title) == ("ABC-P2P-001", "Enhancement", "Demo object")
    assert as_tuples(spec) == [
        ("REQ-ABC001-01", "The system shall do one thing.", "Must"),
        ("REQ-ABC001-02", "The system shall do another thing.", "Should"),
    ]


def test_spec_paragraph_layout(tmp_path):
    doc = spec_with_header()
    doc.add_heading("2. Functional Requirements", level=1)
    doc.add_paragraph("REQ-ABC001-01: The system shall do one thing. (Priority: Must)")
    doc.add_paragraph("REQ-ABC001-02: The system shall do another thing.")   # no priority given
    doc.add_paragraph("This sentence mentions REQ-ABC001-01 but is not a requirement.")
    assert as_tuples(parse_spec(save(doc, tmp_path))) == [
        ("REQ-ABC001-01", "The system shall do one thing.", "Must"),
        ("REQ-ABC001-02", "The system shall do another thing.", ""),
    ]


def test_spec_sections_layout(tmp_path):
    doc = spec_with_header()
    doc.add_heading("2. Functional Requirements", level=1)
    doc.add_heading("REQ-ABC001-01", level=2)
    doc.add_paragraph("The system shall do one thing.")
    doc.add_paragraph("Priority: Must")
    doc.add_heading("2.2 REQ-ABC001-02 Second rule", level=2)   # the ID is only part of the heading
    doc.add_paragraph("The system shall do another thing.")
    doc.add_paragraph("It shall also log it.")                   # text over two paragraphs
    doc.add_paragraph("Priority: Should")
    doc.add_heading("3. Notes", level=1)                         # a heading without an ID ends the section
    doc.add_paragraph("This note is not part of any requirement.")
    assert as_tuples(parse_spec(save(doc, tmp_path))) == [
        ("REQ-ABC001-01", "The system shall do one thing.", "Must"),
        ("REQ-ABC001-02", "The system shall do another thing. It shall also log it.", "Should"),
    ]


# --- test scripts -----------------------------------------------------------

def test_script_columns_can_be_in_any_order(tmp_path):
    rows = [step_row(step_no=1), step_row(step_no=2)]
    script = parse_test_script(save_script(tmp_path, rows, columns=list(reversed(COLUMNS))))
    assert [(s.id, s.object_id, s.title) for s in script.scenarios] == [
        ("TS-ABC001-01", "ABC-P2P-001", "Demo scenario"),
    ]
    case = script.cases[0]
    assert (case.id, case.title, case.cited_ids) == ("TC-ABC001-01", "Title of TC-ABC001-01", ["REQ-ABC001-01"])
    assert [(step.step_no, step.action, step.expected) for step in case.steps] == [
        (1, "Action 1", "Result 1"), (2, "Action 2", "Result 2"),
    ]


def test_script_blank_row_is_skipped(tmp_path):
    rows = [step_row("TC-ABC001-01"), {}, step_row("TC-ABC001-02")]
    script = parse_test_script(save_script(tmp_path, rows))
    assert [case.id for case in script.cases] == ["TC-ABC001-01", "TC-ABC001-02"]
    assert [len(case.steps) for case in script.cases] == [1, 1]


@pytest.mark.parametrize("cell, expected", [
    ("REQ-ABC001-01", ["REQ-ABC001-01"]),
    ("REQ-ABC001-01, REQ-ABC001-02", ["REQ-ABC001-01", "REQ-ABC001-02"]),
    (None, []),
])
def test_script_cited_ids_cell(tmp_path, cell, expected):
    script = parse_test_script(save_script(tmp_path, [step_row(cited=cell)]))
    assert script.cases[0].cited_ids == expected


# --- inputs the parsers must reject -----------------------------------------

@pytest.mark.parametrize("object_id", [None, ""])   # the row is missing, or present but blank
def test_spec_without_object_id_is_rejected(tmp_path, object_id):
    with pytest.raises(ValueError, match="spec.docx: no Object ID"):
        parse_spec(save(spec_with_header(object_id), tmp_path))


def test_script_missing_a_column_is_rejected(tmp_path):
    columns = [column for column in COLUMNS if column != "Action"]
    with pytest.raises(ValueError, match=r"script.xlsx: missing columns \['Action'\]"):
        parse_test_script(save_script(tmp_path, [step_row()], columns=columns))


def test_spec_with_a_repeated_requirement_id_is_rejected(tmp_path):
    doc = spec_with_header()
    add_requirement_table(doc, [
        ("REQ-ABC001-01", "The first version.", "Must"),
        ("REQ-ABC001-01", "A second requirement with the same ID.", "Must"),
    ])
    with pytest.raises(ValueError, match="spec.docx: requirement REQ-ABC001-01 appears more than once"):
        parse_spec(save(doc, tmp_path))


def test_requirement_without_text_is_rejected_in_every_layout(tmp_path):
    as_table = spec_with_header()
    add_requirement_table(as_table, [("REQ-ABC001-01", "", "Must")])
    as_paragraph = spec_with_header()
    as_paragraph.add_paragraph("REQ-ABC001-01: (Priority: Must)")
    as_section = spec_with_header()
    as_section.add_heading("REQ-ABC001-01", level=2)
    as_section.add_paragraph("Priority: Must")

    for doc in (as_table, as_paragraph, as_section):
        with pytest.raises(ValueError, match="spec.docx: requirement REQ-ABC001-01 has no text"):
            parse_spec(save(doc, tmp_path))


def test_pipeline_rejects_a_requirement_id_used_in_two_specs(tmp_path):
    (tmp_path / "specs").mkdir()
    for name, object_id in [("FS_A.docx", "AAA-P2P-001"), ("FS_B.docx", "BBB-P2P-001")]:
        doc = spec_with_header(object_id)
        doc.add_paragraph("REQ-ABC001-01: The system shall do one thing.")
        save(doc, tmp_path / "specs", name)
    with pytest.raises(ValueError, match="REQ-ABC001-01 appears in both FS_A.docx and FS_B.docx"):
        pipeline.run(corpus_dir=tmp_path, db_path=tmp_path / "test.db")
