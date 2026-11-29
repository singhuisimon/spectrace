"""Rule-based inconsistency detection: compare the quantities stated in a
requirement with the quantities stated in each test case linked to it.

Four kinds of quantity are recognised: percentages, currency amounts, durations
in days and clock times. A linked pair is reported when the same kind appears
on both sides with different values.

This only looks at numbers. It cannot tell a limit ("exceeds 5%") from an
example value inside that limit ("a variance of 3%"), so it reports both, and
it cannot see a contradiction that is expressed in words only.
"""
from __future__ import annotations

import re

from sqlmodel import Session, select

from backend.app.models import GapRecord, Requirement, TestStep, TraceLink

NUMBER = r"(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)"   # 5   5,000   20.60
PATTERNS = {
    "percentage": re.compile(NUMBER + r"\s*%"),
    "currency": re.compile(r"\b(?P<code>SGD|USD|EUR|GBP|MYR)\s*" + NUMBER),
    "days": re.compile(NUMBER + r"\s+(?:working |calendar |business )?days?\b"),
    "clock time": re.compile(r"\b(?P<value>\d{1,2}:\d{2})\b"),
}
# How two sets of values of the same kind are compared:
#   "not_equal"  report when the sets differ in any way
#   "disjoint"   report only when the sets share no value at all
RULES = ["not_equal", "disjoint"]


def extract_quantities(text: str) -> dict[str, dict]:
    """The quantities of each kind found in the text.

    Each kind maps the value used for comparing to the text shown to a person,
    e.g. {"percentage": {5.0: "5%"}, "currency": {5000.0: "SGD 5,000"}}.
    """
    found = {}
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            written = match.group("value")
            if kind == "clock time":
                value = shown = written.zfill(5)             # "2:00" and "02:00" are the same time
            else:
                value = float(written.replace(",", ""))      # "5,000" and "5000.00" are the same amount
                if kind == "percentage":
                    shown = f"{written}%"
                elif kind == "currency":
                    shown = f"{match.group('code')} {written}"
                else:
                    shown = f"{written} day" if value == 1 else f"{written} days"
            found.setdefault(kind, {})[value] = shown
    return found


def join_values(shown: dict) -> str:
    """The shown texts in order of value: "5%", "5% and 8%", "SGD 50, SGD 100 and SGD 120"."""
    texts = [shown[value] for value in sorted(shown)]
    if len(texts) == 1:
        return texts[0]
    return ", ".join(texts[:-1]) + " and " + texts[-1]


def differs(spec_values: set, test_values: set, rule: str) -> bool:
    if rule == "disjoint":
        return not (spec_values & test_values)
    return spec_values != test_values


def detect_inconsistencies(session: Session, rule: str = "not_equal") -> int:
    """Record an inconsistency GapRecord for each linked pair whose quantities differ."""
    if rule not in RULES:
        raise ValueError(f"Unknown rule {rule!r}: use one of {RULES}")
    requirements = {req.id: req for req in session.exec(select(Requirement)).all()}
    links = session.exec(select(TraceLink)).all()
    count = 0
    # A set, so that a pair is checked once even if it has more than one link.
    for req_id, case_id in sorted({(link.requirement_id, link.test_case_id) for link in links}):
        req = requirements[req_id]
        steps = session.exec(select(TestStep).where(TestStep.test_case_id == case_id)).all()
        spec = extract_quantities(req.text)
        test = extract_quantities(" ".join(f"{step.action} {step.expected}" for step in steps))
        differences = [
            f"{kind}: spec {join_values(spec[kind])}, test {join_values(test[kind])}"
            for kind in spec
            if kind in test and differs(set(spec[kind]), set(test[kind]), rule)
        ]
        if differences:
            session.add(GapRecord(
                gap_type="inconsistency", object_id=req.object_id,
                requirement_id=req_id, test_case_id=case_id, detail="; ".join(differences),
            ))
            count += 1
    session.commit()
    return count
