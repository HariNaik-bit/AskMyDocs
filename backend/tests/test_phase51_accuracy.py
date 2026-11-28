from time import perf_counter

from app.core.config import Settings
from app.schemas.workspace import AskRequest
from app.services.workspace import INSUFFICIENT, RagEngine
from test_phase4_tools import Echo, document
from test_rag_completeness import NeverGenerate, ToyEncoder


def finance():
    return document("ledger.pdf",
                    "Table columns: Record | Period | Total\nRecord: T11\nPeriod: July\nTotal: 87 liters",
                    "Table columns: Record | Period | Total\nRecord: T12\nPeriod: August\nTotal: 93 liters",
                    "Table columns: Machine | Site\nMachine: T13\nSite: Albany")


def test_first_column_catalog_across_pages_ignores_unrelated_table():
    engine = RagEngine(Settings(_env_file=None), NeverGenerate(), ToyEncoder())
    answer = engine.answer_for_documents(AskRequest(question="List all records."), [finance()])
    assert answer.answer == "- **T11**\n- **T12**"
    assert [citation.page for citation in answer.citations] == [1, 2]


def test_partial_cell_quote_expands_only_its_own_row():
    record = finance()
    row = (record.info, record.index.chunks[0])
    engine = RagEngine(Settings(_env_file=None), Echo())
    from app.schemas.workspace import Evidence
    from app.services.workspace import verified_citations
    quote = [Evidence(source_id=1, quote="Total: 87 liters")]
    cited = verified_citations(quote, [row], answer="Record T11 totaled 87 liters.")
    assert "Record: T11" in cited[0].excerpt
    cited = verified_citations(quote, [row], answer="Record T12 totaled 87 liters.")
    assert cited[0].excerpt == "Total: 87 liters"


def test_scanned_style_line_breaks_keep_citation_and_identifier():
    doc = document("scan.pdf", "The exhibit includes a slate sample. It was\n\ncollected at Harbor Ridge. The accession code is\n\nR27.")
    from app.schemas.workspace import Evidence, GeneratedAnswer

    class Provider:
        answer = "The slate sample has accession code R27."

        def generate(self, payload):
            return GeneratedAnswer(answer=self.answer, insufficient=False, evidence=[
                Evidence(source_id=1, quote="The exhibit includes a slate sample. It was collected at Harbor Ridge.")
            ])

    provider = Provider()
    engine = RagEngine(Settings(_env_file=None), provider)
    hits = [(doc.info, doc.index.chunks[0])]
    output = engine.generate_verified({"question": "What is the accession code?"}, hits,
                                      deadline=perf_counter() + 3)
    assert output.citations[0].page == 1 and "R27" in output.citations[0].excerpt
    provider.answer = "The slate sample has accession code R28."
    output = engine.generate_verified({"question": "What is the accession code?"}, hits,
                                      deadline=perf_counter() + 3)
    assert output.answer == INSUFFICIENT


def test_detailed_summary_discloses_missing_page_citation():
    doc = document("notes.pdf", "Granite is present at the north wall.", "The south wall contains shale.")
    from app.schemas.workspace import Evidence, GeneratedAnswer

    class FirstPage:
        def generate(self, payload):
            return GeneratedAnswer(answer="Granite is present at the north wall.", insufficient=False,
                                   evidence=[Evidence(source_id=1, quote="Granite is present at the north wall.")])

    engine = RagEngine(Settings(_env_file=None), FirstPage())
    answer = engine.answer_for_documents(AskRequest(question="Summarize these notes", summary_format="detailed"), [doc])
    assert answer.support == "partial"
    assert [citation.page for citation in answer.citations] == [1]
