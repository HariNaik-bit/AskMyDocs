import math
import re
from statistics import mean, median

from app.services.workspace import INSUFFICIENT

def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def contains(text, fragment):
    return f" {normalize(fragment)} " in f" {normalize(text)} "


def matched_evidence(case, records):
    return {i for i, (name, page, excerpt) in enumerate(case.evidence)
            if any(name == doc and page == p and contains(text, excerpt) for doc, p, text in records)}


def retrieval_metrics(case, records, k):
    if not case.evidence:
        return None
    hits = [bool(matched_evidence(case, [r])) for r in records[:k]]
    recall = len(matched_evidence(case, records[:k])) / len(case.evidence)
    return {"precision": sum(hits) / k, "recall": recall,
            "rr": next((1 / (i + 1) for i, good in enumerate(hits) if good), 0),
            "hit": float(any(hits))}


def score(case, answer, owned):
    if answer.answer == INSUFFICIENT:
        classification = "incorrect_abstention" if case.answerable else "correct_abstention"
        credit = float(not case.answerable)
    elif not case.answerable:
        classification, credit = "incorrect", 0
    else:
        count = sum(any(contains(answer.answer, option) for option in group) for group in case.facts)
        credit = count / len(case.facts)
        classification = "correct" if credit == 1 else "partially_correct" if credit else "incorrect"
    groups = []
    for citation in answer.citations:
        record = owned.get(citation.document_id)
        valid = bool(record and citation.document_name == record.info.name
                     and any(c.page == citation.page and contains(c.text, citation.excerpt) for c in record.index.chunks))
        reference = (record.info.name, citation.page, citation.excerpt) if valid else ("", 0, "")
        expected = matched_evidence(case, [reference])
        groups.append((valid, expected))
    provenance = sum(valid for valid, _ in groups)
    correct = sum(bool(expected) for _, expected in groups)
    covered = set().union(*(expected for _, expected in groups))
    return dict(classification=classification, credit=credit, cited=len(groups), provenance=provenance,
                correct_citations=correct, evidence_covered=len(covered), expected_evidence=len(case.evidence),
                needs_human_review=case.review and answer.answer != INSUFFICIENT, support=answer.support)


def latency(values):
    if not values:
        return None
    ordered = sorted(values)
    return dict(n=len(values), min=min(values), max=max(values), mean=mean(values),
                median=median(values), p95=ordered[math.ceil(.95 * len(values)) - 1])
