"""End-to-end pipeline: parse the corpus, load SQLite, link by ID, detect gaps.

Run from the repo root (after generating the corpus):
    python -m backend.app.pipeline                                  # ID links only (baseline)
    python -m backend.app.pipeline --mode semantic                  # ID links, semantic links, inconsistencies
    python -m backend.app.pipeline --mode semantic --threshold 0.5 --strategy all --rule disjoint
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from sqlmodel import Session, select

from backend.app.db import DB_PATH, REPO_ROOT, reset_database
from backend.app.models import (
    GapRecord,
    Requirement,
    RicefwObject,
    RunInfo,
    TestCase,
    TestScenario,
    TestStep,
)
from backend.app.parsing.spec_docx import parse_spec
from backend.app.parsing.tests_xlsx import parse_test_script
from backend.app.trace.id_link import build_id_links, detect_gaps
from backend.app.trace.inconsistency import RULES, detect_inconsistencies

CORPUS_OUTPUT = REPO_ROOT / "corpus" / "output"
# Which pairs semantic mode may link (explained in semantic_link.build_semantic_links).
STRATEGIES = ["all", "best_per_case", "best_unlinked"]
# Semantic mode defaults, chosen by the author from eval/sweep_threshold.py.
DEFAULT_THRESHOLD = 0.60
DEFAULT_STRATEGY = "best_unlinked"
DEFAULT_RULE = "disjoint"  # chosen by the author from the two in inconsistency.RULES


def run(
    corpus_dir: Path = CORPUS_OUTPUT, db_path: Path = DB_PATH,
    mode: str = "id", threshold: float = DEFAULT_THRESHOLD, strategy: str = DEFAULT_STRATEGY,
    rule: str = DEFAULT_RULE,
) -> dict:
    if mode not in ("id", "semantic"):
        raise ValueError(f"Unknown mode {mode!r}: use 'id' or 'semantic'")
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy!r}: use one of {STRATEGIES}")
    engine = reset_database(db_path)
    counts = {"objects": 0, "requirements": 0, "test_cases": 0, "test_steps": 0}

    with Session(engine) as session:
        # Record how this run was made, so the dashboard can say what it is showing.
        run_info = RunInfo(mode=mode, run_at=datetime.now().isoformat(timespec="seconds"))
        if mode == "semantic":
            run_info.strategy, run_info.threshold, run_info.rule = strategy, threshold, rule
        session.add(run_info)

        spec_of = {}  # requirement ID -> the spec file it came from
        for path in sorted((corpus_dir / "specs").glob("*.docx")):
            spec = parse_spec(path)
            for req in spec.requirements:
                if req.id in spec_of:
                    raise ValueError(
                        f"Requirement {req.id} appears in both {spec_of[req.id]} and {spec.source_file}"
                    )
                spec_of[req.id] = spec.source_file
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
        if mode == "semantic":
            # Imported here so that id mode never loads the embedding model.
            from backend.app.trace.semantic_link import build_semantic_links
            counts["semantic_links"] = build_semantic_links(session, threshold, strategy)
            counts["inconsistencies"] = detect_inconsistencies(session, rule)
        detect_gaps(session)
        # Every gap record of every type, so the number matches the dashboard.
        counts["gap_records"] = len(session.exec(select(GapRecord)).all())

    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["id", "semantic"], default="id")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--strategy", choices=STRATEGIES, default=DEFAULT_STRATEGY)
    parser.add_argument("--rule", choices=RULES, default=DEFAULT_RULE)
    args = parser.parse_args()
    counts = run(mode=args.mode, threshold=args.threshold, strategy=args.strategy, rule=args.rule)
    for name, value in counts.items():
        print(f"{name:>14}: {value}")
    print(f"Database written to {DB_PATH}")
