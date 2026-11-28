"""Compare the gaps the pipeline detected with the planted ground truth.

Run from the repo root (after the pipeline):
    python -m eval.run_eval

A defect counts as found when its type, requirement ID and test case ID all
match a ground-truth row.
  precision = of the gaps reported, how many were really planted
  recall    = of the gaps planted, how many were reported
"""
from __future__ import annotations

import csv
from pathlib import Path

from sqlmodel import Session, select

from backend.app.db import DB_PATH, REPO_ROOT, get_engine
from backend.app.models import GapRecord

GROUND_TRUTH = REPO_ROOT / "corpus" / "output" / "ground_truth.csv"
DEFECT_TYPES = ["uncovered_requirement", "orphan_test", "implicit_link", "inconsistency"]


def load_ground_truth(path: Path) -> set[tuple[str, str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["defect_type"], r["requirement_id"], r["test_case_id"]) for r in csv.DictReader(f)}


def load_detected(db_path: Path) -> set[tuple[str, str, str]]:
    with Session(get_engine(db_path)) as session:
        return {(g.gap_type, g.requirement_id, g.test_case_id) for g in session.exec(select(GapRecord)).all()}


def score(truth: set, detected: set) -> dict:
    tp = len(truth & detected)
    fp = len(detected - truth)
    fn = len(truth - detected)
    return {
        "planted": len(truth), "reported": len(detected), "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }


def evaluate(ground_truth_path: Path = GROUND_TRUTH, db_path: Path = DB_PATH) -> dict:
    truth = load_ground_truth(ground_truth_path)
    # Only score the defect types that are planted. "unlinked_test" records are
    # candidates for Phase 3, not claims that a defect exists.
    detected = {d for d in load_detected(db_path) if d[0] in DEFECT_TYPES}

    results = {}
    for defect_type in DEFECT_TYPES:
        results[defect_type] = score(
            {t for t in truth if t[0] == defect_type},
            {d for d in detected if d[0] == defect_type},
        )
    results["overall"] = score(truth, detected)
    results["false_positives"] = sorted(detected - truth)
    results["missed"] = sorted(truth - detected)
    return results


def fmt(value) -> str:
    return "  n/a" if value is None else f"{value:5.2f}"


def main() -> None:
    results = evaluate()
    print(f"{'defect type':<24}{'planted':>8}{'reported':>9}{'TP':>4}{'FP':>4}{'FN':>4}{'prec':>7}{'recall':>8}")
    for name in DEFECT_TYPES + ["overall"]:
        r = results[name]
        print(f"{name:<24}{r['planted']:>8}{r['reported']:>9}{r['tp']:>4}{r['fp']:>4}{r['fn']:>4}"
              f"{fmt(r['precision']):>7}{fmt(r['recall']):>8}")
    print("\nFalse positives (reported, not planted):")
    for item in results["false_positives"]:
        print("  ", item)
    print("Missed (planted, not reported):")
    for item in results["missed"]:
        print("  ", item)


if __name__ == "__main__":
    main()
