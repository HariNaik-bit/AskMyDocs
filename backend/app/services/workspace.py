from dataclasses import dataclass
from hashlib import sha256
from logging import getLogger
from threading import Lock
from time import perf_counter
from uuid import UUID, uuid4

from app.core.config import Settings
from app.rag.index import Chunk, SentenceEncoder, VectorIndex, normalized, split_pages
from app.schemas.workspace import Answer, AskRequest, Citation, DocumentInfo
from app.services.pdf import InvalidPDF, extract_pages

INSUFFICIENT = "I couldn't find sufficient information in the uploaded documents to answer this question."
logger = getLogger(__name__)


class DuplicateDocument(ValueError):
    pass


class DocumentLimit(ValueError):
    pass


class IndexUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class StoredDocument:
    info: DocumentInfo
    content: bytes
    digest: str
    index: VectorIndex


class Workspace:
    def __init__(self, settings: Settings, generator, encoder=None):
        self.settings = settings
        self.generator = generator
        self.encoder = encoder if encoder is not None else SentenceEncoder(settings.embedding_model)
        self.documents: dict[UUID, StoredDocument] = {}
        self.lock = Lock()
        self.upload_lock = Lock()
        self.upload_stages: dict[UUID, str] = {}

    def _embed(self, texts):
        try:
            return self.encoder.encode(texts)
        except (OSError, RuntimeError, ValueError, ImportError) as error:
            raise IndexUnavailable("The embedding model is unavailable. Check the local model cache or connection.") from error

    def upload_status(self, upload_id: UUID) -> str:
        with self.lock:
            return self.upload_stages[upload_id]

    def upload(self, name: str, content: bytes, upload_id: UUID | None = None) -> DocumentInfo:
        upload_id = upload_id or uuid4()
        with self.lock:
            if upload_id in self.upload_stages:
                raise DuplicateDocument("This upload is already being processed.")
            self.upload_stages[upload_id] = "queued"
        started = perf_counter()
        try:
            info = self._index_document(name, content, upload_id)
            logger.info("PDF indexed in %.2fs (%d pages, %d chunks)", perf_counter() - started,
                        info.page_count, info.chunk_count)
            return info
        finally:
            with self.lock:
                del self.upload_stages[upload_id]

    def _set_upload_stage(self, upload_id: UUID, stage: str):
        with self.lock:
            self.upload_stages[upload_id] = stage

    def _index_document(self, name: str, content: bytes, upload_id: UUID) -> DocumentInfo:
        digest = sha256(content).hexdigest()
        with self.upload_lock:
            with self.lock:
                if any(doc.digest == digest for doc in self.documents.values()):
                    raise DuplicateDocument("This PDF is already in the workspace.")
                if len(self.documents) >= self.settings.max_documents:
                    raise DocumentLimit("The workspace document limit has been reached.")
            self._set_upload_stage(upload_id, "extracting")
            pages = extract_pages(content, self.settings.max_pdf_pages)
            chunks = split_pages(pages, self.settings.chunk_size, self.settings.chunk_overlap)
            if not chunks:
                raise InvalidPDF("This PDF has no extractable text. Scanned PDFs require OCR.")
            info = DocumentInfo(id=uuid4(), name=name, size=len(content), page_count=len(pages), chunk_count=len(chunks))
            self._set_upload_stage(upload_id, "embedding")
            vectors = self._embed([chunk.text for chunk in chunks])
            self._set_upload_stage(upload_id, "indexing")
            index = VectorIndex(chunks, vectors)
            with self.lock:
                self.documents[info.id] = StoredDocument(info, content, digest, index)
            return info

    def list(self) -> list[DocumentInfo]:
        with self.lock:
            return [doc.info for doc in self.documents.values()]

    def get(self, document_id: UUID) -> StoredDocument:
        with self.lock:
            return self.documents[document_id]

    def delete(self, document_id: UUID):
        with self.lock:
            del self.documents[document_id]

    def ask(self, request: AskRequest) -> Answer:
        start = perf_counter()
        with self.lock:
            documents = (list(self.documents.values()) if request.document_ids is None
                         else [self.documents[key] for key in dict.fromkeys(request.document_ids)])
        hits = self._retrieve(request, documents) if documents else []
        retrieval_ms = round((perf_counter() - start) * 1000, 2)
        if not hits:
            return Answer(answer=INSUFFICIENT, citations=[], retrieval_ms=retrieval_ms, generation_ms=0)

        start = perf_counter()
        generated = self.generator.generate({
            "question": request.question,
            "previous_questions": request.previous_questions,
            "excerpts": [{"source_id": i, "text": chunk.text} for i, (_, chunk) in enumerate(hits, start=1)],
        })
        generation_ms = round((perf_counter() - start) * 1000, 2)
        citations = []
        if generated and not generated.insufficient and generated.answer.strip():
            citations = verified_citations(generated.evidence, hits)
        with self.lock:
            if any(citation.document_id not in self.documents for citation in citations):
                citations = []
        return Answer(
            answer=generated.answer.strip() if generated and citations else INSUFFICIENT,
            citations=citations, retrieval_ms=retrieval_ms, generation_ms=generation_ms,
        )

    def _retrieve(self, request, documents):
        queries = [request.question]
        if request.previous_questions:
            queries.append(f"{request.question} Context: {request.previous_questions[-1]}")
        vectors = normalized(self._embed(queries))
        ranked = {}
        for vector in vectors:
            for doc in documents:
                for score, chunk in doc.index.search(vector.reshape(1, -1), self.settings.retrieval_count):
                    if score >= self.settings.min_similarity:
                        key = (doc.info.id, chunk)
                        current_score, _ = ranked.get(key, (0, doc.info))
                        ranked[key] = (max(score, current_score), doc.info)
        matches = sorted(ranked.items(), key=lambda item: item[1][0], reverse=True)
        return [(info, chunk) for (_, chunk), (_, info) in matches[:self.settings.retrieval_count]]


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
