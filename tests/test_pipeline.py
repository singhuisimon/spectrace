"""End-to-end check: generate the corpus, run the pipeline, score it.
Run from the repo root:  pytest
"""
from backend.app import pipeline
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
