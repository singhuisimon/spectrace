"""Extract scenarios, cases and steps from a test script .xlsx.

The sheet has one row per test step. Columns are found by header name, not by
position, so a reordered sheet still parses.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

REQ_ID = re.compile(r"REQ-[A-Z]+\d+-\d+")
REQUIRED_COLUMNS = [
    "Object ID", "Scenario ID", "Scenario Title", "Test Case ID",
    "Test Case Title", "Requirement ID(s)", "Step No", "Action", "Expected Result",
]


@dataclass
class ParsedStep:
    step_no: int
    action: str
    expected: str


@dataclass
class ParsedCase:
    id: str
    scenario_id: str
    object_id: str
    title: str
    cited_ids: list[str]
    steps: list[ParsedStep] = field(default_factory=list)


@dataclass
class ParsedScenario:
    id: str
    object_id: str
    title: str


@dataclass
class ParsedTestScript:
    source_file: str
    scenarios: list[ParsedScenario]
    cases: list[ParsedCase]


def parse_test_script(path: Path) -> ParsedTestScript:
    wb = load_workbook(str(path), read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)

    header = [str(value).strip() if value is not None else "" for value in next(rows)]
    missing = [name for name in REQUIRED_COLUMNS if name not in header]
    if missing:
        raise ValueError(f"{path.name}: missing columns {missing}")
    col = {name: header.index(name) for name in REQUIRED_COLUMNS}

    scenarios: dict[str, ParsedScenario] = {}
    cases: dict[str, ParsedCase] = {}

    for row in rows:
        case_id = row[col["Test Case ID"]]
        if not case_id:
            continue  # blank row
        scenario_id = str(row[col["Scenario ID"]])
        object_id = str(row[col["Object ID"]])

        if scenario_id not in scenarios:
            scenarios[scenario_id] = ParsedScenario(scenario_id, object_id, str(row[col["Scenario Title"]]))
        if case_id not in cases:
            cited = REQ_ID.findall(str(row[col["Requirement ID(s)"]] or ""))
            cases[case_id] = ParsedCase(
                str(case_id), scenario_id, object_id, str(row[col["Test Case Title"]]), cited
            )
        cases[case_id].steps.append(
            ParsedStep(int(row[col["Step No"]]), str(row[col["Action"]]), str(row[col["Expected Result"]]))
        )

    wb.close()
    return ParsedTestScript(path.name, list(scenarios.values()), list(cases.values()))
