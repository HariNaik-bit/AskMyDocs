from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pymupdf
import pytest

from app.core.config import Settings
from app.rag.index import VectorIndex, split_structured_pages
from app.rag.retrieval import retrieve, table_cells
from app.schemas.workspace import AskRequest, DocumentInfo, Evidence, GeneratedAnswer
from app.services.layout import extract_structured_pages
from app.services.workspace import INSUFFICIENT, RagEngine

PROJECTS = [
    "Campus placement portal", "Insurance policy and claims system",
    "Expense and reimbursement app with receipt OCR", "Document Q&A assistant (RAG)",
    "ID document verification (KYC) pipeline", "Sales analytics and forecasting dashboard",
    "Marketing campaign and email analytics", "Test automation framework",
    "Cloud deployment with CI/CD and monitoring", "Network monitoring tool and lab",
    "Security monitoring and vulnerability assessment", "LLM security test harness",
    "Operations / supply-chain improvement study", "IoT predictive maintenance",
    "Motor drive / power-electronics controller", "Building design and cost estimate",
    "Salesforce CRM mini-app",
]


def grid(page, values, widths, top=50):
    for row, values_in_row in enumerate(values):
        x = 40
        y = top + row * 30
        for value, width in zip(values_in_row, widths, strict=True):
            page.draw_rect(pymupdf.Rect(x, y, x + width, y + 30), width=.5)
            page.insert_text((x + 5, y + 18), value, fontsize=9)
            x += width


def project_pdf():
    with pymupdf.open() as pdf:
        table = [("Code", "Project", "Tools", "Description", "Best for")]
        for i, name in enumerate(PROJECTS, 1):
            roles = {4: "CSE students", 12: "Cybersecurity roles", 17: "SAP consulting"}.get(i, "Student teams")
            tools = {4: "FAISS, FastAPI and Python", 12: "Python"}.get(i, "Git")
            table.append((f"P{i}", name, tools, "Build a working prototype.", roles))
        for rows in (table[:5], [table[0], *table[5:]]):
            page = pdf.new_page(width=900, height=680)
            page.insert_text((40, 35), "Recommended projects", fontsize=18)
            grid(page, rows, (60, 300, 150, 150, 150))
        page = pdf.new_page()
        page.insert_text((50, 60), "Project presentation guidelines", fontsize=18)
        page.insert_text((50, 90), "Students should present a short demo and explain their results.")
        return pdf.tobytes()


class ToyEncoder:
    def encode(self, texts):
        return np.array([[1, 0] if "observatory" in text.lower() else [0, 1] for text in texts])


def indexed(content, encoder, name="sample.pdf"):
    chunks = split_structured_pages(extract_structured_pages(content, 50), 700, 100)
    info = DocumentInfo(id=uuid4(), name=name, size=len(content), page_count=max(c.page for c in chunks),
                        chunk_count=len(chunks))
    return SimpleNamespace(info=info, index=VectorIndex(chunks, encoder.encode([c.text for c in chunks])))


class NeverGenerate:
    def generate(self, payload):
        pytest.fail("Exact catalog rows and unknown identifiers do not require generation")


@pytest.mark.parametrize("question", ["What are the recommended projects?", "List all 17 projects."])
def test_complete_catalogs_keep_every_name_and_page(question):
    encoder = ToyEncoder()
    pdf = indexed(project_pdf(), encoder)
    answer = RagEngine(Settings(_env_file=None), NeverGenerate(), encoder).answer_for_documents(
        AskRequest(question=question), [pdf])
    assert answer.answer.splitlines() == [f"- **P{i}** — {name}" for i, name in enumerate(PROJECTS, 1)]
    assert len(answer.citations) == 17
    for i, citation in enumerate(answer.citations, 1):
        assert citation.page == (1 if i < 5 else 2)
        assert citation.document_id == pdf.info.id
        assert PROJECTS[i - 1] in citation.excerpt


def test_focused_identifiers_and_bounded_partial_catalog():
    encoder = ToyEncoder()
    pdf = indexed(project_pdf(), encoder)
    settings = Settings(_env_file=None, retrieval_count=2, rag_context_chunks=5)
    match = retrieve(settings, encoder.encode, "What technologies are required for P4?", [], [pdf])
    assert table_cells(match.hits[0][1])[1][0][1] == "P4"
    assert "FAISS, FastAPI and Python" in match.hits[0][1].text
    rag = RagEngine(settings, NeverGenerate(), encoder)
    assert rag.answer_for_documents(AskRequest(question="What is project P18?"), [pdf]).answer == INSUFFICIENT
    result = rag.answer_for_documents(AskRequest(question="List all 17 projects."), [pdf])
    assert result.answer.startswith("Partial list") and len(result.citations) == 5


def test_follow_up_retrieval_preserves_single_explicit_identifier():
    encoder = ToyEncoder()
    pdf = indexed(project_pdf(), encoder)
    result = retrieve(Settings(_env_file=None), encoder.encode, "And what method does it use?",
                      ["Explain project P4."], [pdf])
    assert result.mode == "follow_up"
    assert table_cells(result.hits[0][1])[1][0][1] == "P4"


def test_financial_continuation_columns_and_list_items():
    with pymupdf.open() as pdf:
        grid(pdf.new_page(), [("Code", "Account", "Amount"), ("A1", "Receivables", "120")], (80, 150, 110))
        grid(pdf.new_page(), [("A2", "Cash", "250"), ("A3", "Inventory", "90")], (80, 150, 110))
        page = pdf.new_page()
        for number in range(1, 24):
            page.insert_text((45, 40 + number * 14), f"{number}. Review academic note {number}.", fontsize=10)
        pdf[2].insert_text((45, 36), "Study notes", fontsize=20)
        data = pdf.tobytes()
    encoder = ToyEncoder()
    result = RagEngine(Settings(_env_file=None), NeverGenerate(), encoder).answer_for_documents(
        AskRequest(question="List all accounts."), [indexed(data, encoder)])
    assert result.answer.splitlines() == ["- **A1** — Receivables", "- **A2** — Cash", "- **A3** — Inventory"]
    assert "Amount: 250" in result.citations[1].excerpt and result.citations[1].page == 2
    notes = [chunk for chunk in indexed(data, encoder).index.chunks if chunk.page == 3]
    assert len([chunk for chunk in notes if "Review academic note" in chunk.text]) == 23
    notes_answer = RagEngine(Settings(_env_file=None), NeverGenerate(), encoder).answer_for_documents(
        AskRequest(question="List all 23 study notes."), [indexed(data, encoder)])
    assert len(notes_answer.citations) == 23
    assert "**23** — Review academic note 23." in notes_answer.answer


def test_multicolumn_technical_notes_overview_and_follow_up():
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for x, prefix in ((45, "Left"), (340, "Right")):
            page.insert_text((x, 80), f"{prefix} technical notes", fontsize=10)
            page.insert_text((x, 130), f"{prefix} observatory configuration", fontsize=10)
        data = pdf.tobytes()
    encoder = ToyEncoder()
    document = indexed(data, encoder, "technical.pdf")
    separate = indexed(project_pdf(), encoder, "projects.pdf")
    flattened = "\n".join(chunk.text for chunk in document.index.chunks)
    assert flattened.index("Left observatory") < flattened.index("Right technical")

    class Capture:
        def generate(self, payload):
            self.payload = payload
            excerpt = next(item for item in payload["excerpts"] if "Left technical notes" in item["text"])
            return GeneratedAnswer(answer="The technical notes include the observatory configuration.",
                                   insufficient=False, evidence=[
                                       Evidence(source_id=excerpt["source_id"], quote="Left technical notes"),
                                   ])

    spy = Capture()
    rag = RagEngine(Settings(_env_file=None), spy, encoder)
    overview = rag.answer_for_documents(AskRequest(question="Summarize this PDF"), [document])
    assert overview.citations[0].document_id != separate.info.id
    assert spy.payload["response_mode"] == "summary"
    rag.answer_for_documents(AskRequest(question="And what does it say?", previous_questions=["Observatory configuration?"]), [document])
    assert spy.payload["response_mode"] == "follow_up"
