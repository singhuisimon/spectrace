"""End-to-end pipeline: parse the corpus, load SQLite, link by ID, detect gaps.

Run from the repo root (after generating the corpus):
    python -m backend.app.pipeline
"""
from __future__ import annotations

from pathlib import Path

from sqlmodel import Session

from backend.app.db import DB_PATH, REPO_ROOT, reset_database
from backend.app.models import (
    Requirement,
    RicefwObject,
    TestCase,
    TestScenario,
    TestStep,
)
from backend.app.parsing.spec_docx import parse_spec
from backend.app.parsing.tests_xlsx import parse_test_script
from backend.app.trace.id_link import build_id_links, detect_gaps

CORPUS_OUTPUT = REPO_ROOT / "corpus" / "output"


def run(corpus_dir: Path = CORPUS_OUTPUT, db_path: Path = DB_PATH) -> dict:
    engine = reset_database(db_path)
    counts = {"objects": 0, "requirements": 0, "test_cases": 0, "test_steps": 0}

    with Session(engine) as session:
        for path in sorted((corpus_dir / "specs").glob("*.docx")):
            spec = parse_spec(path)
            session.add(RicefwObject(
                id=spec.object_id, type=spec.object_type, title=spec.title, source_file=spec.source_file,
            ))
            for req in spec.requirements:
                session.add(Requirement(id=req.id, object_id=spec.object_id, text=req.text, priority=req.priority))
            counts["objects"] += 1
            counts["requirements"] += len(spec.requirements)

        for path in sorted((corpus_dir / "tests").glob("*.xlsx")):
            script = parse_test_script(path)
            for scenario in script.scenarios:
                session.add(TestScenario(id=scenario.id, object_id=scenario.object_id, title=scenario.title))
            for case in script.cases:
                session.add(TestCase(
                    id=case.id, scenario_id=case.scenario_id, object_id=case.object_id,
                    title=case.title, cited_ids=",".join(case.cited_ids),
                ))
                for step in case.steps:
                    session.add(TestStep(
                        test_case_id=case.id, step_no=step.step_no, action=step.action, expected=step.expected,
                    ))
                counts["test_cases"] += 1
                counts["test_steps"] += len(case.steps)

        session.commit()
        counts["trace_links"] = build_id_links(session)
        counts["gap_records"] = detect_gaps(session)

    return counts


if __name__ == "__main__":
    for name, value in run().items():
        print(f"{name:>14}: {value}")
    print(f"Database written to {DB_PATH}")
