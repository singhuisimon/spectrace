"""Baseline traceability: link requirements to test cases by explicit ID only,
then record the gaps that follow from those links.

This is deliberately simple. It cannot see a test that covers a requirement
without citing its ID, so it wrongly reports that requirement as uncovered.
Phase 3 (semantic matching) exists to fix exactly that.
"""
from __future__ import annotations

from sqlmodel import Session, select

from backend.app.models import GapRecord, Requirement, TestCase, TraceLink


def build_id_links(session: Session) -> int:
    """Create a TraceLink for every cited ID that matches a real requirement."""
    requirement_ids = set(session.exec(select(Requirement.id)).all())
    count = 0
    for case in session.exec(select(TestCase)).all():
        for req_id in filter(None, case.cited_ids.split(",")):
            if req_id in requirement_ids:
                session.add(TraceLink(requirement_id=req_id, test_case_id=case.id, method="id"))
                count += 1
    session.commit()
    return count


def detect_gaps(session: Session) -> int:
    """Record three kinds of gap from the trace links (ID links, plus semantic links if any)."""
    requirements = session.exec(select(Requirement)).all()
    requirement_ids = {r.id for r in requirements}
    linked_requirements = set(session.exec(select(TraceLink.requirement_id)).all())
    linked_cases = set(session.exec(select(TraceLink.test_case_id)).all())
    count = 0

    # 1. A requirement that no test case links to.
    for req in requirements:
        if req.id not in linked_requirements:
            session.add(GapRecord(
                gap_type="uncovered_requirement", object_id=req.object_id,
                requirement_id=req.id, detail="No test case is linked to this requirement",
            ))
            count += 1

    for case in session.exec(select(TestCase)).all():
        cited = [req_id for req_id in case.cited_ids.split(",") if req_id]
        # 2. A test case that cites a requirement ID which does not exist.
        for req_id in cited:
            if req_id not in requirement_ids:
                session.add(GapRecord(
                    gap_type="orphan_test", object_id=case.object_id,
                    requirement_id=req_id, test_case_id=case.id,
                    detail="Cites a requirement ID that is not in any specification",
                ))
                count += 1
        # 3. A test case that cites nothing and has no trace link of any kind.
        #    Not a defect by itself: nothing connects it to a requirement yet.
        if not cited and case.id not in linked_cases:
            session.add(GapRecord(
                gap_type="unlinked_test", object_id=case.object_id,
                test_case_id=case.id, detail="Cites no requirement ID and has no trace link",
            ))
            count += 1

    session.commit()
    return count
