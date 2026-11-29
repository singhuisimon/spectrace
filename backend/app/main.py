"""FastAPI app: a JSON API over spectrace.db, and the dashboard page that uses it.

Run from the repo root (after the pipeline):
    uvicorn backend.app.main:app --reload
then open http://127.0.0.1:8000

The API only reads the database. It shows whatever the last pipeline run left there.
"""
from collections import Counter, defaultdict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from backend.app.db import DB_PATH, get_engine
from backend.app.models import (
    GapRecord,
    Requirement,
    RicefwObject,
    RunInfo,
    TestCase,
    TraceLink,
)

INDEX_HTML = Path(__file__).parent / "static" / "index.html"
NO_RUN = "No pipeline run found in the database. Run the pipeline first: python -m backend.app.pipeline"

app = FastAPI(title="SpecTrace")


def get_db_path() -> Path:
    """Where the database is. The API test replaces this with a temporary file."""
    return DB_PATH


# An endpoint parameter of this type is filled in by FastAPI with the result of get_db_path().
DbPath = Annotated[Path, Depends(get_db_path)]


def open_session(db_path: Path) -> Session:
    """A session on the database, or a 503 error when there is no pipeline run in it."""
    if db_path.exists():
        session = Session(get_engine(db_path))
        try:
            if session.exec(select(RunInfo)).first():
                return session
        except OperationalError:  # the file exists but has no tables
            pass
        session.close()
    raise HTTPException(status_code=503, detail=NO_RUN)


def links_by_requirement(session: Session) -> dict[str, list[TraceLink]]:
    grouped = defaultdict(list)
    for link in session.exec(select(TraceLink)).all():
        grouped[link.requirement_id].append(link)
    return grouped


def coverage_status(links: list[TraceLink]) -> str:
    """cited = a test case names this requirement; suggested = semantic links only."""
    if any(link.method == "id" for link in links):
        return "cited"
    return "suggested" if links else "uncovered"


def percent(part: int, total: int) -> float:
    return round(100 * part / total, 1) if total else 0.0


@app.get("/")
def index():
    return FileResponse(INDEX_HTML)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/summary")
def summary(db_path: DbPath):
    with open_session(db_path) as session:
        requirements = session.exec(select(Requirement)).all()
        links = links_by_requirement(session)
        statuses = Counter(coverage_status(links[req.id]) for req in requirements)
        return {
            "run": session.exec(select(RunInfo)).one().model_dump(),
            "objects": len(session.exec(select(RicefwObject)).all()),
            "requirements": len(requirements),
            "test_cases": len(session.exec(select(TestCase)).all()),
            "links_by_method": Counter(link.method for link in session.exec(select(TraceLink)).all()),
            "gaps_by_type": Counter(gap.gap_type for gap in session.exec(select(GapRecord)).all()),
            "coverage_cited_percent": percent(statuses["cited"], len(requirements)),
            "coverage_with_suggested_percent": percent(
                statuses["cited"] + statuses["suggested"], len(requirements)
            ),
        }


@app.get("/api/requirements")
def requirements(db_path: DbPath):
    with open_session(db_path) as session:
        links = links_by_requirement(session)
        ordered = select(Requirement).order_by(Requirement.object_id, Requirement.id)
        return [
            {
                "id": req.id, "object_id": req.object_id, "priority": req.priority,
                "status": coverage_status(links[req.id]), "links": len(links[req.id]),
            }
            for req in session.exec(ordered).all()
        ]


@app.get("/api/requirements/{requirement_id}")
def requirement_detail(requirement_id: str, db_path: DbPath):
    with open_session(db_path) as session:
        req = session.get(Requirement, requirement_id)
        if req is None:
            raise HTTPException(status_code=404, detail=f"Unknown requirement {requirement_id}")
        links = session.exec(select(TraceLink).where(TraceLink.requirement_id == requirement_id)).all()
        gaps = session.exec(select(GapRecord).where(GapRecord.requirement_id == requirement_id)).all()
        return {
            "id": req.id, "object_id": req.object_id, "text": req.text, "priority": req.priority,
            "status": coverage_status(links),
            "linked_test_cases": [
                {
                    "test_case_id": link.test_case_id,
                    "title": session.get(TestCase, link.test_case_id).title,
                    "method": link.method, "score": link.score,
                }
                for link in links
            ],
            "gaps": [gap.model_dump() for gap in gaps],
        }


@app.get("/api/gaps")
def gaps(db_path: DbPath, type: str = "", object: str = ""):
    """All gap records, sorted. ?type= and ?object= narrow the list; empty means no filter."""
    with open_session(db_path) as session:
        query = select(GapRecord).order_by(
            GapRecord.gap_type, GapRecord.object_id, GapRecord.requirement_id, GapRecord.test_case_id
        )
        if type:
            query = query.where(GapRecord.gap_type == type)
        if object:
            query = query.where(GapRecord.object_id == object)
        return [gap.model_dump() for gap in session.exec(query).all()]
