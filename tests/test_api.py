"""API checks on a small hand-made database, so every expected value is known.
The corpus, the embedding model and spectrace.db are not involved.
Run from the repo root:  pytest
"""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from backend.app import models
from backend.app.db import reset_database
from backend.app.main import app, get_db_path


@pytest.fixture
def client(tmp_path):
    """A test client whose API reads a temporary database with three requirements:
    REQ-1 has an ID link, REQ-2 has a semantic link only, REQ-3 has no link."""
    db_path = tmp_path / "api.db"
    engine = reset_database(db_path)
    with Session(engine) as session:
        session.add(models.RunInfo(
            mode="semantic", strategy="best_unlinked", threshold=0.6, rule="disjoint", run_at="2026-01-01T09:00:00",
        ))
        session.add(models.RicefwObject(id="OBJ-1", type="Enhancement", title="Demo", source_file="demo.docx"))
        session.add(models.TestScenario(id="TS-1", object_id="OBJ-1", title="Demo scenario"))
        for number in (1, 2, 3):
            session.add(models.Requirement(id=f"REQ-{number}", object_id="OBJ-1", text=f"Rule {number}.", priority="Must"))
        for number in (1, 2):
            session.add(models.TestCase(id=f"TC-{number}", scenario_id="TS-1", object_id="OBJ-1", title=f"Case {number}"))
        session.add(models.TraceLink(requirement_id="REQ-1", test_case_id="TC-1", method="id"))
        session.add(models.TraceLink(requirement_id="REQ-2", test_case_id="TC-2", method="semantic", score=0.72))
        session.add(models.GapRecord(
            gap_type="implicit_link", object_id="OBJ-1", requirement_id="REQ-2", test_case_id="TC-2",
        ))
        session.add(models.GapRecord(gap_type="uncovered_requirement", object_id="OBJ-1", requirement_id="REQ-3"))
        session.commit()
    engine.dispose()

    app.dependency_overrides[get_db_path] = lambda: db_path
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_summary_counts_and_two_coverage_figures(client):
    summary = client.get("/api/summary").json()
    assert summary["run"]["mode"] == "semantic"
    assert (summary["run"]["strategy"], summary["run"]["threshold"], summary["run"]["rule"]) == ("best_unlinked", 0.6, "disjoint")
    assert (summary["objects"], summary["requirements"], summary["test_cases"]) == (1, 3, 2)
    assert summary["links_by_method"] == {"id": 1, "semantic": 1}
    assert summary["gaps_by_type"] == {"implicit_link": 1, "uncovered_requirement": 1}
    # 1 of 3 requirements is cited; 2 of 3 have a cited or suggested link.
    assert summary["coverage_cited_percent"] == 33.3
    assert summary["coverage_with_suggested_percent"] == 66.7


def test_requirements_list_gives_status_and_link_count(client):
    rows = client.get("/api/requirements").json()
    assert [(row["id"], row["status"], row["links"]) for row in rows] == [
        ("REQ-1", "cited", 1), ("REQ-2", "suggested", 1), ("REQ-3", "uncovered", 0),
    ]
    assert rows[0]["object_id"] == "OBJ-1"


def test_requirement_detail_shows_links_and_gaps(client):
    detail = client.get("/api/requirements/REQ-2").json()
    assert detail["text"] == "Rule 2." and detail["priority"] == "Must"
    assert detail["status"] == "suggested"
    assert detail["linked_test_cases"] == [
        {"test_case_id": "TC-2", "title": "Case 2", "method": "semantic", "score": 0.72},
    ]
    assert [gap["gap_type"] for gap in detail["gaps"]] == ["implicit_link"]

    assert client.get("/api/requirements/REQ-99").status_code == 404


def test_gaps_can_be_filtered_by_type_and_object(client):
    # Sorted by type first, so implicit_link comes before uncovered_requirement.
    assert [gap["gap_type"] for gap in client.get("/api/gaps").json()] == ["implicit_link", "uncovered_requirement"]
    by_type = client.get("/api/gaps", params={"type": "implicit_link"}).json()
    assert [gap["requirement_id"] for gap in by_type] == ["REQ-2"]
    assert len(client.get("/api/gaps", params={"object": "OBJ-1"}).json()) == 2
    assert client.get("/api/gaps", params={"object": "OBJ-2"}).json() == []


def test_index_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "SpecTrace" in response.text


def test_missing_or_empty_database_gives_a_clear_error(client, tmp_path):
    missing = tmp_path / "missing.db"
    app.dependency_overrides[get_db_path] = lambda: missing
    response = client.get("/api/summary")
    assert response.status_code == 503
    assert "Run the pipeline first" in response.json()["detail"]
    assert not missing.exists()   # asking must not create an empty database file

    empty = tmp_path / "empty.db"
    empty.touch()
    app.dependency_overrides[get_db_path] = lambda: empty
    assert client.get("/api/gaps").status_code == 503
