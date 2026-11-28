"""Run semantic mode at a range of thresholds and print precision and recall.

Run from the repo root (after generating the corpus):
    python -m eval.sweep_threshold

Each threshold gets its own temporary database, so spectrace.db is left alone.
The embeddings are cached inside semantic_link, so the model only does its
work on the first threshold.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from backend.app import pipeline
from eval.run_eval import evaluate, fmt

THRESHOLDS = [round(0.30 + 0.05 * i, 2) for i in range(11)]   # 0.30, 0.35, ... 0.80
DEFECT_TYPES = ["implicit_link", "uncovered_requirement"]


def sweep(folder: Path, strategy: str) -> None:
    print(f"{'':>9} | {'implicit_link':^29} | {'uncovered_requirement':^29}")
    columns = f"{'reported':>9}{'TP':>4}{'prec':>7}{'recall':>8}"
    print(f"{'threshold':>9} | {columns} | {columns}")
    for threshold in THRESHOLDS:
        db_path = folder / f"sweep_{strategy}_{threshold:.2f}.db"
        pipeline.run(db_path=db_path, mode="semantic", threshold=threshold, strategy=strategy)
        results = evaluate(db_path=db_path)
        line = f"{threshold:>9.2f}"
        for defect_type in DEFECT_TYPES:
            r = results[defect_type]
            line += f" | {r['reported']:>9}{r['tp']:>4}{fmt(r['precision']):>7}{fmt(r['recall']):>8}"
        print(line)


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for strategy in pipeline.STRATEGIES:
            print(f"\nStrategy: {strategy}")
            sweep(Path(folder), strategy)


if __name__ == "__main__":
    main()
