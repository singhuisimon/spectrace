"""Print the similarity score of every candidate requirement and test case pair.

Run from the repo root (after generating the corpus):
    python -m eval.show_scores

A candidate pair is a requirement and a test case in the same object that have
no ID link. This script does not read the ground truth: it shows what the
scores look like so that a threshold can be chosen without seeing the answers.
It uses a temporary database, so spectrace.db is left alone.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from sqlmodel import Session

from backend.app import pipeline
from backend.app.db import get_engine
from backend.app.trace.semantic_link import score_pairs


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        db_path = Path(folder) / "scores.db"
        pipeline.run(db_path=db_path, mode="id")
        engine = get_engine(db_path)
        with Session(engine) as session:
            pairs = score_pairs(session)
        engine.dispose()  # release the file so the temporary folder can be deleted

    pairs.sort(key=lambda pair: pair[3], reverse=True)
    print(f"{'score':>6}  {'object':<13}{'requirement':<16}{'test case'}")
    for object_id, req_id, case_id, score in pairs:
        print(f"{score:6.3f}  {object_id:<13}{req_id:<16}{case_id}")
    print(f"\n{len(pairs)} candidate pairs")


if __name__ == "__main__":
    main()
