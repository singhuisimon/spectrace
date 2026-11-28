"""Second linking stage: link requirements to test cases by meaning.

Each requirement's text and each test case's text (title plus step actions and
expected results) is turned into a vector by a sentence-embedding model. The
cosine similarity of two vectors says how close the two texts are in meaning.
Only pairs inside the same RICEFW object are compared, and pairs that already
have an ID link are skipped.
"""
from __future__ import annotations

from functools import cache

from sqlmodel import Session, select

from backend.app.models import GapRecord, Requirement, TestCase, TestStep, TraceLink

MODEL_NAME = "all-MiniLM-L6-v2"


@cache
def get_model():
    """Load the model on first use only. The import is slow, so it lives here."""
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME)


@cache
def embed(text: str):
    """Vector for one text, scaled to length 1. Cached, so each text is embedded once."""
    return get_model().encode(text, normalize_embeddings=True)


def case_text(session: Session, case: TestCase) -> str:
    steps = session.exec(
        select(TestStep).where(TestStep.test_case_id == case.id).order_by(TestStep.step_no)
    ).all()
    return " ".join([case.title] + [f"{step.action} {step.expected}" for step in steps])


def score_pairs(session: Session) -> list[tuple[str, str, str, float]]:
    """(object_id, requirement_id, test_case_id, score) for every candidate pair."""
    id_links = session.exec(select(TraceLink).where(TraceLink.method == "id")).all()
    id_linked = {(link.requirement_id, link.test_case_id) for link in id_links}
    requirements = session.exec(select(Requirement)).all()
    pairs = []
    for case in session.exec(select(TestCase)).all():
        case_vector = embed(case_text(session, case))
        for req in requirements:
            if req.object_id == case.object_id and (req.id, case.id) not in id_linked:
                # Both vectors have length 1, so their dot product is the cosine similarity.
                score = float(embed(req.text) @ case_vector)
                pairs.append((req.object_id, req.id, case.id, score))
    return pairs


def best_pair_per_case(pairs: list[tuple[str, str, str, float]]) -> list[tuple[str, str, str, float]]:
    """Keep only the highest-scoring pair for each test case."""
    best = {}
    for pair in pairs:
        case_id, score = pair[2], pair[3]
        if case_id not in best or score > best[case_id][3]:
            best[case_id] = pair
    return list(best.values())


def build_semantic_links(session: Session, threshold: float, strategy: str = "all") -> int:
    """Create a TraceLink and an implicit_link GapRecord for each chosen pair at or above the threshold.

    strategy decides which candidate pairs are considered:
      "all"            every candidate pair
      "best_per_case"  only the highest-scoring pair of each test case
      "best_unlinked"  the same, but only for test cases that cite no requirement ID
    """
    pairs = score_pairs(session)
    if strategy == "best_unlinked":
        cases = session.exec(select(TestCase)).all()
        citing_nothing = {case.id for case in cases if not case.cited_ids}
        pairs = [pair for pair in pairs if pair[2] in citing_nothing]
    if strategy in ("best_per_case", "best_unlinked"):
        pairs = best_pair_per_case(pairs)
    count = 0
    for object_id, req_id, case_id, score in pairs:
        if score >= threshold:
            session.add(TraceLink(requirement_id=req_id, test_case_id=case_id, method="semantic", score=score))
            session.add(GapRecord(
                gap_type="implicit_link", object_id=object_id,
                requirement_id=req_id, test_case_id=case_id,
                detail=f"Test appears to cover this requirement without citing it (similarity {score:.2f})",
            ))
            count += 1
    session.commit()
    return count
