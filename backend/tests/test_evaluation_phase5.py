from types import SimpleNamespace

from app.schemas.workspace import Answer, Citation
from evaluation.dataset import CASES, DOCUMENTS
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


def test_retrieval_credit_is_for_spans_and_not_just_page_numbers():
    case = next(case for case in CASES if case.id == "Q11")
    rows = [("finance", 1, "Total: 70 tons"), ("finance", 1, "Total: 50 tons")]
    assert retrieval_metrics(case, rows, 3) == {"precision": 1/3, "recall": 1, "rr": .5, "hit": 1}
    doc = SimpleNamespace(info=SimpleNamespace(name="finance"),
                          index=SimpleNamespace(chunks=[SimpleNamespace(page=1, text="Total: 70 tons")]))
    from uuid import uuid4
    identity = uuid4()
    answer = Answer(answer="50 tons", citations=[Citation(document_id=identity, document_name="finance",
                    page=1, excerpt="Total: 70 tons")], retrieval_ms=0, generation_ms=0)
    result = score(case, answer, {identity: doc})
    assert result["provenance"] == 1 and result["correct_citations"] == 0
    assert result["classification"] == "correct"


def test_budget_skips_are_not_model_abstentions():
    report = summarize([{"state": "not_evaluated", "answerable": True}])
    assert report["n"] == 0 and report["strict_accuracy"] is None and report["completion"] == 0
