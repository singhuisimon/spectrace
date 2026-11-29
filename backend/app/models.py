"""Database tables. These mirror the entity-relationship model in the first
progress report: RICEFW Object, Requirement, Test Scenario, Test Case,
Test Step, Trace Link and Gap Record."""
from __future__ import annotations

from sqlmodel import Field, SQLModel


class RicefwObject(SQLModel, table=True):
    id: str = Field(primary_key=True)          # e.g. ENH-P2P-001
    type: str
    title: str
    source_file: str


class Requirement(SQLModel, table=True):
    id: str = Field(primary_key=True)          # e.g. REQ-ENH001-01
    object_id: str = Field(foreign_key="ricefwobject.id")
    text: str
    priority: str = ""


class TestScenario(SQLModel, table=True):
    id: str = Field(primary_key=True)          # e.g. TS-ENH001-01
    object_id: str
    title: str


class TestCase(SQLModel, table=True):
    id: str = Field(primary_key=True)          # e.g. TC-ENH001-01
    scenario_id: str = Field(foreign_key="testscenario.id")
    object_id: str
    title: str
    cited_ids: str = ""                        # comma-separated, as written in the script


class TestStep(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    test_case_id: str = Field(foreign_key="testcase.id")
    step_no: int
    action: str
    expected: str


class TraceLink(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    requirement_id: str
    test_case_id: str
    method: str                                # "id" now; "semantic" in Phase 3
    score: float = 1.0


class GapRecord(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    gap_type: str    # uncovered_requirement | orphan_test | unlinked_test | implicit_link | inconsistency
    object_id: str = ""
    requirement_id: str = ""
    test_case_id: str = ""
    detail: str = ""
