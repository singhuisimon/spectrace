"""End-to-end check: generate the corpus, run the pipeline, score it.
Run from the repo root:  pytest
"""
from sqlmodel import Session, select

from backend.app import models, pipeline
from backend.app.db import get_engine, reset_database
from backend.app.trace.inconsistency import (
    detect_inconsistencies,
    extract_quantities,
    join_values,
)
from corpus.generator import generate
from eval import run_eval


def test_baseline_finds_every_explicit_defect(tmp_path):
    generate.main()
    db_path = tmp_path / "test.db"
    counts = pipeline.run(db_path=db_path)
    assert counts["objects"] >= 2
    assert counts["requirements"] > 0 and counts["test_cases"] > 0

    results = run_eval.evaluate(db_path=db_path)
    # ID linking must find every planted uncovered requirement and orphan test.
    assert results["uncovered_requirement"]["recall"] == 1.0
    assert results["orphan_test"]["recall"] == 1.0
    assert results["orphan_test"]["precision"] == 1.0
    # It cannot see implicit links or inconsistencies yet (Phase 3).
    assert results["implicit_link"]["tp"] == 0
    assert results["inconsistency"]["tp"] == 0


def test_semantic_mode_links_pairs_by_threshold(tmp_path):
    """Checks the mechanism, not the quality: the thresholds are outside the
    range a cosine similarity can take (-1 to 1), so the outcome is certain."""
    generate.main()

    nothing = pipeline.run(db_path=tmp_path / "none.db", mode="semantic", threshold=1.1, strategy="all")
    assert nothing["semantic_links"] == 0

    db_path = tmp_path / "all.db"
    everything = pipeline.run(db_path=db_path, mode="semantic", threshold=-1.1, strategy="all")
    with Session(get_engine(db_path)) as session:
        requirements = session.exec(select(models.Requirement)).all()
        cases = session.exec(select(models.TestCase)).all()
        unlinked = session.exec(
            select(models.GapRecord).where(models.GapRecord.gap_type == "unlinked_test")
        ).all()
    same_object_pairs = sum(1 for r in requirements for c in cases if r.object_id == c.object_id)
    # Every pair in the same object gets a semantic link, except those that already have an ID link.
    assert everything["semantic_links"] == same_object_pairs - everything["trace_links"]
    assert unlinked == []

    # With best_per_case, each test case gets exactly one semantic link.
    best = pipeline.run(db_path=tmp_path / "best.db", mode="semantic", threshold=-1.1, strategy="best_per_case")
    assert best["semantic_links"] == len(cases)


def test_best_unlinked_only_links_cases_that_cite_nothing(tmp_path):
    """Mechanism again: at threshold -1.1 every eligible test case gets its one link."""
    generate.main()
    db_path = tmp_path / "unlinked.db"
    counts = pipeline.run(db_path=db_path, mode="semantic", threshold=-1.1, strategy="best_unlinked")
    with Session(get_engine(db_path)) as session:
        cases = session.exec(select(models.TestCase)).all()
        semantic_links = session.exec(
            select(models.TraceLink).where(models.TraceLink.method == "semantic")
        ).all()
    citing_nothing = {case.id for case in cases if not case.cited_ids}
    # One semantic link for each test case that cites nothing, and none for any other test case.
    assert counts["semantic_links"] == len(citing_nothing)
    assert {link.test_case_id for link in semantic_links} == citing_nothing


def flagged_pairs(db_path, rule):
    """Run the inconsistency rules on three hand-made linked pairs (no corpus involved)."""
    pairs = [
        # requirement text, test step expected result
        ("Escalate after 3 working days.", "Escalated after 5 working days."),             # different value
        ("Block when the variance exceeds 5%.", "Free at 5% variance, blocked at 8%."),    # shared value plus an extra one
        ("Block when the variance exceeds 5%.", "The invoice for SGD 200 is blocked."),    # different kinds
    ]
    with Session(reset_database(db_path)) as session:
        for number, (requirement_text, expected) in enumerate(pairs, start=1):
            session.add(models.Requirement(id=f"REQ-{number}", object_id="OBJ", text=requirement_text))
            session.add(models.TestStep(test_case_id=f"TC-{number}", step_no=1, action="Run the step.", expected=expected))
            session.add(models.TraceLink(requirement_id=f"REQ-{number}", test_case_id=f"TC-{number}", method="id"))
        session.commit()
        detect_inconsistencies(session, rule)
        gaps = session.exec(select(models.GapRecord)).all()
        return {(gap.gap_type, gap.requirement_id, gap.test_case_id) for gap in gaps}


def test_inconsistency_rules_compare_quantities_of_linked_pairs(tmp_path):
    different_value = ("inconsistency", "REQ-1", "TC-1")
    extra_value = ("inconsistency", "REQ-2", "TC-2")
    # "not_equal" reports any difference; "disjoint" lets a pair pass when one value is shared.
    assert flagged_pairs(tmp_path / "not_equal.db", "not_equal") == {different_value, extra_value}
    assert flagged_pairs(tmp_path / "disjoint.db", "disjoint") == {different_value}


def test_quantities_keep_a_value_to_compare_and_a_text_to_show():
    found = extract_quantities("Block above 2.5% or SGD 5,000, escalate after 3 working days, run at 2:00.")
    assert found == {
        "percentage": {2.5: "2.5%"},
        "currency": {5000.0: "SGD 5,000"},
        "days": {3.0: "3 days"},
        "clock time": {"02:00": "02:00"},
    }
    assert join_values({5.0: "5%"}) == "5%"
    assert join_values({120.0: "SGD 120", 50.0: "SGD 50", 100.0: "SGD 100"}) == "SGD 50, SGD 100 and SGD 120"
