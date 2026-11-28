from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.rag.verification import assess
from app.schemas.workspace import Answer, Citation
from evaluation.dataset import CASES, DOCUMENTS
from evaluation import holdout51
from evaluation.metrics import retrieval_metrics, score
from evaluation.runner import summarize


def test_dataset_is_fixed_and_split():
    assert len(CASES) >= 50
    assert len({case.id for case in CASES}) == len(CASES)
    assert {case.split for case in CASES} == {"development", "holdout"}
    for case in CASES:
        assert case.docs and set(case.docs) <= set(DOCUMENTS)
        assert all(name in case.docs and 1 <= page <= len(DOCUMENTS[name]) for name, page, _ in case.evidence)
        assert bool(case.facts) == bool(case.evidence) == case.answerable


def test_phase51_holdout_is_independent():
    assert len(holdout51.CASES) >= 20
    assert len({case.id for case in holdout51.CASES}) == len(holdout51.CASES)
    assert {case.id for case in holdout51.CASES}.isdisjoint(case.id for case in CASES)
    assert set(holdout51.DOCUMENTS).isdisjoint(DOCUMENTS)
    for case in holdout51.CASES:
        assert case.docs and set(case.docs) <= set(holdout51.DOCUMENTS)
        assert all(1 <= page <= len(holdout51.DOCUMENTS[name]) for name, page, _ in case.evidence)


def test_retrieval_credit_is_for_spans_and_not_just_page_numbers():
    case = next(case for case in CASES if case.id == "Q11")
    rows = [("finance", 1, "Total: 70 tons"), ("finance", 1, "Total: 50 tons")]
    assert retrieval_metrics(case, rows, 3) == {"precision": 1/3, "recall": 1, "rr": .5, "hit": 1}
    doc = SimpleNamespace(info=SimpleNamespace(name="finance"),
                          index=SimpleNamespace(chunks=[SimpleNamespace(page=1, text="Total: 70 tons")]))
    identity = uuid4()
    answer = Answer(answer="50 tons", citations=[Citation(document_id=identity, document_name="finance",
                    page=1, excerpt="Total: 70 tons")], retrieval_ms=0, generation_ms=0)
    result = score(case, answer, {identity: doc})
    assert result["provenance"] == 1 and result["correct_citations"] == 0
    assert result["classification"] == "correct"


def test_budget_skips_are_not_model_abstentions():
    report = summarize([{"state": "not_evaluated", "answerable": True}])
    assert report["n"] == 0 and report["strict_accuracy"] is None and report["completion"] == 0


@pytest.mark.parametrize(("answer", "verdict"), [
    ("Document A shipped 50 tons while Document B shipped 70 tons.", "supported"),
    ("Document A shipped 70 tons while Document B shipped 50 tons.", "insufficient"),
    ("Combined shipments were 120 tons.", "insufficient"),
    ("Shipments were 50 and 70 tons.", "partial"),
    ("Document B shipped 70 tons.", "supported"),
    ("Document B recorded ID99.", "insufficient"),
])
def test_labeled_numeric_assessment(answer, verdict):
    first, second = uuid4(), uuid4()
    citations = [
        Citation(document_id=first, document_name="a.pdf", page=1, excerpt="Copper shipped: 50 tons."),
        Citation(document_id=second, document_name="b.pdf", page=1, excerpt="Copper shipped: 70 tons."),
    ]
    assert assess(answer, citations, "Compare copper shipments.", {first: "A", second: "B"}) == verdict
