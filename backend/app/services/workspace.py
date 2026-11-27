import re
from time import perf_counter

from app.core.config import Settings
from app.rag.index import Chunk, SentenceEncoder
from app.rag.retrieval import NUMBERED_LINE, retrieve, table_cells
from app.schemas.workspace import Answer, AskRequest, Citation, DocumentInfo

INSUFFICIENT = "I couldn't find sufficient information in the uploaded documents to answer this question."


class DuplicateDocument(ValueError):
    pass


class DocumentLimit(ValueError):
    pass


class IndexUnavailable(RuntimeError):
    pass


class RagEngine:
    def __init__(self, settings: Settings, generator, encoder=None):
        self.settings = settings
        self.generator = generator
        self.encoder = encoder if encoder is not None else SentenceEncoder(settings.embedding_model)

    def _embed(self, texts):
        try:
            return self.encoder.encode(texts)
        except (OSError, RuntimeError, ValueError, ImportError) as error:
            raise IndexUnavailable("The embedding model is unavailable. Check the local model cache or connection.") from error

    def answer_for_documents(self, request: AskRequest, documents) -> Answer:
        start = perf_counter()
        found = retrieve(self.settings, self._embed, request.question, request.previous_questions, documents)
        hits = found.hits
        retrieval_ms = round((perf_counter() - start) * 1000, 2)
        if not hits:
            return Answer(answer=INSUFFICIENT, citations=[], retrieval_ms=retrieval_ms, generation_ms=0)

        if found.catalog:
            items = []
            citations = []
            seen = set()
            for document, chunk in hits:
                _, cells = table_cells(chunk)
                if len(cells) >= 2:
                    (_, code), (_, name) = cells[:2]
                    row = chunk.text.split("Table columns: ", 1)[-1].split("\n", 1)[-1]
                else:
                    row = chunk.text.splitlines()[-1]
                    item = NUMBERED_LINE.fullmatch(row)
                    code, name = item.groups()
                key = (document.id, code.casefold(), name.casefold())
                if key in seen:
                    continue
                seen.add(key)
                items.append(f"- **{code}** — {name}")
                citations.append(Citation(document_id=document.id, document_name=document.name,
                                          page=chunk.page, excerpt=" ".join(row.split())))
            expected = re.search(r"\ball\s+(\d+)\b", request.question, re.I)
            partial = found.truncated or bool(expected and int(expected[1]) != len(items))
            lead = "Partial list from the available evidence.\n\n" if partial else ""
            return Answer(answer=lead + "\n".join(items), citations=citations,
                          retrieval_ms=retrieval_ms, generation_ms=0)

        start = perf_counter()
        generated = self.generator.generate({
            "question": request.question,
            "previous_questions": request.previous_questions,
            "response_mode": found.mode,
            "context_truncated": found.truncated,
            "excerpts": [{"source_id": i, "text": chunk.text} for i, (_, chunk) in enumerate(hits, start=1)],
        })
        generation_ms = round((perf_counter() - start) * 1000, 2)
        citations = []
        if generated and not generated.insufficient and generated.answer.strip():
            citations = verified_citations(generated.evidence, hits)
        answer = generated.answer.strip() if generated and citations else INSUFFICIENT
        if citations and found.truncated and found.mode in {"complete_list", "overview"}:
            answer = "Based on the portion of the document available for this answer:\n\n" + answer
        return Answer(
            answer=answer,
            citations=citations, retrieval_ms=retrieval_ms, generation_ms=generation_ms,
        )

    def search(self, question, documents):
        return retrieve(self.settings, self._embed, question, [], documents, semantic_only=True).hits


def verified_citations(evidence, hits: list[tuple[DocumentInfo, Chunk]]) -> list[Citation]:
    citations = []
    seen = set()
    for item in evidence:
        if not 1 <= item.source_id <= len(hits):
            return []
        document, chunk = hits[item.source_id - 1]
        quote = " ".join(item.quote.split())
        if len(quote) < 12 or quote not in " ".join(chunk.text.split()):
            return []
        key = (document.id, chunk.page, quote)
        if key not in seen:
            seen.add(key)
            citations.append(Citation(document_id=document.id, document_name=document.name, page=chunk.page, excerpt=quote))
    return citations
